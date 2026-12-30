from __future__ import annotations

from rag.models import SOURCE_CATALOGUE, SOURCE_KNOWLEDGE_BASE, Candidate, QueryAnalysis
from rag.retriever import LEXICAL_THRESHOLD, SEMANTIC_THRESHOLD


def is_relevant(candidate: Candidate) -> bool:
    return candidate.relevance >= min(LEXICAL_THRESHOLD, SEMANTIC_THRESHOLD)


def sufficient(candidates: list[Candidate], analysis: QueryAnalysis) -> bool:
    relevant = [item for item in candidates if is_relevant(item)]
    if analysis.area:
        verified = [item for item in relevant if item.area_match]
        if not verified:
            return False
        relevant = verified
    return bool(relevant)


def rank(candidates: list[Candidate], analysis: QueryAnalysis) -> list[Candidate]:
    def key(item: Candidate):
        constraint_penalty = 0
        if analysis.area and item.area_match is False:
            constraint_penalty = 1
        source_rank = 0 if item.source == SOURCE_KNOWLEDGE_BASE else 1
        business = 0
        if item.source == SOURCE_KNOWLEDGE_BASE:
            business = 0
        elif item.mike_recommends:
            business = 1
        else:
            business = 2
        return (
            constraint_penalty,
            -item.relevance,
            source_rank,
            business,
            item.name.lower(),
            str(item.entity_id),
        )

    ranked = [item for item in candidates if is_relevant(item)]
    if analysis.area:
        verified = [item for item in ranked if item.area_match]
        if verified:
            ranked = verified
        else:
            ranked = []
    ranked.sort(key=key)
    return _dedupe(ranked)


def _dedupe(candidates: list[Candidate]) -> list[Candidate]:
    seen_places: set[str] = set()
    seen_entities: set[tuple[str, str]] = set()
    result = []
    for item in candidates:
        entity_key = (item.entity_type, str(item.entity_id))
        if entity_key in seen_entities:
            continue
        if item.place_id is not None:
            place_key = str(item.place_id)
            if place_key in seen_places:
                continue
            seen_places.add(place_key)
        seen_entities.add(entity_key)
        result.append(item)
    return result
