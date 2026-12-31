from __future__ import annotations

import logging
import os
from uuid import UUID

from rag.documents import (
    contact_urls,
    lexical_score,
    searchable_text_for_knowledge_base,
    searchable_text_for_place,
)
from rag.embeddings import Embedder, EmbeddingError
from rag.indexer import vector_enabled
from rag.models import (
    ENTITY_ADVERTISER,
    ENTITY_PARTNER,
    ENTITY_PLACE,
    SOURCE_CATALOGUE,
    SOURCE_KNOWLEDGE_BASE,
    Candidate,
    QueryAnalysis,
    RetrievalResult,
)
from rag.query_analyzer import _AREAS

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 8
LEXICAL_THRESHOLD = float(os.environ.get("RAG_LEXICAL_THRESHOLD") or "0.18")
SEMANTIC_THRESHOLD = float(os.environ.get("RAG_SEMANTIC_THRESHOLD") or "0.28")


def _area_match(area: str | None, text: str) -> bool | None:
    if not area:
        return None
    needles = _AREAS.get(area, (area.lower(),))
    lowered = text.lower().replace("ё", "е")
    if any(needle in lowered for needle in needles):
        return True
    # Area is not stored as a structured field. Absence is unverified, not a match.
    return False


def _category_match(category: str | None, candidate: Candidate) -> bool:
    if not category:
        return True
    haystack = f"{candidate.category} {candidate.searchable_text}".lower()
    aliases = {
        "cafe": ("cafe", "кафе", "кофе"),
        "restaurant": ("restaurant", "ресторан"),
        "bar": ("bar", "бар"),
        "beach": ("beach", "пляж"),
        "shop": ("shop", "магазин"),
        "excursion": ("excursion", "экскурс", "дайвинг", "diving"),
        "sight": ("sight", "достопримеч", "смотр"),
        "exchange": ("exchange", "обмен"),
        "vehicle": ("vehicle", "байк", "транспорт", "скутер"),
    }
    return any(alias in haystack for alias in aliases.get(category, (category,)))


