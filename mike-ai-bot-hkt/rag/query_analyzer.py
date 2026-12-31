from __future__ import annotations

import json
import logging
import math
import os
import re
from collections import Counter

from rag.documents import cosine_similarity
from rag.embeddings import Embedder
from rag.models import (
    INTENT_INFO,
    INTENT_OTHER,
    INTENT_OUT_OF_SCOPE,
    INTENT_PLACE,
    INTENT_REAL_ESTATE,
    INTENT_SERVICE,
    QueryAnalysis,
)

logger = logging.getLogger(__name__)

_AREAS = {
    "Rawai": ("раваи", "rawai"),
    "Patong": ("патонг", "patong"),
    "Kata": ("ката", "kata"),
    "Karon": ("карон", "karon"),
    "Phuket Town": ("пхукет таун", "phuket town", "город пхукет"),
    "Kamala": ("камала", "kamala"),
    "Bang Tao": ("банг тао", "bang tao", "бангтао"),
    "Chalong": ("чалонг", "chalong"),
    "Nai Harn": ("най харн", "nai harn", "найхарн"),
    "Kata Noi": ("ката ной", "kata noi"),
}

_PREFERENCES = {
    "quiet": ("тих", "спокойн", "quiet"),
    "remote_work": ("ноутбук", "поработать", "laptop", "wifi", "вайфай", "remote", "remotely"),
    "laptop_friendly": ("ноутбук", "laptop"),
    "sunset": ("закат", "sunset"),
}

# Prototype descriptions for nearest-meaning classification of the current turn.
# History is not mixed into these scores. Whole-query similarity decides intent;
# a landmark or work mention does not override a place or service request.
_PROTOTYPES: tuple[tuple[str, str | None, str], ...] = (
    (INTENT_PLACE, "cafe", "cafe coffee shop кофейня кафе кофе find a cafe"),
    (INTENT_PLACE, "restaurant", "restaurant eat dinner food ресторан поесть поужинать еда кухня"),
    (INTENT_PLACE, "bar", "bar pub cocktail бар паб коктейль"),
    (INTENT_PLACE, "beach", "beach swim shore пляж пляжи купание берег моря"),
    (INTENT_PLACE, "shop", "market shop souvenirs shopping surf рынок рынки базар магазин сувениры шопинг серфинг"),
    (INTENT_PLACE, "excursion", "excursion diving snorkeling экскурсия дайвинг снорклинг diving"),
    (INTENT_PLACE, "sight", "attraction viewpoint sunset достопримечательность смотровая закат"),
    (INTENT_SERVICE, "exchange", "exchange money currency dollars baht обмен обменять поменять валюта деньги доллары баты курс"),
    (INTENT_SERVICE, "vehicle", "bike scooter motorcycle transport байк скутер мотоцикл транспорт аренда байка"),
    (INTENT_REAL_ESTATE, None, "rent buy home apartment villa house room квартира вилла дом комната жилье аренда снять купить спальни"),
    (INTENT_INFO, None, "weather visa history directions погода виза история что такое как добраться"),
    (INTENT_OUT_OF_SCOPE, None, "job employment vacancy career hire работа вакансия подработка устроиться"),
    (INTENT_OUT_OF_SCOPE, None, "book hotel hostel guesthouse reservation забронировать отель хостел гестхаус"),
    (INTENT_OUT_OF_SCOPE, None, "rent buy office commercial premises land shop property buy a shop rent a shop купить магазин снять офис офис земля коммерческая недвижимость"),
    (INTENT_OUT_OF_SCOPE, None, "unrelated capital country homework programming taxes столица страны"),
    ("follow_up", None, "closer nearby another one поближе ближе ещё еще там же тот же вариант рядом"),
)

_STOP = {
    "где",
    "какой",
    "какие",
    "какая",
    "можно",
    "для",
    "что",
    "сегодня",
    "стоит",
    "посмотреть",
    "посетить",
    "найти",
    "хочу",
    "посоветуй",
    "подскажи",
    "пожалуйста",
    "мне",
    "или",
    "про",
    "как",
    "это",
    "есть",
    "на",
    "find",
    "the",
    "and",
    "for",
    "can",
    "where",
    "near",
    "with",
    "from",
    "that",
    "this",
    "please",
    "want",
    "need",
    "what",
    "who",
    "how",
    "you",
    "your",
}

_OPEN_NOW = re.compile(r"сейчас открыт|открыто сейчас|open now", re.I)

