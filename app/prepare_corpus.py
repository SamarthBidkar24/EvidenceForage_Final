from app.collect_corpus import collect
from app.repository import FULLTEXT_CHUNKS_PATH, build_index
import json


def main():
    documents = collect()
    if not documents:
        raise SystemExit("No abstracts were collected; index was not built.")
    fulltext_chunks = []
    if FULLTEXT_CHUNKS_PATH.exists():
        with FULLTEXT_CHUNKS_PATH.open(encoding="utf-8") as handle:
            fulltext_chunks = [json.loads(line) for line in handle if line.strip()]
    chunks, dimension = build_index(documents, fulltext_chunks)
    print(f"Built FAISS IndexFlatIP with {len(chunks)} chunks, dimension={dimension}.")


if __name__ == "__main__":
    main()
