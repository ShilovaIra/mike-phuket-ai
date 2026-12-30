from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Collection:
    id: UUID
    title: str
    description: str
    cover_path: str | None
    status: str
    is_featured: bool
    interests: tuple[str, ...]
    sort_order: int
    created_at: datetime
    updated_at: datetime
    place_ids: tuple[UUID, ...] = ()
