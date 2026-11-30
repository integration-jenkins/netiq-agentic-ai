"""Build/update the offline NETIQ PDF knowledge index.

Run from the netiq-ai project root:
    python -m scripts.ingest_knowledge
    python -m scripts.ingest_knowledge --force
"""
import argparse
import json
import logging

from app.knowledge.vector_store import get_knowledge_store


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest the configured NETIQ solution document and user manual")
    parser.add_argument("--force", action="store_true", help="Recreate the ChromaDB collection before ingesting")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = get_knowledge_store().ingest(force=args.force)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
