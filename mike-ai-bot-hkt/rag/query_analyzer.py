from __future__ import annotations

import re

from rag.models import (
    INTENT_INFO,
    INTENT_OTHER,
    INTENT_PLACE,
    INTENT_REAL_ESTATE,
    INTENT_SERVICE,
    QueryAnalysis,
)

_REAL_ESTATE = re.compile(
    r"аренд|сним|снять|куп(ить|лю)|вилл|квартир|недвижим|жиль[её]|bedroom|rent|villa",
    re.I,
)
_INFO = re.compile(
    r"что такое|как добраться|погод|виза|валют|курс|история|почему|what is|how to get",
    re.I,
)
_OPEN_NOW = re.compile(r"сейчас открыт|открыто сейчас|open now", re.I)
_PLACE = re.compile(
    r"ресторан|кафе|бар|пляж|поесть|поужинать|позавтракать|где поесть|"
    r"куда сходить|посовет|магазин|серф|дайвинг|снорклинг|beach|cafe|restaurant",
    re.I,
)
_SERVICE = re.compile(
    r"esim|симк|обмен|трансфер|байк|скутер|экскурс|партн|страхов",
    re.I,
)

_CATEGORIES = {
    "cafe": ("кафе", "кофейн", "cafe", "coffee"),
    "restaurant": ("ресторан", "поесть", "restaurant", "ужин", "обед"),
    "bar": ("бар", "bar", "паб"),
    "beach": ("пляж", "beach"),
    "shop": ("магазин", "shop", "серф"),
    "excursion": ("экскурс", "дайвинг", "diving", "снорк"),
    "sight": ("достопримеч", "смотр", "закат"),
    "exchange": ("обмен", "exchange"),
    "vehicle": ("байк", "скутер", "авто", "машин", "транспорт"),
}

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
    "remote_work": ("ноутбук", "поработать", "laptop", "wifi", "вайфай"),
    "laptop_friendly": ("ноутбук", "laptop"),
    "sunset": ("закат", "sunset"),
}


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def analyze_query(text: str, history: list[dict] | None = None) -> QueryAnalysis:
    parts = [text]
    if history:
        for message in history[-6:]:
            if message.get("role") == "user" and message.get("content"):
                parts.append(str(message["content"]))
    blob = " ".join(parts).lower().replace("ё", "е")
    current = text.lower().replace("ё", "е")

    intent = INTENT_OTHER
    if _REAL_ESTATE.search(current) or _REAL_ESTATE.search(blob):
        intent = INTENT_REAL_ESTATE
    elif _SERVICE.search(current):
        intent = INTENT_SERVICE
    elif _PLACE.search(current):
        intent = INTENT_PLACE
    elif _INFO.search(current):
        intent = INTENT_INFO

    category = None
    for slug, needles in _CATEGORIES.items():
        if _contains_any(current, needles) or (
            intent in {INTENT_PLACE, INTENT_SERVICE} and _contains_any(blob, needles)
        ):
            category = slug
            break

    area = None
    for label, needles in _AREAS.items():
        if _contains_any(current, needles) or _contains_any(blob, needles):
            area = label
            break

    preferences = tuple(
        name for name, needles in _PREFERENCES.items() if _contains_any(current, needles)
    )
    requires_retrieval = intent in {INTENT_PLACE, INTENT_SERVICE}
    return QueryAnalysis(
        intent=intent,
        category=category,
        area=area,
        preferences=preferences,
        open_now=bool(_OPEN_NOW.search(current)),
        requested_count=None,
        specific_name=None,
        requires_retrieval=requires_retrieval,
        raw_query=text,
    )
