from __future__ import annotations

import hashlib
from typing import Iterable
from uuid import UUID

from advertisers import contact_links
from knowledge_base import KnowledgeBaseEntry


SOURCE_KB_PLACE = "knowledge_base_place"
SOURCE_KB_PARTNER = "knowledge_base_partner"
SOURCE_KB_ADVERTISER = "knowledge_base_advertiser"
SOURCE_CATALOGUE_PLACE = "catalogue_place"


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parts(*values: str | None) -> str:
    return " ".join(part.strip() for part in values if part and str(part).strip())


def knowledge_base_source_type(entry: KnowledgeBaseEntry) -> str:
    if entry.place_id is not None:
        return SOURCE_KB_PLACE
    if entry.advertiser_id is not None:
        return SOURCE_KB_ADVERTISER
    return SOURCE_KB_PARTNER


def knowledge_base_source_id(entry: KnowledgeBaseEntry) -> UUID:
    if entry.place_id is not None:
        return entry.place_id
    if entry.advertiser_id is not None:
        return entry.advertiser_id
    assert entry.partner_id is not None
    return entry.partner_id


def searchable_text_for_knowledge_base(entry: KnowledgeBaseEntry) -> str:
    return _parts(entry.name, entry.kind, entry.blurb)


def searchable_text_for_place(
    *,
    name: str,
    category_label: str,
    category_slug: str,
    blurb: str | None,
) -> str:
    return _parts(name, category_label, category_slug, blurb)


def contact_urls(entry: KnowledgeBaseEntry) -> tuple[str, ...]:
    return tuple(item["url"] for item in contact_links(entry) if item.get("url"))


def tokens(text: str) -> set[str]:
    cleaned = []
    current = []
    for char in text.lower().replace("ё", "е"):
        if char.isalnum() or char in {"-", "_"}:
            current.append(char)
        elif current:
            cleaned.append("".join(current))
            current = []
    if current:
        cleaned.append("".join(current))
    return {token for token in cleaned if len(token) >= 2}


def lexical_score(query: str, document: str) -> float:
    query_tokens = tokens(query)
    if not query_tokens:
        return 0.0
    document_tokens = tokens(document)
    if not document_tokens:
        return 0.0
    lowered = document.lower().replace("ё", "е")
    hits = 0
    for token in query_tokens:
        stem = token[:5] if len(token) >= 5 else token
        if token in document_tokens or stem in lowered:
            hits += 1
    return hits / len(query_tokens)


def cosine_similarity(left: Iterable[float], right: Iterable[float]) -> float:
    a = list(left)
    b = list(right)
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
