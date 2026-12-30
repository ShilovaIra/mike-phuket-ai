#!/usr/bin/env python3
"""Rebuild search documents and embeddings for the knowledge base and catalogue.

  python -m scripts.reindex_knowledge_base
  docker compose run --rm bot python scripts/reindex_knowledge_base.py
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from db.store import SessionStore
from db.url import resolve_database_url
from rag.embeddings import embedder_from_env
from rag.indexer import refresh_all


async def _main() -> None:
    load_dotenv()
    database_url = resolve_database_url()
    if not database_url:
        raise SystemExit("DATABASE_URL or POSTGRES_* is required")
    store = await SessionStore.create(database_url)
    try:
        counts = await refresh_all(store, embedder_from_env())
        print("index counts:", counts or {"pending": 0})
    finally:
        await store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Reindex knowledge base and catalogue")
    parser.parse_args(argv)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
