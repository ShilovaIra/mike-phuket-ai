from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from rag.models import (
    ENTITY_EXTERNAL,
    SOURCE_GOOGLE,
    Candidate,
    GroundedAnswer,
    QueryAnalysis,
    Recommendation,
)
from rag.retriever import _category_match

logger = logging.getLogger(__name__)


def parse_model_output(raw: str) -> tuple[str, list[dict[str, Any]], bool]:
    text = raw.strip()
    lead_ready = "ЗАЯВКА_ГОТОВА" in text
    cleaned = text.replace("ЗАЯВКА_ГОТОВА", "").strip()
    payload = _extract_json(cleaned)
    if payload is None:
        return cleaned, [], lead_ready
    answer = str(payload.get("answer") or "").strip() or cleaned
    recommendations = payload.get("recommendations") or []
    if not isinstance(recommendations, list):
        recommendations = []
    if payload.get("lead_ready") is True:
        lead_ready = True
    return answer.replace("ЗАЯВКА_ГОТОВА", "").strip(), recommendations, lead_ready


def _extract_json(text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None


def recommendation_fits_request(candidate: Candidate, analysis: QueryAnalysis | None) -> bool:
    if analysis is None:
        return True
    if analysis.category and not _category_match(analysis.category, candidate):
        return False
    if analysis.area and candidate.area_match is False:
        return False
    return True


def validate_recommendations(
    raw_items: list[dict[str, Any]],
    candidates: list[Candidate],
    analysis: QueryAnalysis | None = None,
) -> tuple[list[Recommendation], int]:
    allowed = {(item.entity_type, str(item.entity_id)): item for item in candidates}
    accepted: list[Recommendation] = []
    seen: set[tuple[str, str]] = set()
    invalid = 0
    for item in raw_items:
        if not isinstance(item, dict):
            invalid += 1
            continue
        entity_type = str(item.get("entity_type") or "")
        entity_id = str(item.get("entity_id") or "")
        key = (entity_type, entity_id)
        candidate = allowed.get(key)
        if candidate is None or not recommendation_fits_request(candidate, analysis):
            invalid += 1
            logger.info("invalid_recommendation_id", extra={"entity_type": entity_type})
            continue
        if key in seen:
            continue
        seen.add(key)
        accepted.append(_from_candidate(candidate, str(item.get("reason") or "")))
    return accepted, invalid


def _from_candidate(candidate: Candidate, reason: str) -> Recommendation:
    return Recommendation(
        source=candidate.source,
        entity_type=candidate.entity_type,
        entity_id=str(candidate.entity_id),
        reason=reason,
        name=candidate.name,
        maps_url=candidate.maps_url,
        referral_url=candidate.referral_url,
        contacts=candidate.contacts,
        place_id=str(candidate.place_id) if candidate.place_id else None,
    )


def catalogue_place_ids(recommendations: list[Recommendation]) -> list[str]:
    ids = []
    seen = set()
    for item in recommendations:
        place_id = item.place_id
        if item.entity_type == "place" and item.source != SOURCE_GOOGLE and place_id:
            if place_id not in seen:
                ids.append(place_id)
                seen.add(place_id)
        elif item.entity_type == "place" and item.source == "catalogue":
            if item.entity_id not in seen:
                ids.append(item.entity_id)
                seen.add(item.entity_id)
    return ids


def external_recommendations(places: list[Any]) -> list[Recommendation]:
    result = []
    for place in places:
        google_id = getattr(place, "place_id", "") or ""
        result.append(
            Recommendation(
                source=SOURCE_GOOGLE,
                entity_type=ENTITY_EXTERNAL,
                entity_id=google_id,
                name=getattr(place, "name", ""),
                maps_url=getattr(place, "maps_url", ""),
            )
        )
    return result


def append_canonical_links(answer: str, recommendations: list[Recommendation]) -> str:
    blocks = [answer.strip()] if answer.strip() else []
    for item in recommendations:
        lines = [item.name] if item.name else []
        if item.reason:
            lines.append(item.reason)
        if item.referral_url and item.referral_url not in answer:
            lines.append(item.referral_url)
        for contact in item.contacts:
            if contact not in answer:
                lines.append(contact)
        if item.maps_url and item.maps_url not in answer:
            lines.append(item.maps_url)
        extras = [line for line in lines if line and line != item.name and line != item.reason]
        if item.name and item.name not in answer:
            block = "\n".join(line for line in lines if line)
            if block:
                blocks.append(block)
        elif extras:
            blocks.append("\n".join(extras))
    return "\n\n".join(blocks).strip()