class KnowledgeRetriever:
    def __init__(self, store, embedder: Embedder | None = None) -> None:
        self.store = store
        self.embedder = embedder

    async def search(
        self,
        query: str,
        analysis: QueryAnalysis,
        *,
        source: str,
        limit: int = DEFAULT_LIMIT,
    ) -> RetrievalResult:
        try:
            if source == SOURCE_KNOWLEDGE_BASE:
                candidates = await self._knowledge_base_candidates()
            else:
                candidates = await self._catalogue_candidates()
            await self._score(query, analysis, candidates)
            ranked = [
                item
                for item in candidates
                if item.relevance >= min(LEXICAL_THRESHOLD, SEMANTIC_THRESHOLD)
                or (analysis.specific_name and analysis.specific_name.lower() in item.name.lower())
            ]
            if analysis.category:
                ranked = [item for item in ranked if _category_match(analysis.category, item)]
            if analysis.area:
                verified = [item for item in ranked if item.area_match]
                if verified:
                    ranked = verified
            ranked.sort(key=lambda item: item.relevance, reverse=True)
            return RetrievalResult(candidates=ranked[:limit], method=self._method())
        except Exception as exc:  # noqa: BLE001
            logger.exception("retrieval_failed")
            return RetrievalResult(
                candidates=[],
                method="failed",
                failed=True,
                error=type(exc).__name__,
            )

    def _method(self) -> str:
        return "hybrid" if self.embedder is not None else "lexical"

    async def _knowledge_base_candidates(self) -> list[Candidate]:
        entries = [entry for entry in await self.store.list_knowledge_base() if entry.is_visible]
        candidates = []
        for entry in entries:
            if entry.place_id is not None:
                entity_type = ENTITY_PLACE
                entity_id = entry.place_id
            elif entry.advertiser_id is not None:
                entity_type = ENTITY_ADVERTISER
                entity_id = entry.advertiser_id
            else:
                entity_type = ENTITY_PARTNER
                entity_id = entry.partner_id
            assert entity_id is not None
            text = searchable_text_for_knowledge_base(entry)
            candidates.append(
                Candidate(
                    source=SOURCE_KNOWLEDGE_BASE,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    name=entry.name,
                    searchable_text=text,
                    category=entry.kind,
                    blurb=entry.blurb,
                    maps_url=entry.maps_url,
                    referral_url=entry.referral_url,
                    knowledge_base_id=entry.id,
                    place_id=entry.place_id,
                    partner_id=entry.partner_id,
                    advertiser_id=entry.advertiser_id,
                    contacts=contact_urls(entry),
                )
            )
        return candidates

    async def _catalogue_candidates(self) -> list[Candidate]:
        kb_place_ids = {
            entry.place_id
            for entry in await self.store.list_knowledge_base()
            if entry.place_id is not None
        }
        categories = {item.id: item for item in await self.store.list_place_categories()}
        candidates = []
        for place in await self.store.list_visible_places():
            if place.id in kb_place_ids:
                continue
            category = categories.get(place.category_id)
            text = searchable_text_for_place(
                name=place.name,
                category_label=category.label if category else "",
                category_slug=category.slug if category else "",
                blurb=place.blurb,
            )
            candidates.append(
                Candidate(
                    source=SOURCE_CATALOGUE,
                    entity_type=ENTITY_PLACE,
                    entity_id=place.id,
                    name=place.name,
                    searchable_text=text,
                    category=category.slug if category else "",
                    blurb=place.blurb or "",
                    maps_url=place.maps_url or "",
                    place_id=place.id,
                    partner_id=place.partner_id,
                    advertiser_id=place.advertiser_id,
                    google_place_id=place.google_place_id,
                    mike_recommends=place.mike_recommends,
                )
            )
        return candidates

    async def _score(
        self,
        query: str,
        analysis: QueryAnalysis,
        candidates: list[Candidate],
    ) -> None:
        semantic_scores: dict[tuple[str, UUID], float] = {}
        if self.embedder is not None and await vector_enabled(self.store):
            try:
                semantic_scores = await self._semantic_scores(query)
            except EmbeddingError:
                logger.warning("semantic_retrieval_unavailable")
        query_text = " ".join(
            part
            for part in (
                query,
                analysis.category or "",
                analysis.area or "",
                " ".join(analysis.preferences),
            )
            if part
        )
        for candidate in candidates:
            candidate.lexical_score = lexical_score(query_text, candidate.searchable_text)
            candidate.semantic_score = semantic_scores.get(
                (candidate.source, candidate.entity_id), 0.0
            )
            candidate.area_match = _area_match(analysis.area, candidate.searchable_text)
            candidate.relevance = max(candidate.lexical_score, candidate.semantic_score)
            if analysis.category and _category_match(analysis.category, candidate):
                candidate.relevance = max(candidate.relevance, LEXICAL_THRESHOLD)
            if candidate.name.lower() in query.lower():
                candidate.relevance = max(candidate.relevance, 0.95)

    async def _semantic_scores(self, query: str) -> dict[tuple[str, UUID], float]:
        assert self.embedder is not None
        vector = await self.embedder.embed_query(query)
        literal = "[" + ",".join(f"{value:.8f}" for value in vector) + "]"
        async with self.store.pool.acquire() as conn:
            has_column = await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_name = 'search_documents' AND column_name = 'embedding'
                )
                """
            )
            if not has_column:
                return {}
            rows = await conn.fetch(
                """
                SELECT source_type, source_id,
                       1 - (embedding <=> $1::vector) AS score
                FROM search_documents
                WHERE embedding IS NOT NULL
                  AND embedding_status = 'indexed'
                """,
                literal,
            )
        mapping = {
            "knowledge_base_place": SOURCE_KNOWLEDGE_BASE,
            "knowledge_base_partner": SOURCE_KNOWLEDGE_BASE,
            "knowledge_base_advertiser": SOURCE_KNOWLEDGE_BASE,
            "catalogue_place": SOURCE_CATALOGUE,
        }
        scores: dict[tuple[str, UUID], float] = {}
        for row in rows:
            source = mapping.get(row["source_type"])
            if source is None or row["score"] is None:
                continue
            scores[(source, row["source_id"])] = float(row["score"])
        return scores
