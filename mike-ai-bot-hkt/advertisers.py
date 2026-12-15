from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse
from uuid import UUID

_USERNAME = re.compile(r"^[A-Za-z0-9_]{5,32}$")
_TELEGRAM_HOSTS = {"t.me", "telegram.me"}


@dataclass(frozen=True)
class Advertiser:
    id: UUID
    name: str
    blurb: str | None
    sort_order: int
    logo_path: str | None = None
    is_active: bool = True
    whatsapp: str = ""
    telegram: str = ""
    site: str = ""
    phone: str = ""


def _digits(value: str) -> str:
    return "".join(char for char in value if char.isdigit())


def _dial_url(value: str, *, scheme: str) -> str | None:
    digits = _digits(value)
    if not 8 <= len(digits) <= 15:
        return None
    if scheme == "whatsapp":
        return f"https://wa.me/{digits}"
    prefix = "+" if "+" in value else ""
    return f"tel:{prefix}{digits}"


def _telegram_url(value: str) -> str | None:
    text = value.strip()
    if text.startswith("@"):
        name = text[1:]
    else:
        candidate = text if "://" in text else f"https://{text}"
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        if host not in _TELEGRAM_HOSTS:
            return None
        name = parsed.path.strip("/").split("/")[0]
    if not _USERNAME.match(name):
        return None
    return f"https://t.me/{name}"


def _site_url(value: str) -> str | None:
    parsed = urlparse(value.strip())
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return value.strip()
    return None


def contact_links(advertiser: Advertiser) -> list[dict]:
    resolved = [
        ("whatsapp", "WhatsApp", _dial_url(advertiser.whatsapp, scheme="whatsapp")),
        ("telegram", "Telegram", _telegram_url(advertiser.telegram)),
        ("site", "Сайт", _site_url(advertiser.site)),
        ("phone", "Позвонить", _dial_url(advertiser.phone, scheme="phone")),
    ]
    return [
        {"kind": kind, "label": label, "url": url}
        for kind, label, url in resolved
        if url
    ]
