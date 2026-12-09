import json
import math
import os
import re
import shutil
from collections import Counter
from pathlib import Path

import faiss
import numpy as np
import fitz
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "research_corpus"
CORPUS_PATH = DATA_DIR / "documents.jsonl"
CHUNKS_PATH = DATA_DIR / "chunks.jsonl"
INDEX_PATH = DATA_DIR / "index.faiss"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_WORDS = 350
OVERLAP_WORDS = 50
FULLTEXT_DIR = DATA_DIR / "fulltext"
BACKUP_DIR = DATA_DIR / "backups"
FULLTEXT_CHUNKS_PATH = DATA_DIR / "fulltext_chunks.jsonl"


def split_document(document: dict) -> list[dict]:
    words = document["content"].split()
    if not words:
        return []
    chunks = []
    step = CHUNK_WORDS - OVERLAP_WORDS
    for start in range(0, len(words), step):
        current = words[start:start + CHUNK_WORDS]
        if not current:
            break
        chunks.append({
            "chunk_id": f"{document['document_id']}-chunk-{len(chunks) + 1:03d}",
            "document_id": document["document_id"],
            "content": " ".join(current),
        })
        if start + CHUNK_WORDS >= len(words):
            break
    return chunks


SECTION_NAMES = {
    "abstract", "introduction", "background", "related work", "related works",
    "preliminaries", "methodology", "methods", "method", "approach", "architecture",
    "experiments", "experimental setup", "results", "evaluation", "discussion",
    "limitations", "threats to validity", "conclusion", "conclusions", "future work",
}


