"""Guest mobile chat. Identity comes from a server-issued session token."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
from collections import defaultdict, deque
from typing import Any
from uuid import uuid4

GUEST_CHANNEL = "guest"


class InvalidGuestToken(Exception):
    pass


class MikeUnavailable(Exception):
    pass


class ReplyInFlight(Exception):
    pass


class RateLimited(Exception):
    pass


class LeadNotReady(Exception):
    pass


_inflight: set[str] = set()
_session_hits: dict[str, deque[float]] = defaultdict(deque)
_ip_hits: dict[str, deque[float]] = defaultdict(deque)
_RATE_WINDOW_SECONDS = 3600
_MAPS_URL = re.compile(r"https?://\S*google\.com/maps/\S+")


def _opening_without_maps(answer: str) -> str:
    text = answer.strip()
    index = text.find("google.com/maps")
    if index == -1:
        return ""
    cut = text[:index].rfind("\n\n")
    if cut == -1:
        return ""
    return text[:cut].strip()


def guest_reply_messages(answer: str) -> list[dict[str, str | None]]:
    from place_messages import place_messages

    messages = []
    opening = _opening_without_maps(answer)
    if opening:
        messages.append({"text": opening, "maps_url": None})
    for outgoing in place_messages(answer):
        source = outgoing.text.strip()
        if opening and source.startswith(opening):
            source = source[len(opening) :].strip()
        if not source:
            continue
        match = _MAPS_URL.search(source)
        if not match:
            messages.append({"text": source, "maps_url": None})
            continue
        text = _MAPS_URL.sub("", source)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        messages.append({"text": text, "maps_url": match.group(0)})
    return messages


def _limit(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    return int(raw) if raw else default


def _prune(hits: deque[float], now: float) -> None:
    while hits and now - hits[0] >= _RATE_WINDOW_SECONDS:
        hits.popleft()


def reset_rate_limits() -> None:
    _session_hits.clear()
    _ip_hits.clear()
    _inflight.clear()


def enforce_rate_limit(*, guest_id: str, client_ip: str) -> None:
    now = time.time()
    session_hits = _session_hits[guest_id]
    ip_hits = _ip_hits[client_ip]
    _prune(session_hits, now)
    _prune(ip_hits, now)
    if len(session_hits) >= _limit("GUEST_LLM_SESSION_LIMIT", 20):
        raise RateLimited
    if len(ip_hits) >= _limit("GUEST_LLM_IP_LIMIT", 60):
        raise RateLimited
    session_hits.append(now)
    ip_hits.append(now)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_session(store: Any) -> dict[str, str]:
    guest_id = str(uuid4())
    token = secrets.token_urlsafe(32)
    await store.create_guest_session(guest_id=guest_id, token_hash=hash_token(token))
    return {"guest_id": guest_id, "token": token}


async def guest_id_for_token(store: Any, token: str) -> str:
    guest_id = await store.guest_id_for_token_hash(hash_token(token))
    if not guest_id:
        raise InvalidGuestToken
    return guest_id


async def thread(store: Any, *, token: str) -> list[dict[str, Any]]:
    guest_id = await guest_id_for_token(store, token)
    return await store.get_thread_messages(GUEST_CHANNEL, guest_id)


async def save_catalog_turn(
    store: Any,
    *,
    token: str,
    question: str,
    text: str,
    place_id: str | None = None,
) -> None:
    guest_id = await guest_id_for_token(store, token)
    await store.append_message(
        GUEST_CHANNEL,
        guest_id,
        role="user",
        content=question,
        metadata={"kind": "catalog"},
    )
    assistant_metadata: dict[str, Any] = {"kind": "catalog"}
    if place_id:
        assistant_metadata["place_id"] = place_id
    await store.append_message(
        GUEST_CHANNEL,
        guest_id,
        role="assistant",
        content=text,
        metadata=assistant_metadata,
    )


async def send_llm(
    store: Any,
    model: Any,
    *,
    token: str,
    text: str,
    client_ip: str = "unknown",
) -> dict[str, Any]:
    from maps_links import sanitize_map_links
    from rag.grounding import catalogue_place_ids
    from rag.mike_service import MikeService, grounded_to_plain_text
    from tma_chat import ensure_place_search
    import bot

    guest_id = await guest_id_for_token(store, token)
    if guest_id in _inflight:
        raise ReplyInFlight
    enforce_rate_limit(guest_id=guest_id, client_ip=client_ip)
    _inflight.add(guest_id)
    try:
        ensure_place_search()
        history = await store.get_ai_context(GUEST_CHANNEL, guest_id)
        try:
            grounded = await MikeService(store).answer(
                text=text,
                history=history,
                model=model,
                places_configured=bot.places is not None,
            )
            answer = grounded_to_plain_text(grounded)
        except Exception as exc:
            raise MikeUnavailable from exc

        lead_ready = grounded.lead_ready or "ЗАЯВКА_ГОТОВА" in answer
        reply = sanitize_map_links(answer.replace("ЗАЯВКА_ГОТОВА", "").strip())
        outgoing = guest_reply_messages(reply)
        place_ids = catalogue_place_ids(grounded.recommendations)
        await store.append_message(
            GUEST_CHANNEL,
            guest_id,
            role="user",
            content=text,
            metadata={"kind": "llm"},
        )
        replies = []
        maps_urls = []
        for index, message in enumerate(outgoing):
            metadata: dict[str, Any] = {"kind": "llm"}
            if message["maps_url"]:
                metadata["maps_url"] = message["maps_url"]
            if index == len(outgoing) - 1 and place_ids:
                metadata["places"] = place_ids
            await store.append_message(
                GUEST_CHANNEL,
                guest_id,
                role="assistant",
                content=message["text"] or "",
                metadata=metadata,
            )
            replies.append(message["text"] or "")
            maps_urls.append(message["maps_url"])
        if lead_ready:
            await store.mark_guest_lead_ready(guest_id)
        return {
            "replies": replies,
            "maps_urls": maps_urls,
            "places": place_ids,
            "lead_ready": lead_ready,
        }
    finally:
        _inflight.discard(guest_id)


def lead_notice(*, guest_id: str, contact: str, dialogue: list[dict[str, str]]) -> str:
    lines = []
    for message in dialogue:
        role = "Клиент" if message["role"] == "user" else "Майк"
        lines.append(f"{role}: {message['content']}")
    return (
        "🏠 Новая заявка на недвижимость\n\n"
        "Источник: guest\n\n"
        f"Guest ID: {guest_id}\n"
        f"Контакт: {contact}\n\n"
        "Диалог:\n"
        f"{chr(10).join(lines)}"
    )


async def submit_lead(
    store: Any,
    *,
    token: str,
    contact: str,
    notify: Any = None,
) -> None:
    guest_id = await guest_id_for_token(store, token)
    if not await store.guest_lead_ready(guest_id):
        raise LeadNotReady
    dialogue = await store.get_ai_context(GUEST_CHANNEL, guest_id, limit=100)
    lead = await store.create_lead(
        GUEST_CHANNEL,
        guest_id,
        snapshot={
            "guest_id": guest_id,
            "contact": contact,
            "dialogue": dialogue,
        },
    )
    if lead and lead.created and notify is not None:
        await notify(lead_notice(guest_id=guest_id, contact=contact, dialogue=dialogue))