_LLM_PROMPT = """
Classify the CURRENT user message for a Phuket travel guide.
The current explicit request always wins. Use earlier user messages only when the current message is an ambiguous follow-up such as "а поближе?" or "а там?".
Judge the whole request, not a single word.
Return JSON only:
{"intent":"place_recommendation|service_recommendation|general_information|real_estate|out_of_scope|other","category":"cafe|restaurant|bar|beach|shop|excursion|sight|exchange|vehicle|null","area":null,"preferences":[],"open_now":false,"follow_up":false,"requires_retrieval":false}
Supported: Phuket places and attractions, tourist services, restaurants, cafes, beaches, markets, shops, currency exchange, transport, excursions, general tourism information, and residential rent or purchase.
out_of_scope: job search or employment help, booking a hotel/hostel/guesthouse, renting or buying commercial property such as an office, shop premises, or land, and unrelated requests outside that scope.
Examples:
- "Find me a job" -> out_of_scope
- "Find a cafe where I can work remotely" -> place_recommendation, cafe
- "Recommend a restaurant near my hotel" -> place_recommendation, restaurant
- "Find me an apartment to rent" -> real_estate
- "Where can I exchange money?" -> service_recommendation, exchange
A hotel name used as a landmark is not a hotel booking. Visiting a shop is not buying commercial property.
Markets and shopping are shop. Currency exchange is exchange and service_recommendation, and it requires retrieval.
"""


def _fold(text: str) -> str:
    return text.lower().replace("ё", "е")


def _stems(text: str) -> list[str]:
    words = re.findall(r"[0-9a-zа-я]{3,}", _fold(text))
    stems = []
    for word in words:
        if word in _STOP:
            continue
        stems.append(word[:4])
    return stems


_PROTO_STEMS = {index: _stems(text) for index, (_, _, text) in enumerate(_PROTOTYPES)}
_DOC_FREQ = Counter(stem for stems in _PROTO_STEMS.values() for stem in set(stems))
_PROTO_COUNT = len(_PROTOTYPES)


def _vector(stems: list[str]) -> dict[str, float]:
    counts = Counter(stems)
    vector = {}
    for stem, count in counts.items():
        idf = math.log((_PROTO_COUNT + 1) / (_DOC_FREQ[stem] + 0.5))
        vector[stem] = (1 + math.log(count)) * max(idf, 0.1)
    return vector


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(value * right.get(key, 0.0) for key, value in left.items())
    norm_left = sum(value * value for value in left.values()) ** 0.5
    norm_right = sum(value * value for value in right.values()) ** 0.5
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


_PROTO_VECTORS = {index: _vector(stems) for index, stems in _PROTO_STEMS.items()}


def _area_in(text: str) -> str | None:
    folded = _fold(text)
    for label, needles in _AREAS.items():
        if any(needle in folded for needle in needles):
            return label
    return None


def _preferences_in(text: str) -> tuple[str, ...]:
    folded = _fold(text)
    return tuple(name for name, needles in _PREFERENCES.items() if any(needle in folded for needle in needles))


def _classify_current(text: str) -> tuple[str, str | None, float, bool]:
    query = _vector(_stems(text))
    scored = []
    for index, (intent, category, _) in enumerate(_PROTOTYPES):
        scored.append((_cosine(query, _PROTO_VECTORS[index]), intent, category))
    scored.sort(key=lambda item: item[0], reverse=True)
    follow_score = max(score for score, intent, _ in scored if intent == "follow_up")
    supported = [
        item
        for item in scored
        if item[1] not in {"follow_up", INTENT_OUT_OF_SCOPE}
    ]
    unsupported = [item for item in scored if item[1] == INTENT_OUT_OF_SCOPE]
    supported_score, supported_intent, supported_category = supported[0]
    unsupported_score = unsupported[0][0] if unsupported else 0.0
    topical_score = max(supported_score, unsupported_score)
    if follow_score >= 0.25 and follow_score > topical_score:
        return "follow_up", None, follow_score, True
    # A supported tourist or housing reading wins when it is present and not
    # clearly weaker than an unsupported reading of the same sentence.
    if supported_score >= 0.12 and supported_score + 0.02 >= unsupported_score:
        return supported_intent, supported_category, supported_score, False
    if unsupported_score >= 0.12:
        return INTENT_OUT_OF_SCOPE, None, unsupported_score, False
    if supported_score >= 0.12:
        return supported_intent, supported_category, supported_score, False
    return INTENT_OTHER, None, topical_score, False


def _analysis_from_parts(
    text: str,
    *,
    intent: str,
    category: str | None,
    follow_up: bool,
) -> QueryAnalysis:
    requires_retrieval = intent in {INTENT_PLACE, INTENT_SERVICE}
    return QueryAnalysis(
        intent=intent,
        category=category,
        area=_area_in(text),
        preferences=_preferences_in(text),
        open_now=bool(_OPEN_NOW.search(text)),
        requested_count=None,
        specific_name=None,
        requires_retrieval=requires_retrieval,
        raw_query=text,
        follow_up=follow_up,
    )


def _last_explicit(history: list[dict] | None) -> QueryAnalysis | None:
    if not history:
        return None
    for message in reversed(history):
        if message.get("role") != "user" or not message.get("content"):
            continue
        prior = analyze_query(str(message["content"]), None)
        if prior.follow_up or prior.intent == INTENT_OTHER:
            continue
        return prior
    return None


