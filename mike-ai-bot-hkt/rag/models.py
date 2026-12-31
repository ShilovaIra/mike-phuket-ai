from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


SOURCE_KNOWLEDGE_BASE = "knowledge_base"
SOURCE_CATALOGUE = "catalogue"
SOURCE_GOOGLE = "google_places"
SOURCE_NONE = "none"

ENTITY_PLACE = "place"
ENTITY_PARTNER = "partner"
ENTITY_ADVERTISER = "advertiser"
ENTITY_EXTERNAL = "external_place"

INTENT_PLACE = "place_recommendation"
INTENT_SERVICE = "service_recommendation"
INTENT_INFO = "general_information"
INTENT_REAL_ESTATE = "real_estate"
INTENT_OUT_OF_SCOPE = "out_of_scope"
INTENT_OTHER = "other"


@dataclass(frozen=True)
class QueryAnalysis:
    intent: str
    category: str | None = None
    area: str | None = None
    preferences: tuple[str, ...] = ()
    open_now: bool = False
    requested_count: int | None = None
    specific_name: str | None = None
    requires_retrieval: bool = False
    raw_query: str = ""
    follow_up: bool = False


@dataclass
class Candidate:
    source: str
    entity_type: str
    entity_id: UUID
    name: str
    searchable_text: str
    category: str = ""
    blurb: str = ""
    maps_url: str = ""
    referral_url: str = ""
    knowledge_base_id: UUID | None = None
    place_id: UUID | None = None
    partner_id: UUID | None = None
    advertiser_id: UUID | None = None
    google_place_id: str | None = None
    mike_recommends: bool = False
    lexical_score: float = 0.0
    semantic_score: float = 0.0
    relevance: float = 0.0
    area_match: bool | None = None
    contacts: tuple[str, ...] = ()


@dataclass
class RetrievalResult:
    candidates: list[Candidate]
    method: str
    failed: bool = False
    error: str = ""


@dataclass
class Recommendation:
    source: str
    entity_type: str
    entity_id: str
    reason: str = ""
    name: str = ""
    maps_url: str = ""
    referral_url: str = ""
    contacts: tuple[str, ...] = ()
    place_id: str | None = None


@dataclass
class GroundedAnswer:
    text: str
    recommendations: list[Recommendation] = field(default_factory=list)
    lead_ready: bool = False
    selected_source: str = SOURCE_NONE
    allow_google: bool = False
    fallback_reason: str = ""
    candidate_count: int = 0
    google_used: bool = False
    invalid_ids: int = 0
    analysis: QueryAnalysis | None = None
    debug: dict[str, Any] = field(default_factory=dict)
