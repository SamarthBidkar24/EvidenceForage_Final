import json
from pathlib import Path

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "research_corpus"
CORPUS_PATH = DATA_DIR / "documents.jsonl"
CHUNKS_PATH = DATA_DIR / "chunks.jsonl"
INDEX_PATH = DATA_DIR / "index.faiss"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_WORDS = 350
OVERLAP_WORDS = 50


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


def build_index(documents: list[dict]) -> tuple[list[dict], int]:
    chunks = [chunk for document in documents for chunk in split_document(document)]
    if not chunks:
        raise RuntimeError("No non-empty document chunks are available to index")
    model = SentenceTransformer(MODEL_NAME, device="cpu")
    vectors = model.encode([chunk["content"] for chunk in chunks], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=True)
    vectors = np.asarray(vectors, dtype="float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_PATH))
    with CHUNKS_PATH.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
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
        if self.index.d != 384:
            raise RuntimeError(f"Expected 384-dimensional index; found {self.index.d}")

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


_repository = None


def get_repository() -> LocalRepository:
    global _repository
    if _repository is None:
        _repository = LocalRepository()
    return _repository
