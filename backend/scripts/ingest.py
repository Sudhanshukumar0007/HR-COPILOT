import argparse
from pathlib import Path

from app.rag.chunker import split
from app.rag.loader import load_documents
from app.rag.vectorstore import _chunk_id, get_store, upsert

DEFAULT_POLICIES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "policies"


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest HR policy documents into ChromaDB.")
    parser.add_argument(
        "--folder",
        type=Path,
        default=DEFAULT_POLICIES_DIR,
        help="Path to the folder containing HR policy files.",
    )
    args = parser.parse_args()

    docs = load_documents(args.folder)
    chunks = split(docs)
    store = get_store()

    # Remove stale vectors from earlier versions of modified policy files.
    desired_ids = {_chunk_id(chunk) for chunk in chunks}
    existing_ids = set(store.get(include=[])["ids"])
    stale_ids = list(existing_ids - desired_ids)
    if stale_ids:
        store.delete(ids=stale_ids)

    upserted = upsert(chunks, store=store)
    total = store._collection.count()

    print(f"Loaded documents: {len(docs)}")
    print(f"Created chunks: {len(chunks)}")
    print(f"Upserted chunks: {upserted}")
    print(f"Total vectors in store: {total}")


if __name__ == "__main__":
    main()
