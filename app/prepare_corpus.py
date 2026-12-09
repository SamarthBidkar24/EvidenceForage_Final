from app.collect_corpus import collect
from app.repository import build_index


def main():
    documents = collect()
    if not documents:
        raise SystemExit("No abstracts were collected; index was not built.")
    chunks, dimension = build_index(documents)
    print(f"Built FAISS IndexFlatIP with {len(chunks)} chunks, dimension={dimension}.")


if __name__ == "__main__":
    main()
