import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

from app.repository import CORPUS_PATH, DATA_DIR

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
SEARCH_TOPICS = [
    'all:"retrieval augmented generation" OR all:"RAG"',
    'all:"knowledge graph" AND (all:retrieval OR all:LLM)',
    'all:"vector database" OR all:"semantic search"',
    'all:"multi-agent systems" OR all:"agentic AI"',
    'all:"LLM governance" OR all:"AI governance"',
    'all:MLOps OR all:"software engineering"',
]
API_URL = "https://export.arxiv.org/api/query"


def fetch_topic(query: str, count: int = 10) -> list[dict]:
    params = urllib.parse.urlencode({"search_query": query, "start": 0, "max_results": count, "sortBy": "relevance", "sortOrder": "descending"})
    request = urllib.request.Request(f"{API_URL}?{params}", headers={"User-Agent": "EvidenceForge/0.2 academic corpus collector"})
    with urllib.request.urlopen(request, timeout=15) as response:
        root = ET.fromstring(response.read())
    found = []
    for entry in root.findall(f"{ATOM}entry"):
        raw_id = (entry.findtext(f"{ATOM}id") or "").strip()
        if not raw_id:
            continue
        title = " ".join((entry.findtext(f"{ATOM}title") or "").split())
        abstract = " ".join((entry.findtext(f"{ATOM}summary") or "").split())
        authors = [author.findtext(f"{ATOM}name", default="").strip() for author in entry.findall(f"{ATOM}author")]
        published = (entry.findtext(f"{ATOM}published") or "")[:10]
        categories = [c.attrib.get("term", "") for c in entry.findall(f"{ARXIV_NS}primary_category")]
        found.append({
            "document_id": raw_id.rstrip("/").split("/")[-1],
            "title": title,
            "content": abstract,
            "authors": authors,
            "source_url": raw_id,
            "publication_date": published or None,
            "collection_date": date.today().isoformat(),
            "publisher": "arXiv",
            "document_type": "research paper abstract",
            "categories": categories,
        })
    return found


def collect() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    documents = {}
    if CORPUS_PATH.exists():
        with CORPUS_PATH.open(encoding="utf-8") as handle:
            documents = {item["document_id"]: item for item in (json.loads(line) for line in handle if line.strip())}
    errors = []
    for topic in SEARCH_TOPICS:
        try:
            for item in fetch_topic(topic):
                if item["content"]:
                    documents.setdefault(item["document_id"], item)
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as exc:
            errors.append(f"{topic}: {exc.__class__.__name__}: {exc}")
            print(f"Topic collection failed ({exc.__class__.__name__}); continuing with collected documents.")
        # Comply with arXiv API usage guidance without repeated retries.
        time.sleep(3)
        with CORPUS_PATH.open("w", encoding="utf-8") as handle:
            for item in documents.values():
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"Collected {len(documents)} unique abstracts from arXiv.")
    for error in errors:
        print(f"Collection detail: {error}")
    return list(documents.values())
