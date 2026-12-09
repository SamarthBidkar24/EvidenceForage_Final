"""Boundedly fetch and index genuine arXiv PDFs for papers already in the corpus."""
import concurrent.futures
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from app.repository import (
    CORPUS_PATH, DATA_DIR, FULLTEXT_CHUNKS_PATH, FULLTEXT_DIR,
    extract_pdf_sections, split_fulltext_sections, build_index,
)

API_URL = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"
MAX_PAPERS = 25
MAX_PDF_BYTES = 40 * 1024 * 1024
TOTAL_BUDGET_SECONDS = 240


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def arxiv_entries(documents: list[dict]) -> dict[str, dict]:
    id_list = ",".join(item["document_id"].split("v")[0] for item in documents)
    url = API_URL + "?" + urllib.parse.urlencode({"id_list": id_list, "max_results": len(documents)})
    request = urllib.request.Request(url, headers={"User-Agent": "EvidenceForge/0.3 academic full-text collector"})
    with urllib.request.urlopen(request, timeout=20) as response:
        root = ET.fromstring(response.read())
    result = {}
    for entry in root.findall(f"{ATOM}entry"):
        raw_id = (entry.findtext(f"{ATOM}id") or "").rstrip("/").split("/")[-1]
        result[raw_id.split("v")[0]] = {
            "title": " ".join((entry.findtext(f"{ATOM}title") or "").split()),
            "pdf_url": next((link.attrib["href"] for link in entry.findall(f"{ATOM}link") if link.attrib.get("title") == "pdf"), ""),
        }
    return result


def relevance(document: dict) -> int:
    title = document["title"].lower()
    score = 0
    for term, weight in (("rag", 6), ("retrieval", 5), ("multi-hop", 4), ("multihop", 4), ("graphrag", 5), ("knowledge graph", 3), ("hybrid search", 4), ("search", 2), ("question answering", 3)):
        if term in title:
            score += weight
    return score


def candidates(documents: list[dict], entries: dict[str, dict]) -> list[tuple[dict, str]]:
    found = []
    for document in documents:
        info = entries.get(document["document_id"].split("v")[0])
        if not info or relevance(document) == 0:
            continue
        # Match the official arXiv record before associating a PDF with this preserved ID.
        normalize = lambda value: re.sub(r"[^a-z0-9]+", "", value.lower())
        if normalize(info["title"]) != normalize(document["title"]):
            print(f"Skipped title mismatch for {document['document_id']}: {info['title']}")
            continue
        if info["pdf_url"]:
            found.append((document, info["pdf_url"]))
    found.sort(key=lambda pair: relevance(pair[0]), reverse=True)
    return found[:MAX_PAPERS]


def download_one(item: tuple[dict, str], deadline: float) -> tuple[str, Path | None, str | None]:
    document, url = item
    FULLTEXT_DIR.mkdir(parents=True, exist_ok=True)
    target = FULLTEXT_DIR / f"{document['document_id']}.pdf"
    if target.exists() and target.stat().st_size > 2048:
        return document["document_id"], target, None
    error = None
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "EvidenceForge/0.3 academic corpus collector"})
            with urllib.request.urlopen(req, timeout=min(15, remaining)) as response:
                payload = response.read(MAX_PDF_BYTES + 1)
            if len(payload) > MAX_PDF_BYTES:
                raise ValueError("PDF exceeded 40 MiB limit")
            if not payload.startswith(b"%PDF-"):
                raise ValueError("arXiv response was not a PDF")
            temp = target.with_suffix(".pdf.part")
            temp.write_bytes(payload)
            temp.replace(target)
            return document["document_id"], target, None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            if attempt == 0 and deadline - time.monotonic() > 2:
                time.sleep(0.5)
    return document["document_id"], None, error or "overall download budget expired"