def extract_pdf_sections(pdf_path: Path) -> list[dict]:
    """Extract page text and lightweight section headings; omit repeated margins and references."""
    pdf = fitz.open(pdf_path)
    try:
        page_lines = []
        margin_counts: dict[str, int] = {}
        for page in pdf:
            lines = [" ".join(line.split()) for line in page.get_text("text").splitlines()]
            lines = [line for line in lines if line]
            page_lines.append(lines)
            for line in set(lines[:2] + lines[-2:]):
                if len(line) < 120:
                    margin_counts[line] = margin_counts.get(line, 0) + 1
        repeated = {line for line, count in margin_counts.items() if count >= max(3, len(page_lines) // 3)}
        sections: list[dict] = []
        current_name = "Front matter"
        current_page = None
        current_lines: list[str] = []
        stop = False
        heading_re = re.compile(r"^(?:(?:\d+(?:\.\d+)*|[IVXLC]+)[.)]?\s+)?([A-Za-z][A-Za-z &:/-]{1,70})\s*$")

        def flush():
            text = " ".join(current_lines).strip()
            if current_name != "Front matter" and len(text.split()) >= 30:
                sections.append({"section_name": current_name, "page_start": current_page, "page_end": last_page, "content": text})

        last_page = None
        for page_number, lines in enumerate(page_lines, start=1):
            if stop:
                break
            for line in lines:
                if line in repeated or re.fullmatch(r"\d+", line):
                    continue
                match = heading_re.match(line)
                heading = match.group(1).strip(" .:") if match else ""
                normalized = re.sub(r"\s+", " ", heading.lower())
                if normalized in {"references", "bibliography", "works cited"}:
                    flush()
                    stop = True
                    break
                if normalized in SECTION_NAMES:
                    flush()
                    current_name = heading
                    current_page = page_number
                    current_lines = []
                    last_page = page_number
                    continue
                if current_page is None:
                    current_page = page_number
                last_page = page_number
                current_lines.append(line)
        if not stop:
            flush()
        return sections
    finally:
        pdf.close()


def split_fulltext_sections(document: dict, sections: list[dict], tokenizer) -> list[dict]:
    """Section-aware 300-400 word chunks, then split safely below MiniLM's token limit."""
    chunks = []
    # Abstract text is already represented by the preserved original abstract chunk.
    for section in sections:
        if section["section_name"].strip().lower() == "abstract":
            continue
        words = section["content"].split()
        if len(words) < 25:
            continue
        step = 300
        for start in range(0, len(words), step):
            part = words[start:start + 350]
            if not part:
                break
            text = " ".join(part)
            def token_count(words_to_count):
                return len(tokenizer(" ".join(words_to_count), add_special_tokens=True, truncation=False, verbose=False)["input_ids"])

            safe_parts = []
            current = []
            for word in part:
                if current and token_count(current + [word]) > 230:
                    safe_parts.append(current)
                    # Keep the requested word overlap unless unusually token-dense text
                    # would exceed the model window; then retain the largest safe suffix.
                    overlap = current[-50:]
                    while overlap and token_count(overlap + [word]) > 180:
                        overlap = overlap[1:]
                    current = overlap
                current.append(word)
            if current:
                safe_parts.append(current)
            for sub_index, sub_words in enumerate(safe_parts):
                if len(sub_words) < 20:
                    continue
                n = len(chunks) + 1
                chunks.append({
                    "chunk_id": f"{document['document_id']}-fulltext-{n:04d}",
                    "document_id": document["document_id"],
                    "content": " ".join(sub_words),
                    "section_name": section["section_name"],
                    "page_start": section.get("page_start"),
                    "page_end": section.get("page_end"),
                    "content_availability": "full_text",
                })
            if start + 350 >= len(words):
                break
    return chunks


def build_index(documents: list[dict], fulltext_chunks: list[dict] | None = None) -> tuple[list[dict], int]:
    chunks = [chunk for document in documents for chunk in split_document(document)] + (fulltext_chunks or [])
    if not chunks:
        raise RuntimeError("No non-empty document chunks are available to index")
    model = SentenceTransformer(MODEL_NAME, device="cpu")
    batches = []
    tokenizer = model.tokenizer
    max_tokens = 256
    for start in range(0, len(chunks), 64):
        chunk_batch = chunks[start:start + 64]
        windows = []
        mapping = []
        for local_index, chunk in enumerate(chunk_batch):
            token_ids = tokenizer(chunk["content"], add_special_tokens=True, truncation=False, verbose=False)["input_ids"]
            if len(token_ids) <= max_tokens:
                segment_ids = [token_ids]
            else:
                # Preserve every token from legacy abstract chunks as overlapping model-safe windows.
                step = max_tokens - 50
                segment_ids = [token_ids[offset:offset + max_tokens] for offset in range(0, len(token_ids), step)]
                if len(segment_ids[-1]) <= 50 and len(segment_ids) > 1:
                    segment_ids.pop()
                    segment_ids[-1] = token_ids[-max_tokens:]
            for ids in segment_ids:
                windows.append(tokenizer.decode(ids, skip_special_tokens=True))
                mapping.append(local_index)
        encoded = np.asarray(model.encode(windows, convert_to_numpy=True, normalize_embeddings=False, show_progress_bar=True, batch_size=32), dtype="float32")
        vectors_part = np.zeros((len(chunk_batch), encoded.shape[1]), dtype="float32")
        counts = np.zeros(len(chunk_batch), dtype="float32")
        for vector, local_index in zip(encoded, mapping):
            vectors_part[local_index] += vector
            counts[local_index] += 1
        vectors_part /= counts[:, None]
        norms = np.linalg.norm(vectors_part, axis=1, keepdims=True)
        vectors_part /= np.maximum(norms, 1e-12)
        batches.append(vectors_part)
    vectors = np.concatenate(batches, axis=0)
    if vectors.shape[0] != len(chunks) or not np.isfinite(vectors).all():
        raise RuntimeError("Embedding output did not align with chunk metadata")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    staged_index = DATA_DIR / "index.faiss.staged"
    staged_chunks = DATA_DIR / "chunks.jsonl.staged"
    staged_docs = DATA_DIR / "documents.jsonl.staged"
    faiss.write_index(index, str(staged_index))
    with staged_chunks.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    with staged_docs.open("w", encoding="utf-8") as handle:
        for document in documents:
            handle.write(json.dumps(document, ensure_ascii=False) + "\n")
    # Validate the staged index and its exact positional metadata before replacing live files.
    checked_index = faiss.read_index(str(staged_index))
    checked_chunks = [json.loads(line) for line in staged_chunks.read_text(encoding="utf-8").splitlines() if line.strip()]
    checked_docs = [json.loads(line) for line in staged_docs.read_text(encoding="utf-8").splitlines() if line.strip()]
    if checked_index.ntotal != len(checked_chunks) or checked_index.d != vectors.shape[1] or len(checked_docs) != len(documents):
        raise RuntimeError("Staged FAISS index, chunks, and documents failed alignment validation")
    ids = [chunk["chunk_id"] for chunk in checked_chunks]
    if len(ids) != len(set(ids)) or any(chunk["document_id"] not in {doc["document_id"] for doc in checked_docs} for chunk in checked_chunks):
        raise RuntimeError("Staged chunk IDs are duplicated or refer to missing documents")
    if INDEX_PATH.exists() and CHUNKS_PATH.exists() and CORPUS_PATH.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        from datetime import datetime
        backup = BACKUP_DIR / datetime.now().strftime("corpus-%Y%m%d-%H%M%S-%f")
        backup.mkdir()
        shutil.copy2(CORPUS_PATH, backup / CORPUS_PATH.name)
        shutil.copy2(CHUNKS_PATH, backup / CHUNKS_PATH.name)
        shutil.copy2(INDEX_PATH, backup / INDEX_PATH.name)
    os.replace(staged_chunks, CHUNKS_PATH)
    os.replace(staged_docs, CORPUS_PATH)
    os.replace(staged_index, INDEX_PATH)
    return chunks, vectors.shape[1]


class LocalRepository:
    def __init__(self):
        if not INDEX_PATH.exists() or not CHUNKS_PATH.exists():
            raise RuntimeError("Local retrieval index is missing. Run: python -m app.prepare_corpus")
        self.index = faiss.read_index(str(INDEX_PATH))
        with CHUNKS_PATH.open(encoding="utf-8") as handle:
            self.chunks = [json.loads(line) for line in handle if line.strip()]
        with CORPUS_PATH.open(encoding="utf-8") as handle:
            self.documents = {item["document_id"]: item for item in (json.loads(line) for line in handle if line.strip())}
        self.model = SentenceTransformer(MODEL_NAME, device="cpu")
        # Keep lexical relevance grounded in extracted passage text; extracted headings can be noisy.
        self._bm25_tokens = [self._tokenize(chunk["content"]) for chunk in self.chunks]
        self._bm25_tf = [Counter(tokens) for tokens in self._bm25_tokens]
        self._bm25_lengths = [len(tokens) for tokens in self._bm25_tokens]
        self._bm25_avg_length = sum(self._bm25_lengths) / max(len(self._bm25_lengths), 1)
        self._bm25_df = Counter(term for tokens in self._bm25_tokens for term in set(tokens))
        if self.index.d != 384:
            raise RuntimeError(f"Expected 384-dimensional index; found {self.index.d}")

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", text.lower())

    def search(self, query: str, limit: int = 5, excluded_chunk_ids: set[str] | None = None) -> list[dict]:
        vector = self.model.encode([query], convert_to_numpy=True, normalize_embeddings=True)
        vector = np.asarray(vector, dtype="float32")
        scores, ids = self.index.search(vector, self.index.ntotal)
        excluded = excluded_chunk_ids or set()
        results = []
        for score, chunk_idx in zip(scores[0], ids[0]):
            if chunk_idx < 0:
                continue
            chunk = self.chunks[int(chunk_idx)]
            if chunk["chunk_id"] in excluded:
                continue
            document = self.documents[chunk["document_id"]]
            results.append({**chunk, "similarity_score": float(score), "document": document})
            if len(results) >= limit:
                break
        return results

    def _bm25_search(self, query: str, limit: int, excluded_chunk_ids: set[str] | None = None) -> list[tuple[int, float]]:
        terms = self._tokenize(query)
        if not terms:
            return []
        term_counts = Counter(terms)
        k1, b = 1.5, 0.75
        scores = []
        total = len(self.chunks)
        excluded = excluded_chunk_ids or set()
        for index, (counts, length) in enumerate(zip(self._bm25_tf, self._bm25_lengths)):
            if self.chunks[index]["chunk_id"] in excluded:
                continue
            score = 0.0
            for term, query_frequency in term_counts.items():
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                df = self._bm25_df.get(term, 0)
                idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
                norm = frequency + k1 * (1 - b + b * length / max(self._bm25_avg_length, 1))
                score += idf * (frequency * (k1 + 1) / norm) * (1 + math.log(query_frequency))
            if score > 0:
                scores.append((index, score))
        scores.sort(key=lambda pair: pair[1], reverse=True)
        return scores[:limit]

    @staticmethod
    def _overlap(left: str, right: str) -> float:
        def shingles(text: str) -> set[tuple[str, ...]]:
            words = LocalRepository._tokenize(text)
            return {tuple(words[i:i + 8]) for i in range(max(0, len(words) - 7))}
        a, b = shingles(left), shingles(right)
        return len(a & b) / max(min(len(a), len(b)), 1)

    @staticmethod
    def _section_priority(query: str, chunk: dict) -> float:
        section = (chunk.get("section_name") or "").lower()
        content_terms = set(LocalRepository._tokenize(chunk.get("content", "")))
        query_terms = set(LocalRepository._tokenize(query))
        intent = {
            "limitations": {"limitation", "limitations", "weakness", "failure", "constraint"},
            "results": {"result", "results", "experiment", "experiments", "evaluation", "accuracy", "performance", "benchmark"},
            "methods": {"method", "methods", "methodology", "approach", "architecture", "design"},
        }
        section_evidence = {
            "limitations": {"limitation", "limitations", "limited", "weakness", "failure", "constraint", "challenge", "drawback", "risk", "problem"},
            "results": {"result", "results", "experiment", "experiments", "evaluation", "accuracy", "performance", "benchmark", "improved", "outperformed"},
            "methods": {"method", "methods", "methodology", "approach", "architecture", "design", "proposed", "pipeline"},
        }
        preferred = set()
        if query_terms & intent["limitations"]:
            preferred |= {"limitations", "discussion", "threats to validity"}
        if query_terms & intent["results"]:
            preferred |= {"results", "experiments", "experimental setup", "evaluation"}
        if query_terms & intent["methods"]:
            preferred |= {"method", "methods", "methodology", "approach", "architecture"}
        if not preferred:
            preferred = {"method", "methods", "methodology", "approach", "architecture", "results", "discussion", "limitations", "experiments"}
        section_group = next((group for group, sections in {
            "limitations": {"limitations", "discussion", "threats to validity"},
            "results": {"results", "experiments", "experimental setup", "evaluation"},
            "methods": {"method", "methods", "methodology", "approach", "architecture"},
        }.items() if section in sections), None)
        # Extracted headings can be imperfect; only trust a section label when its text
        # also contains words consistent with that section's purpose.
        if section in preferred and section_group and content_terms & section_evidence[section_group]:
            return 1.0
        if section in {"introduction", "related work", "related works"}:
            return -0.5
        return 0.0

    def search_hybrid(self, query: str, limit: int = 6, excluded_chunk_ids: set[str] | None = None) -> list[dict]:
        """Combine top dense and BM25 candidates with RRF, then diversify similar papers."""
        vector = np.asarray(self.model.encode([query], convert_to_numpy=True, normalize_embeddings=True), dtype="float32")
        excluded = excluded_chunk_ids or set()
        all_dense_scores, all_dense_ids = self.index.search(vector, self.index.ntotal)
        dense_candidates = []
        for score, idx in zip(all_dense_scores[0], all_dense_ids[0]):
            if idx < 0 or self.chunks[int(idx)]["chunk_id"] in excluded:
                continue
            dense_candidates.append((float(score), int(idx)))
            if len(dense_candidates) >= 20:
                break
        bm25 = self._bm25_search(query, 20, excluded)
        candidates: dict[int, dict] = {}
        for rank, (score, idx) in enumerate(dense_candidates, start=1):
            candidates[idx] = {
                "similarity_score": float(score), "semantic_rank": rank,
                "bm25_score": None, "bm25_rank": None, "rrf_score": 1 / (60 + rank),
            }
        for rank, (idx, score) in enumerate(bm25, start=1):
            item = candidates.setdefault(idx, {
                "similarity_score": None, "semantic_rank": None,
                "bm25_score": None, "bm25_rank": None, "rrf_score": 0.0,
            })
            item["bm25_score"] = float(score)
            item["bm25_rank"] = rank
            item["rrf_score"] += 1 / (60 + rank)

        ranked = []
        for idx, scores in candidates.items():
            chunk = self.chunks[idx]
            if chunk["chunk_id"] in excluded:
                continue
            selection_score = scores["rrf_score"] + 0.0004 * self._section_priority(query, chunk)
            ranked.append((selection_score, idx, scores))
        ranked.sort(key=lambda item: item[0], reverse=True)

        selected: list[tuple[int, dict]] = []
        skipped_by_paper = []
        counts: Counter[str] = Counter()
        for selection_score, idx, scores in ranked:
            chunk = self.chunks[idx]
            doc_id = chunk["document_id"]
            overlaps = any(doc_id == self.chunks[other_idx]["document_id"] and self._overlap(chunk["content"], self.chunks[other_idx]["content"]) >= 0.16 for other_idx, _ in selected)
            if overlaps:
                continue
            if counts[doc_id] >= 2:
                skipped_by_paper.append((selection_score, idx, scores))
                continue
            selected.append((idx, scores))
            counts[doc_id] += 1
            if len(selected) >= limit:
                break
        # Softly relax the two-per-paper limit only when diverse relevant candidates were insufficient.
        if len(selected) < limit:
            for _, idx, scores in skipped_by_paper:
                chunk = self.chunks[idx]
                doc_id = chunk["document_id"]
                if any(doc_id == self.chunks[other_idx]["document_id"] and self._overlap(chunk["content"], self.chunks[other_idx]["content"]) >= 0.16 for other_idx, _ in selected):
                    continue
                selected.append((idx, scores))
                counts[doc_id] += 1
                if len(selected) >= limit:
                    break
        results = []
        for idx, scores in selected:
            chunk = self.chunks[idx]
            results.append({**chunk, **scores, "document": self.documents[chunk["document_id"]]})
        return results


_repository = None


def get_repository() -> LocalRepository:
    global _repository
    if _repository is None:
        _repository = LocalRepository()
    return _repository