def _inherit(current: QueryAnalysis, history: list[dict] | None) -> QueryAnalysis:
    previous = _last_explicit(history)
    if previous is None:
        return current
    if current.intent != INTENT_OTHER:
        return current
    if not current.follow_up and previous.intent != INTENT_REAL_ESTATE:
        return current
    return QueryAnalysis(
        intent=previous.intent,
        category=current.category or previous.category,
        area=current.area or previous.area,
        preferences=current.preferences or previous.preferences,
        open_now=current.open_now or previous.open_now,
        requested_count=None,
        specific_name=None,
        requires_retrieval=previous.requires_retrieval,
        raw_query=current.raw_query,
        follow_up=True,
    )


def analyze_query(text: str, history: list[dict] | None = None) -> QueryAnalysis:
    intent, category, _, follow_up = _classify_current(text)
    if follow_up:
        current = _analysis_from_parts(
            text,
            intent=INTENT_OTHER,
            category=None,
            follow_up=True,
        )
        return _inherit(current, history)
    current = _analysis_from_parts(text, intent=intent, category=category, follow_up=False)
    return _inherit(current, history)


def _llm_enabled() -> bool:
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    return bool(key) and key != "test"


def _parse_llm_analysis(text: str, payload: dict) -> QueryAnalysis:
    intent = str(payload.get("intent") or INTENT_OTHER).strip().lower()
    if intent == "out_of_scope":
        intent = INTENT_OUT_OF_SCOPE
    if intent not in {
        INTENT_PLACE,
        INTENT_SERVICE,
        INTENT_INFO,
        INTENT_REAL_ESTATE,
        INTENT_OUT_OF_SCOPE,
        INTENT_OTHER,
    }:
        intent = INTENT_OTHER
    category = payload.get("category")
    if category in {"", "null", None}:
        category = None
    else:
        category = str(category)
    follow_up = payload.get("follow_up") is True
    area = payload.get("area")
    area = str(area) if area else _area_in(text)
    preferences = payload.get("preferences") or []
    if not isinstance(preferences, list):
        preferences = []
    requires = payload.get("requires_retrieval")
    if not isinstance(requires, bool):
        requires = intent in {INTENT_PLACE, INTENT_SERVICE}
    if intent in {INTENT_PLACE, INTENT_SERVICE}:
        requires = True
    if intent in {INTENT_INFO, INTENT_REAL_ESTATE, INTENT_OUT_OF_SCOPE}:
        requires = False
    return QueryAnalysis(
        intent=intent,
        category=category,
        area=area,
        preferences=tuple(str(item) for item in preferences),
        open_now=payload.get("open_now") is True or bool(_OPEN_NOW.search(text)),
        requires_retrieval=requires,
        raw_query=text,
        follow_up=follow_up,
    )


async def _llm_analyze(text: str, history: list[dict] | None, client) -> QueryAnalysis:
    import asyncio

    prior = []
    if history:
        prior = [
            str(message.get("content") or "")
            for message in history
            if message.get("role") == "user" and message.get("content")
        ][-4:]
    user = json.dumps(
        {"current": text, "previous_user_messages": prior},
        ensure_ascii=False,
    )
    response = await asyncio.to_thread(
        client.chat.completions.create,
        model=os.environ.get("OPENAI_MODEL") or "gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _LLM_PROMPT},
            {"role": "user", "content": user},
        ],
    )
    raw = response.choices[0].message.content or "{}"
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("intent payload is not an object")
    return _parse_llm_analysis(text, payload)


async def _embedding_classify(text: str, embedder: Embedder) -> QueryAnalysis | None:
    texts = [text, *[item[2] for item in _PROTOTYPES]]
    vectors = await embedder.embed_documents(texts)
    if len(vectors) != len(texts):
        return None
    query = vectors[0]
    best_index = 0
    best_score = -1.0
    for index, vector in enumerate(vectors[1:]):
        score = cosine_similarity(query, vector)
        if score > best_score:
            best_score = score
            best_index = index
    intent, category, _ = _PROTOTYPES[best_index]
    if intent == "follow_up":
        return _analysis_from_parts(text, intent=INTENT_OTHER, category=None, follow_up=True)
    if best_score < 0.2:
        return None
    if intent == INTENT_OUT_OF_SCOPE:
        category = None
    return _analysis_from_parts(text, intent=intent, category=category, follow_up=False)


async def resolve_analysis(
    text: str,
    history: list[dict] | None = None,
    *,
    embedder: Embedder | None = None,
    client=None,
) -> QueryAnalysis:
    if client is not None or _llm_enabled():
        try:
            if client is None:
                from bot import client as openai_client

                client = openai_client
            parsed = await _llm_analyze(text, history, client)
            return _inherit(parsed, history)
        except Exception:
            logger.warning("intent_llm_unavailable")
    if embedder is not None:
        try:
            embedded = await _embedding_classify(text, embedder)
            if embedded is not None:
                return _inherit(embedded, history)
        except Exception:
            logger.warning("intent_embedding_unavailable")
    return analyze_query(text, history)