def main() -> None:
    started = time.monotonic()
    documents = read_jsonl(CORPUS_PATH)
    if len(documents) < 60:
        raise RuntimeError(f"Expected to preserve at least 60 abstract documents; found {len(documents)}")
    existing_fulltext = [doc for doc in documents if doc.get("content_availability") == "full_text" and doc.get("pdf_url")]
    if existing_fulltext and all((FULLTEXT_DIR / f"{doc['document_id']}.pdf").exists() for doc in existing_fulltext):
        # Reuse locally collected PDFs for a repeat index build; no API or PDF request is made.
        entries = {doc["document_id"].split("v")[0]: {"title": doc["title"], "pdf_url": doc["pdf_url"]} for doc in existing_fulltext}
        selected = [(doc, doc["pdf_url"]) for doc in existing_fulltext]
        downloaded = [(doc["document_id"], FULLTEXT_DIR / f"{doc['document_id']}.pdf") for doc in existing_fulltext]
        failed = []
        print(f"Reusing {len(selected)} previously verified arXiv PDFs from the local collection.")
    else:
        entries = arxiv_entries(documents)
        selected = candidates(documents, entries)
        print(f"Selected {len(selected)} official arXiv records for bounded PDF collection (maximum {MAX_PAPERS}).")
        deadline = started + TOTAL_BUDGET_SECONDS
        downloaded = []
        failed = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(download_one, item, deadline) for item in selected]
            for future in concurrent.futures.as_completed(futures, timeout=TOTAL_BUDGET_SECONDS):
                doc_id, path, error = future.result()
                if path:
                    downloaded.append((doc_id, path))
                else:
                    failed.append((doc_id, error))
    print(f"PDFs available: {len(downloaded)}; failed/skipped downloads: {len(failed)}.")
    for doc_id, error in failed:
        print(f"PDF unavailable {doc_id}: {error}")

    # Load cached local encoder once; no network/model regeneration when already cached.
    from sentence_transformers import SentenceTransformer
    encoder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
    base_by_id = {doc["document_id"]: doc for doc in documents}
    existing_chunks = read_jsonl(FULLTEXT_CHUNKS_PATH) if FULLTEXT_CHUNKS_PATH.exists() else []
    chunks_by_doc = {chunk["document_id"]: chunk for chunk in existing_chunks}
    parsed = 0
    parse_errors = []
    for doc_id, pdf_path in downloaded:
        try:
            sections = extract_pdf_sections(pdf_path)
            if not sections or sum(len(section["content"].split()) for section in sections) < 500:
                raise ValueError("PDF text extraction returned too little searchable text")
            new_chunks = split_fulltext_sections(base_by_id[doc_id], sections, encoder.tokenizer)
            if not new_chunks:
                raise ValueError("No full-text chunks were produced")
            existing_chunks = [c for c in existing_chunks if c["document_id"] != doc_id]
            existing_chunks.extend(new_chunks)
            doc = base_by_id[doc_id]
            info = entries[doc_id.split("v")[0]]
            doc.update({
                "pdf_url": info["pdf_url"],
                "content_availability": "full_text",
                "full_text_collection_date": date.today().isoformat(),
                "full_text_word_count": sum(len(section["content"].split()) for section in sections),
            })
            parsed += 1
            print(f"Parsed {doc_id}: {len(new_chunks)} chunks, sections={', '.join(dict.fromkeys(c['section_name'] for c in new_chunks))}")
        except Exception as exc:
            parse_errors.append((doc_id, f"{type(exc).__name__}: {exc}"))
            print(f"Extraction failed {doc_id}: {type(exc).__name__}: {exc}")
    for document in documents:
        document.setdefault("content_availability", "abstract")
    if not existing_chunks and parsed == 0:
        print("No full-text papers parsed; original corpus and index were left unchanged.")
        return
    temp_chunks = FULLTEXT_CHUNKS_PATH.with_suffix(".jsonl.staged")
    temp_chunks.write_text("".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in existing_chunks), encoding="utf-8")
    # build_index creates and validates staged FAISS/chunk/document outputs and makes a backup before replacement.
    all_chunks, dimension = build_index(documents, existing_chunks)
    temp_chunks.replace(FULLTEXT_CHUNKS_PATH)
    print(f"Papers parsed this run: {parsed}; prior full-text chunks retained: {len(existing_chunks)}.")
    print(f"Documents: {len(documents)}; abstract chunks: {len(documents)}; full-text chunks: {len(existing_chunks)}; total index chunks: {len(all_chunks)}; dimension: {dimension}; index size: {(DATA_DIR / 'index.faiss').stat().st_size} bytes.")
    print(f"Index build elapsed: {time.monotonic() - started:.1f}s.")
    for doc_id, error in parse_errors:
        print(f"Parse detail {doc_id}: {error}")


if __name__ == "__main__":
    main()
