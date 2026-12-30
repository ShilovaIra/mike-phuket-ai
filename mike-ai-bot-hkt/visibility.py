"""Public catalogue visibility, reused by chat retrieval and RAG."""

from __future__ import annotations


def visible_place_sql(
    *,
    place: str = "place",
    partner: str = "partner",
    advertiser: str = "advertiser",
) -> str:
    return (
        f"{place}.is_active\n"
        f"AND ({place}.partner_id IS NULL OR {partner}.is_active)\n"
        f"AND ({place}.advertiser_id IS NULL OR {advertiser}.is_active)"
    )


# Place is public when it is active and any linked owner is also active.
VISIBLE_PLACE_SQL = visible_place_sql()

VISIBLE_PARTNER_SQL = "partner.is_active"
VISIBLE_ADVERTISER_SQL = "advertiser.is_active"


def place_is_publicly_visible(
    *,
    place_is_active: bool,
    partner_id,
    partner_is_active: bool | None,
    advertiser_id,
    advertiser_is_active: bool | None,
) -> bool:
    if not place_is_active:
        return False
    if partner_id is not None and not partner_is_active:
        return False
    if advertiser_id is not None and not advertiser_is_active:
        return False
    return True
