from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from rag.documents import (
    SOURCE_CATALOGUE_PLACE,
    content_hash,
    knowledge_base_source_id,
    knowledge_base_source_type,
    searchable_text_for_knowledge_base,
    searchable_text_for_place,
)
from rag.embeddings import Embedder, EmbeddingError

logger = logging.getLogger(__name__)


async def vector_enabled(store) -> bool:
    async with store.pool.acquire() as conn:
        return bool(
            await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )
        )


async def upsert_document(
    store,
    *,
    source_type: str,
    source_id: UUID,
    searchable_text: str,
    knowledge_base_id: UUID | None = None,
) -> dict[str, Any]:
    digest = content_hash(searchable_text)
    async with store.pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO search_documents (
                source_type, source_id, knowledge_base_id, searchable_text,
                content_hash, embedding_status, updated_at
            )
            VALUES ($1, $2, $3, $4, $5, 'pending', now())
            ON CONFLICT (source_type, source_id) DO UPDATE SET
                knowledge_base_id = EXCLUDED.knowledge_base_id,
                searchable_text = EXCLUDED.searchable_text,
                content_hash = EXCLUDED.content_hash,
                embedding_status = CASE
                    WHEN search_documents.content_hash = EXCLUDED.content_hash
                         AND search_documents.embedding_status = 'indexed'
                    THEN search_documents.embedding_status
                    ELSE 'pending'
                END,
                embedding_error = CASE
                    WHEN search_documents.content_hash = EXCLUDED.content_hash
                         AND search_documents.embedding_status = 'indexed'
                    THEN search_documents.embedding_error
                    ELSE NULL
                END,
                updated_at = now()
            RETURNING id, content_hash, embedding_status, searchable_text
            """,
            source_type,
            source_id,
            knowledge_base_id,
            searchable_text,
            digest,
        )
    return dict(row)


async def mark_failed(store, document_id: UUID, error: str) -> None:
    async with store.pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE search_documents
            SET embedding_status = 'failed',
                embedding_error = $2,
                updated_at = now()
            WHERE id = $1
            """,
            document_id,
            error[:500],
        )


async def store_embedding(
    store,
    document_id: UUID,
    *,
    vector: list[float],
    model: str,
) -> None:
    literal = "[" + ",".join(f"{value:.8f}" for value in vector) + "]"
    async with store.pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE search_documents
            SET embedding = $2::vector,
                embedding_model = $3,
                embedding_status = 'indexed',
                embedding_error = NULL,
                indexed_at = now(),
                updated_at = now()
            WHERE id = $1
            """,
            document_id,
            literal,
            model,
        )


async def embed_document(store, document_id: UUID, text: str, embedder: Embedder) -> bool:
    if not await vector_enabled(store):
        return False
    try:
        vector = await embedder.embed_query(text)
        await store_embedding(store, document_id, vector=vector, model=embedder.model)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("indexing_failed", extra={"document_id": str(document_id)})
        await mark_failed(store, document_id, type(exc).__name__)
        return False


async def refresh_knowledge_base(store, embedder: Embedder | None = None) -> None:
    entries = await store.list_knowledge_base()
    for entry in entries:
        document = await upsert_document(
            store,
            source_type=knowledge_base_source_type(entry),
            source_id=knowledge_base_source_id(entry),
            searchable_text=searchable_text_for_knowledge_base(entry),
            knowledge_base_id=entry.id,
        )
        if embedder is not None and document["embedding_status"] != "indexed":
            await embed_document(store, document["id"], document["searchable_text"], embedder)


async def refresh_catalogue(store, embedder: Embedder | None = None) -> None:
    places = await store.list_places()
    categories = {item.id: item for item in await store.list_place_categories()}
    kb_place_ids = {
        entry.place_id
        for entry in await store.list_knowledge_base()
        if entry.place_id is not None
    }
    for place in places:
        if place.id in kb_place_ids:
            continue
        category = categories.get(place.category_id)
        document = await upsert_document(
            store,
            source_type=SOURCE_CATALOGUE_PLACE,
            source_id=place.id,
            searchable_text=searchable_text_for_place(
                name=place.name,
                category_label=category.label if category else "",
                category_slug=category.slug if category else "",
                blurb=place.blurb,
            ),
        )
        if embedder is not None and document["embedding_status"] != "indexed":
            await embed_document(store, document["id"], document["searchable_text"], embedder)


async def refresh_all(store, embedder: Embedder | None = None) -> dict[str, int]:
    await refresh_knowledge_base(store, embedder)
    await refresh_catalogue(store, embedder)
    async with store.pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT embedding_status, count(*) AS n FROM search_documents GROUP BY embedding_status"
        )
    return {row["embedding_status"]: row["n"] for row in rows}


async def safe_refresh(store, embedder: Embedder | None = None) -> None:
    try:
        await refresh_all(store, embedder)
    except Exception:
        logger.exception("search_index_refresh_failed")


async def index_status_for_kb(store) -> dict[str, dict[str, Any]]:
    async with store.pool.acquire() as conn:
        if not await conn.fetchval("SELECT to_regclass('public.search_documents')"):
            return {}
        rows = await conn.fetch(
            """
            SELECT knowledge_base_id, embedding_status, indexed_at, embedding_error
            FROM search_documents
            WHERE knowledge_base_id IS NOT NULL
            """
        )
    result = {}
    for row in rows:
        result[str(row["knowledge_base_id"])] = {
            "index_status": row["embedding_status"],
            "indexed_at": row["indexed_at"].isoformat() if row["indexed_at"] else None,
        }
    return result
