from __future__ import annotations

from pathlib import Path

import asyncpg

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


async def apply_schema(conn: asyncpg.Connection) -> None:
    await conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
    await conn.execute(
        "ALTER TABLE IF EXISTS partner_types "
        "ADD COLUMN IF NOT EXISTS follow_up_text TEXT NOT NULL DEFAULT ''"
    )
    await _apply_vector_schema(conn)


async def _apply_vector_schema(conn: asyncpg.Connection) -> None:
    installed = await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
    )
    if not installed:
        return
    await conn.execute(
        "ALTER TABLE IF EXISTS search_documents "
        "ADD COLUMN IF NOT EXISTS embedding vector"
    )
    try:
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS search_documents_embedding_hnsw
                ON search_documents
                USING hnsw (embedding vector_cosine_ops)
            """
        )
    except Exception:
        # Exact search still works without an ANN index on a small catalogue.
        pass


async def apply_schema_pool(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await apply_schema(conn)
