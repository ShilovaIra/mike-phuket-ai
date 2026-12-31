from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import asyncpg

from db.migrate import apply_schema_pool
from knowledge_base import KnowledgeBaseEntry
from visibility import (
    VISIBLE_ADVERTISER_SQL,
    VISIBLE_PARTNER_SQL,
    VISIBLE_PLACE_SQL,
    visible_place_sql,
)
from advertisers import Advertiser
from partners import Partner, PartnerType
from editorial_collections import Collection
from place_catalog import Place, PlaceAsset, PlaceCategory

PARTNER_FOLLOW_UP_DELAY = timedelta(hours=24)
WIN_BACK_DELAY = timedelta(days=7)
PARTNER_FOLLOW_UP_COOLDOWN = timedelta(days=7)
# Bot chat and the mini app store the same Telegram user id on different channels.
TELEGRAM_CHANNELS = ("telegram", "tma")
WIN_BACK_TEXT = (
    "Привет! Как дела? Что-то давно тебя не было! Хочешь узнать что-то новенькое?😊"
)


@dataclass(frozen=True)
class ConversationContext:
    user_id: UUID
    conversation_id: UUID
    source: str
    first_source: str


@dataclass(frozen=True)
class LeadRecord:
    id: UUID
    conversation_id: UUID
    source: str
    created: bool
    webhook_enqueued: bool


@dataclass(frozen=True)
class TopicCount:
    unique_users: int
    taps: int


@dataclass(frozen=True)
class ActivityDay:
    date: str
    active_users: int


@dataclass(frozen=True)
class BotStats:
    total_users: int
    new_users_today: int
    active_today: int
    new_users_7d: int
    topics_all_time: dict[str, TopicCount]
    topics_7d: dict[str, TopicCount]
    leads_all_time: int
    leads_7d: int
    users_by_first_source: dict[str, int]
    activity: tuple[ActivityDay, ...] = ()
    deltas: dict[str, int] = field(default_factory=dict)


def _percent_change(current: int, previous: int) -> int:
    if previous <= 0:
        return 100 if current > 0 else 0
    scaled = (current - previous) * 100 / previous
    if scaled >= 0:
        return int(scaled + 0.5)
    return int(scaled - 0.5)


@dataclass(frozen=True)
class UserStats:
    total_users: int
    active_today: int
    new_users_today: int = 0
    new_users_7d: int = 0


@dataclass(frozen=True)
class AdminUser:
    id: UUID
    email: str
    password_hash: str


@dataclass(frozen=True)
class CrmUser:
    id: UUID
    email: str
    password_hash: str
    role: str


@dataclass(frozen=True)
class CrmPackage:
    id: UUID
    name: str
    regular_price: int | None


@dataclass(frozen=True)
class CrmDeal:
    id: UUID
    company_name: str
    contact_name: str
    stage: str
    owner_email: str
    payment_status: str = "unpaid"
    currency: str = "THB"
    regular_price: int | None = None
    discount: int | None = None
    final_price: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    loss_reason: str | None = None
    category: str = ""
    source: str = ""
    phone: str = ""
    email: str = ""
    site: str = ""
    description: str = ""
    instagram: str = ""
    address: str = ""
    job_title: str = ""
    language: str = ""
    advertiser_id: str | None = None
    next_contact_at: str | None = None


def _bangkok_iso(value) -> str | None:
    if value is None:
        return None
    from zoneinfo import ZoneInfo

    return value.astimezone(ZoneInfo("Asia/Bangkok")).isoformat()


def _crm_deal_from_row(row) -> CrmDeal:
    start = row["start_date"]
    end = row["end_date"]
    advertiser_id = row["advertiser_id"]
    return CrmDeal(
        id=row["id"],
        company_name=row["company_name"],
        contact_name=row["contact_name"],
        stage=row["stage"],
        owner_email=row["owner_email"],
        payment_status=row["payment_status"],
        currency=row["currency"],
        regular_price=row["regular_price"],
        discount=row["discount"],
        final_price=row["final_price"],
        start_date=None if start is None else start.isoformat(),
        end_date=None if end is None else end.isoformat(),
        loss_reason=row["loss_reason"],
        category=row["category"] or "",
        source=row["source"] or "",
        phone=row["phone"] or "",
        email=row["email"] or "",
        site=row["site"] or "",
        description=row["description"] or "",
        instagram=row["instagram"] or "",
        address=row["address"] or "",
        job_title=row["job_title"] or "",
        language=row["language"] or "",
        advertiser_id=None if advertiser_id is None else str(advertiser_id),
        next_contact_at=_bangkok_iso(row["next_contact_at"]),
    )


@dataclass(frozen=True)
class DueFollowUpJob:
    id: UUID
    kind: str
    topic: str | None
    message_text: str
    channel: str
    external_id: str
    button_url: str | None = None
    button_label: str | None = None


def _partner_type_from_row(row: asyncpg.Record) -> PartnerType:
    names = set(row.keys())
    follow = row["follow_up_text"] if "follow_up_text" in names else ""
    choice_phrase = row["choice_phrase"] if "choice_phrase" in names else ""
    return PartnerType(
        slug=row["slug"],
        is_menu_visible=row["is_menu_visible"],
        sort_order=row["sort_order"],
        button_label=row["button_label"],
        topic_label=row["topic_label"],
        intro=row["intro"],
        fallback=row["fallback"],
        caption_emoji=row["caption_emoji"],
        caption_cta=row["caption_cta"],
        button_template=row["button_template"],
        follow_up_text=follow or "",
        choice_phrase=choice_phrase or "",
        id=row["id"] if "id" in names else None,
    )


def _knowledge_base_entry(row: asyncpg.Record) -> KnowledgeBaseEntry:
    return KnowledgeBaseEntry(
        id=row["id"],
        name=row["name"],
        partner_id=row["partner_id"],
        place_id=row["place_id"],
        referral_url=row["referral_url"] or "",
        maps_url=row["maps_url"] or "",
        blurb=row["blurb"] or "",
        kind=row["kind"] or "",
        is_visible=row["is_visible"],
        advertiser_id=row["advertiser_id"],
        whatsapp=row["whatsapp"] or "",
        telegram=row["telegram"] or "",
        site=row["site"] or "",
        phone=row["phone"] or "",
    )


_KNOWLEDGE_BASE_ROWS = f"""
SELECT knowledge_base.id,
       knowledge_base.partner_id,
       knowledge_base.place_id,
       knowledge_base.advertiser_id,
       COALESCE(place.name, partner.name, advertiser.name) AS name,
       COALESCE(place_partner.referral_url, partner.referral_url, '') AS referral_url,
       place.maps_url,
       COALESCE(place.blurb, partner.blurb, advertiser.blurb) AS blurb,
       COALESCE(
           category.label,
           partner_type.topic_label,
           CASE WHEN advertiser.id IS NOT NULL THEN 'Рекламодатель' ELSE '' END
       ) AS kind,
       CASE
           WHEN place.id IS NOT NULL THEN
               {visible_place_sql(partner="place_owner_partner", advertiser="place_owner_advertiser")}
           WHEN partner.id IS NOT NULL THEN {VISIBLE_PARTNER_SQL}
           WHEN advertiser.id IS NOT NULL THEN {VISIBLE_ADVERTISER_SQL}
           ELSE false
       END AS is_visible,
       COALESCE(advertiser.whatsapp, '') AS whatsapp,
       COALESCE(advertiser.telegram, '') AS telegram,
       COALESCE(advertiser.site, '') AS site,
       COALESCE(advertiser.phone, '') AS phone
FROM knowledge_base
LEFT JOIN partners AS partner ON partner.id = knowledge_base.partner_id
LEFT JOIN partner_types AS partner_type ON partner_type.id = partner.partner_type_id
LEFT JOIN places AS place ON place.id = knowledge_base.place_id
LEFT JOIN place_categories AS category ON category.id = place.category_id
LEFT JOIN partners AS place_partner
    ON place_partner.id = place.partner_id
   AND place_partner.is_active
LEFT JOIN partners AS place_owner_partner
    ON place_owner_partner.id = place.partner_id
LEFT JOIN advertisers AS place_owner_advertiser
    ON place_owner_advertiser.id = place.advertiser_id
LEFT JOIN advertisers AS advertiser ON advertiser.id = knowledge_base.advertiser_id
"""


def _advertiser_from_row(row: asyncpg.Record) -> Advertiser:
    return Advertiser(
        id=row["id"],
        name=row["name"],
        blurb=row["blurb"],
        sort_order=row["sort_order"],
        logo_path=row["logo_path"],
        is_active=row["is_active"],
        whatsapp=row["whatsapp"] or "",
        telegram=row["telegram"] or "",
        site=row["site"] or "",
        phone=row["phone"] or "",
    )


_ADVERTISER_COLUMNS = """
    id, name, blurb, logo_path, is_active, sort_order, whatsapp, telegram, site, phone
"""


def _partner_from_row(row: asyncpg.Record, *, is_active: bool | None = None) -> Partner:
    return Partner(
        id=row["id"],
        name=row["name"],
        type=row["type"],
        referral_url=row["referral_url"],
        blurb=row["blurb"],
        sort_order=row["sort_order"],
        logo_path=row["logo_path"],
        is_active=row["is_active"] if is_active is None else is_active,
    )


def _place_from_row(row: asyncpg.Record) -> Place:
    return Place(
        id=row["id"],
        name=row["name"],
        category_id=row["category_id"],
        partner_id=row["partner_id"],
        google_place_id=row["google_place_id"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        blurb=row["blurb"],
        is_active=row["is_active"],
        maps_url=row["maps_url"],
        mike_recommends=row["mike_recommends"],
        advertiser_id=row["advertiser_id"],
    )


_COLLECTION_COLUMNS = """
    collection.id, collection.title, collection.description, collection.cover_path,
    collection.status, collection.is_featured, collection.interests,
    collection.sort_order, collection.created_at, collection.updated_at,
    COALESCE(
        (
            SELECT array_agg(item.place_id ORDER BY item.sort_order, item.place_id)
            FROM collection_places AS item
            WHERE item.collection_id = collection.id
        ),
        '{}'::uuid[]
    ) AS place_ids
"""


_PLACE_COLUMNS = """
    id, name, category_id, partner_id, advertiser_id, google_place_id,
    latitude, longitude, blurb, is_active, maps_url, mike_recommends
"""


def _collection_from_row(row: asyncpg.Record) -> Collection:
    interests = row["interests"] or []
    return Collection(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        cover_path=row["cover_path"],
        status=row["status"],
        is_featured=row["is_featured"],
        interests=tuple(interests),
        sort_order=row["sort_order"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        place_ids=tuple(row["place_ids"] or ()),
    )


def _place_category_from_row(row: asyncpg.Record) -> PlaceCategory:
    return PlaceCategory(
        id=row["id"],
        slug=row["slug"],
        label=row["label"],
        sort_order=row["sort_order"],
    )


def _place_asset_from_row(row: asyncpg.Record) -> PlaceAsset:
    return PlaceAsset(
        id=row["id"],
        place_id=row["place_id"],
        path=row["path"],
        sort_order=row["sort_order"],
    )


class SessionStore:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @classmethod
    async def create(cls, database_url: str, *, min_size: int = 1, max_size: int = 5) -> SessionStore:
        pool = await asyncpg.create_pool(database_url, min_size=min_size, max_size=max_size)
        await apply_schema_pool(pool)
        return cls(pool)

    async def close(self) -> None:
        await self._pool.close()

    @property
    def pool(self) -> asyncpg.Pool:
        return self._pool

    async def create_admin_user(self, *, email: str, password: str) -> AdminUser:
        from admin_api.passwords import hash_password

        password_hash = hash_password(password)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO admin_users (email, password_hash)
                VALUES ($1, $2)
                RETURNING id, email, password_hash
                """,
                email.lower().strip(),
                password_hash,
            )
        return AdminUser(id=row["id"], email=row["email"], password_hash=row["password_hash"])

    async def get_admin_by_email(self, email: str) -> AdminUser | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, password_hash
                FROM admin_users
                WHERE email = $1
                """,
                email.lower().strip(),
            )
        if row is None:
            return None
        return AdminUser(id=row["id"], email=row["email"], password_hash=row["password_hash"])

    async def create_crm_user(self, *, email: str, password: str, role: str) -> CrmUser:
        from admin_api.passwords import hash_password

        password_hash = hash_password(password)
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO crm_users (email, password_hash, role)
                VALUES ($1, $2, $3)
                RETURNING id, email, password_hash, role
                """,
                email.lower().strip(),
                password_hash,
                role,
            )
        return CrmUser(
            id=row["id"],
            email=row["email"],
            password_hash=row["password_hash"],
            role=row["role"],
        )

    async def get_crm_user_by_email(self, email: str) -> CrmUser | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, email, password_hash, role
                FROM crm_users
                WHERE email = $1
                """,
                email.lower().strip(),
            )
        if row is None:
            return None
        return CrmUser(
            id=row["id"],
            email=row["email"],
            password_hash=row["password_hash"],
            role=row["role"],
        )

    async def create_crm_deal(
        self,
        *,
        owner_id: UUID,
        company_name: str,
        contact_name: str,
        blurb: str = "",
        site: str = "",
        phone: str = "",
        whatsapp: str = "",
        telegram: str = "",
        category: str = "",
        source: str = "",
        email: str = "",
        instagram: str = "",
        address: str = "",
        job_title: str = "",
        language: str = "",
        potential_amount: int | None = None,
    ) -> CrmDeal:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                company_id = await conn.fetchval(
                    """
                    INSERT INTO crm_companies (name, blurb, site, category, instagram, address)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    RETURNING id
                    """,
                    company_name,
                    blurb,
                    site,
                    category,
                    instagram,
                    address,
                )
                await conn.execute(
                    """
                    INSERT INTO crm_contacts (
                        company_id, name, phone, whatsapp, telegram, email, job_title, language
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                    """,
                    company_id,
                    contact_name,
                    phone,
                    whatsapp,
                    telegram,
                    email,
                    job_title,
                    language,
                )
                deal_id = await conn.fetchval(
                    """
                    INSERT INTO crm_deals (company_id, owner_id, source, potential_amount)
                    VALUES ($1, $2, $3, $4)
                    RETURNING id
                    """,
                    company_id,
                    owner_id,
                    source,
                    potential_amount,
                )
        deals = await self.list_crm_deals(owner_id=owner_id)
        return next(deal for deal in deals if deal.id == deal_id)

    async def list_crm_deals(
        self,
        *,
        owner_id: UUID | None,
        q: str | None = None,
        stage: str | None = None,
        category: str | None = None,
        source: str | None = None,
        package_id: UUID | None = None,
        owner_email: str | None = None,
        relation: str = "all",
        next_on=None,
    ) -> list[CrmDeal]:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT deal.id, company.name AS company_name, contact.name AS contact_name,
                    deal.stage, owner.email AS owner_email, deal.payment_status, deal.currency,
                    deal.regular_price, deal.discount, deal.final_price,
                    deal.start_date, deal.end_date, deal.loss_reason,
                    company.category, deal.source, contact.phone, contact.email,
                    company.site, company.blurb AS description, company.instagram, company.address,
                    contact.job_title, contact.language, company.advertiser_id,
                    (
                        SELECT MIN(task.due_at) FROM crm_tasks AS task
                        WHERE task.deal_id = deal.id AND task.done_at IS NULL
                    ) AS next_contact_at
                FROM crm_deals AS deal
                JOIN crm_companies AS company ON company.id = deal.company_id
                JOIN crm_contacts AS contact ON contact.company_id = company.id
                JOIN crm_users AS owner ON owner.id = deal.owner_id
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND ($2::text IS NULL OR company.name ILIKE '%' || $2 || '%'
                       OR contact.name ILIKE '%' || $2 || '%'
                       OR contact.phone ILIKE '%' || $2 || '%'
                       OR contact.email ILIKE '%' || $2 || '%')
                  AND ($3::text IS NULL OR deal.stage = $3)
                  AND ($4::text IS NULL OR company.category ILIKE $4)
                  AND ($5::text IS NULL OR deal.source ILIKE $5)
                  AND ($6::uuid IS NULL OR deal.package_id = $6)
                  AND ($7::text IS NULL OR owner.email = lower($7))
                  AND ($8::date IS NULL OR (
                        SELECT ((MIN(task.due_at) AT TIME ZONE 'Asia/Bangkok')::date)
                        FROM crm_tasks AS task
                        WHERE task.deal_id = deal.id AND task.done_at IS NULL
                      ) = $8)
                  AND (
                    $9 = 'all'
                    OR ($9 = 'active' AND deal.stage <> 'Отказ / Неактуально'
                        AND (deal.end_date IS NULL OR deal.end_date >= $10))
                    OR ($9 = 'finished' AND (
                        deal.stage = 'Отказ / Неактуально'
                        OR (deal.end_date IS NOT NULL AND deal.end_date < $10)
                    ))
                  )
                ORDER BY deal.created_at, deal.id
                """,
                owner_id,
                q,
                stage,
                category,
                source,
                package_id,
                owner_email,
                next_on,
                relation,
                today,
            )
        return [_crm_deal_from_row(row) for row in rows]

    async def reassign_crm_deal(self, deal_id: UUID, *, owner_id: UUID) -> CrmDeal | None:
        async with self._pool.acquire() as conn:
            updated = await conn.fetchval(
                "UPDATE crm_deals SET owner_id = $2 WHERE id = $1 RETURNING id",
                deal_id,
                owner_id,
            )
        if updated is None:
            return None
        deals = await self.list_crm_deals(owner_id=None)
        return next(deal for deal in deals if deal.id == deal_id)

    async def list_crm_packages(self) -> list[CrmPackage]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, name, regular_price
                FROM crm_packages
                ORDER BY sort_order, name
                """
            )
        return [
            CrmPackage(id=row["id"], name=row["name"], regular_price=row["regular_price"])
            for row in rows
        ]

    async def create_crm_package(self, *, name: str, regular_price: int | None) -> CrmPackage:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO crm_packages (name, regular_price, sort_order)
                VALUES (
                    $1,
                    $2,
                    COALESCE((SELECT MAX(sort_order) FROM crm_packages), 0) + 10
                )
                RETURNING id, name, regular_price
                """,
                name,
                regular_price,
            )
        return CrmPackage(id=row["id"], name=row["name"], regular_price=row["regular_price"])

    async def set_crm_package_price(self, package_id: UUID, *, regular_price: int) -> CrmPackage | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE crm_packages
                SET regular_price = $2
                WHERE id = $1
                RETURNING id, name, regular_price
                """,
                package_id,
                regular_price,
            )
        if row is None:
            return None
        return CrmPackage(id=row["id"], name=row["name"], regular_price=row["regular_price"])

    async def get_crm_package(self, package_id: UUID) -> CrmPackage | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, name, regular_price FROM crm_packages WHERE id = $1",
                package_id,
            )
        if row is None:
            return None
        return CrmPackage(id=row["id"], name=row["name"], regular_price=row["regular_price"])

    async def mark_crm_deal_paid(
        self,
        deal_id: UUID,
        *,
        package_id: UUID,
        regular_price: int | None,
        discount: int,
        final_price: int,
        start_date,
        end_date,
    ) -> CrmDeal | None:
        async with self._pool.acquire() as conn:
            updated = await conn.fetchval(
                """
                UPDATE crm_deals
                SET stage = 'Оплачено',
                    payment_status = 'paid',
                    currency = 'THB',
                    package_id = $2,
                    regular_price = $3,
                    discount = $4,
                    final_price = $5,
                    start_date = $6,
                    end_date = $7
                WHERE id = $1
                RETURNING id
                """,
                deal_id,
                package_id,
                regular_price,
                discount,
                final_price,
                start_date,
                end_date,
            )
            if updated is not None:
                await conn.execute(
                    "INSERT INTO crm_stage_events (deal_id, stage) VALUES ($1, 'Оплачено')",
                    deal_id,
                )
                await conn.execute(
                    "INSERT INTO crm_activities (deal_id, kind, body) VALUES ($1, 'status', 'Оплачено')",
                    deal_id,
                )
        if updated is None:
            return None
        await self.sync_crm_renewal_task(deal_id, end_date)
        deals = await self.list_crm_deals(owner_id=None)
        return next(deal for deal in deals if deal.id == deal_id)

    async def sync_crm_renewal_task(self, deal_id: UUID, end_date) -> None:
        from datetime import datetime, time, timedelta
        from zoneinfo import ZoneInfo

        due_at = datetime.combine(
            end_date - timedelta(days=30),
            time.min,
            tzinfo=ZoneInfo("Asia/Bangkok"),
        )
        async with self._pool.acquire() as conn:
            existing = await conn.fetchrow(
                """
                SELECT id, done_at
                FROM crm_tasks
                WHERE deal_id = $1 AND kind = 'renewal'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                deal_id,
            )
            if existing is None:
                await conn.execute(
                    """
                    INSERT INTO crm_tasks (deal_id, title, due_at, kind)
                    VALUES ($1, $2, $3, 'renewal')
                    """,
                    deal_id,
                    "Связаться по поводу продления рекламы",
                    due_at,
                )
            elif existing["done_at"] is None:
                await conn.execute(
                    "UPDATE crm_tasks SET due_at = $2 WHERE id = $1",
                    existing["id"],
                    due_at,
                )

    async def cancel_crm_renewal_task(self, deal_id: UUID) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE crm_tasks
                SET done_at = now()
                WHERE deal_id = $1 AND kind = 'renewal' AND done_at IS NULL
                """,
                deal_id,
            )

    async def list_open_crm_tasks(self, deal_id: UUID) -> list[dict]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, title, due_at, kind
                FROM crm_tasks
                WHERE deal_id = $1 AND done_at IS NULL
                ORDER BY due_at, id
                """,
                deal_id,
            )
        from zoneinfo import ZoneInfo

        bangkok = ZoneInfo("Asia/Bangkok")
        return [
            {
                "id": str(row["id"]),
                "title": row["title"],
                "due_at": row["due_at"].astimezone(bangkok).isoformat(),
                "kind": row["kind"],
            }
            for row in rows
        ]

    async def add_crm_task(self, deal_id: UUID, *, title: str, due_at) -> UUID:
        async with self._pool.acquire() as conn:
            task_id = await conn.fetchval(
                """
                INSERT INTO crm_tasks (deal_id, title, due_at)
                VALUES ($1, $2, $3)
                RETURNING id
                """,
                deal_id,
                title,
                due_at,
            )
            await conn.execute(
                "INSERT INTO crm_activities (deal_id, kind, body) VALUES ($1, 'task', $2)",
                deal_id,
                title,
            )
        return task_id

    async def list_visible_crm_tasks(self, *, owner_id: UUID | None) -> list[dict]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT task.id, task.deal_id, company.name AS company_name,
                    task.title, task.due_at, task.kind
                FROM crm_tasks AS task
                JOIN crm_deals AS deal ON deal.id = task.deal_id
                JOIN crm_companies AS company ON company.id = deal.company_id
                WHERE task.done_at IS NULL
                  AND ($1::uuid IS NULL OR deal.owner_id = $1)
                ORDER BY task.due_at, task.id
                """,
                owner_id,
            )
        return [
            {
                "id": str(row["id"]),
                "deal_id": str(row["deal_id"]),
                "company_name": row["company_name"],
                "title": row["title"],
                "due_at": _bangkok_iso(row["due_at"]),
                "kind": row["kind"],
            }
            for row in rows
        ]

    async def complete_crm_task(self, task_id: UUID, *, owner_id: UUID | None) -> bool:
        async with self._pool.acquire() as conn:
            updated = await conn.fetchval(
                """
                UPDATE crm_tasks AS task
                SET done_at = now()
                WHERE task.id = $1 AND task.done_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM crm_deals AS deal
                    WHERE deal.id = task.deal_id
                      AND ($2::uuid IS NULL OR deal.owner_id = $2)
                  )
                RETURNING task.id
                """,
                task_id,
                owner_id,
            )
        return updated is not None

    async def add_crm_activity(self, deal_id: UUID, *, kind: str, body: str) -> UUID:
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                """
                INSERT INTO crm_activities (deal_id, kind, body)
                VALUES ($1, $2, $3)
                RETURNING id
                """,
                deal_id,
                kind,
                body,
            )

    async def list_crm_activities(self, deal_id: UUID) -> list[dict]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, kind, body, created_at
                FROM crm_activities
                WHERE deal_id = $1
                ORDER BY created_at, id
                """,
                deal_id,
            )
        return [
            {
                "id": str(row["id"]),
                "kind": row["kind"],
                "body": row["body"],
                "created_at": _bangkok_iso(row["created_at"]),
            }
            for row in rows
        ]

    async def list_crm_user_rows(self) -> list[dict]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, email, role FROM crm_users ORDER BY email"
            )
        return [{"id": str(row["id"]), "email": row["email"], "role": row["role"]} for row in rows]

    async def crm_deal_has_open_task(self, deal_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            found = await conn.fetchval(
                """
                SELECT 1 FROM crm_tasks
                WHERE deal_id = $1 AND done_at IS NULL
                LIMIT 1
                """,
                deal_id,
            )
        return found is not None

    async def set_crm_deal_potential(self, deal_id: UUID, amount: int) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE crm_deals SET potential_amount = $2 WHERE id = $1",
                deal_id,
                amount,
            )

    async def crm_dashboard(self, *, owner_id: UUID | None) -> dict:
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo("Asia/Bangkok"))
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year + 1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month + 1)
        today = now.date()
        horizon = today + timedelta(days=30)
        closed = ("Отказ / Неактуально", "Оплачено", "Активный рекламодатель")
        async with self._pool.acquire() as conn:
            new_leads = await conn.fetchval(
                """
                SELECT COUNT(*) FROM crm_deals AS deal
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND deal.created_at >= $2 AND deal.created_at < $3
                """,
                owner_id,
                month_start,
                month_end,
            )
            in_progress = await conn.fetchval(
                """
                SELECT COUNT(*) FROM crm_deals AS deal
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND deal.stage <> ALL($2::text[])
                """,
                owner_id,
                list(closed),
            )
            proposals = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT event.deal_id)
                FROM crm_stage_events AS event
                JOIN crm_deals AS deal ON deal.id = event.deal_id
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND event.stage = 'Отправлено предложение'
                  AND event.created_at >= $2 AND event.created_at < $3
                """,
                owner_id,
                month_start,
                month_end,
            )
            sales = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT event.deal_id)
                FROM crm_stage_events AS event
                JOIN crm_deals AS deal ON deal.id = event.deal_id
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND event.stage = 'Оплачено'
                  AND event.created_at >= $2 AND event.created_at < $3
                """,
                owner_id,
                month_start,
                month_end,
            )
            revenue = await conn.fetchval(
                """
                SELECT COALESCE(SUM(deal.final_price), 0)
                FROM crm_deals AS deal
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND deal.id IN (
                    SELECT event.deal_id FROM crm_stage_events AS event
                    WHERE event.stage = 'Оплачено'
                      AND event.created_at >= $2 AND event.created_at < $3
                  )
                """,
                owner_id,
                month_start,
                month_end,
            )
            active = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT company.advertiser_id)
                FROM crm_deals AS deal
                JOIN crm_companies AS company ON company.id = deal.company_id
                JOIN advertisers AS advertiser ON advertiser.id = company.advertiser_id
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND advertiser.is_active
                """,
                owner_id,
            )
            potential = await conn.fetchval(
                """
                SELECT COALESCE(SUM(deal.potential_amount), 0)
                FROM crm_deals AS deal
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND deal.stage <> ALL($2::text[])
                """,
                owner_id,
                list(closed),
            )
            renewals = await conn.fetchval(
                """
                SELECT COUNT(*) FROM crm_deals AS deal
                WHERE ($1::uuid IS NULL OR deal.owner_id = $1)
                  AND (deal.payment_status = 'paid' OR deal.stage = 'Активный рекламодатель')
                  AND deal.end_date >= $2 AND deal.end_date <= $3
                """,
                owner_id,
                today,
                horizon,
            )
        sales_n = int(sales or 0)
        leads_n = int(new_leads or 0)
        revenue_n = int(revenue or 0)
        return {
            "new_leads": leads_n,
            "in_progress": int(in_progress or 0),
            "proposals": int(proposals or 0),
            "sales": sales_n,
            "revenue": revenue_n,
            "average_check": None if sales_n == 0 else revenue_n // sales_n,
            "conversion": None if leads_n == 0 else sales_n / leads_n,
            "active_advertisers": int(active or 0),
            "potential": int(potential or 0),
            "expected_renewals": int(renewals or 0),
        }

    async def get_crm_deal_source(self, deal_id: UUID):
        async with self._pool.acquire() as conn:
            return await conn.fetchrow(
                """
                SELECT deal.id, deal.stage, owner.email AS owner_email,
                    company.id AS company_id, company.name AS company_name,
                    company.blurb, company.site, company.advertiser_id,
                    contact.phone, contact.whatsapp, contact.telegram
                FROM crm_deals AS deal
                JOIN crm_companies AS company ON company.id = deal.company_id
                JOIN crm_contacts AS contact ON contact.company_id = company.id
                JOIN crm_users AS owner ON owner.id = deal.owner_id
                WHERE deal.id = $1
                """,
                deal_id,
            )

    async def link_crm_company_advertiser(self, company_id: UUID, advertiser_id: UUID) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE crm_companies SET advertiser_id = $2 WHERE id = $1",
                company_id,
                advertiser_id,
            )

    async def set_crm_deal_stage(
        self, deal_id: UUID, stage: str, *, loss_reason: str | None = None
    ) -> CrmDeal | None:
        async with self._pool.acquire() as conn:
            updated = await conn.fetchval(
                """
                UPDATE crm_deals
                SET stage = $2, loss_reason = $3
                WHERE id = $1
                RETURNING id
                """,
                deal_id,
                stage,
                loss_reason,
            )
            if updated is not None:
                await conn.execute(
                    "INSERT INTO crm_stage_events (deal_id, stage) VALUES ($1, $2)",
                    deal_id,
                    stage,
                )
                await conn.execute(
                    "INSERT INTO crm_activities (deal_id, kind, body) VALUES ($1, 'status', $2)",
                    deal_id,
                    stage,
                )
        if updated is None:
            return None
        deals = await self.list_crm_deals(owner_id=None)
        return next(deal for deal in deals if deal.id == deal_id)

    async def set_advertiser_active(self, advertiser_id: UUID, *, is_active: bool) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE advertisers SET is_active = $2 WHERE id = $1",
                advertiser_id,
                is_active,
            )

    async def start_conversation(
        self,
        channel: str,
        external_id: str,
        *,
        source: str = "unknown",
    ) -> ConversationContext:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, first_source = await self._ensure_user(conn, channel, external_id, source)
                await self._close_active_conversation(conn, user_id)
                conversation_id = await self._open_conversation(conn, user_id, source)
                return ConversationContext(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    source=source,
                    first_source=first_source,
                )

    async def reset_conversation(self, channel: str, external_id: str) -> ConversationContext:
        return await self.start_conversation(channel, external_id, source="unknown")

    async def get_active_conversation(self, channel: str, external_id: str) -> ConversationContext | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT u.id AS user_id,
                       c.id AS conversation_id,
                       c.source,
                       u.first_source
                FROM identities i
                JOIN users u ON u.id = i.user_id
                JOIN conversations c ON c.user_id = u.id AND c.status = 'active'
                WHERE i.channel = $1 AND i.external_id = $2
                """,
                channel,
                external_id,
            )
            if row is None:
                return None
            return ConversationContext(
                user_id=row["user_id"],
                conversation_id=row["conversation_id"],
                source=row["source"],
                first_source=row["first_source"],
            )

    async def append_message(
        self,
        channel: str,
        external_id: str,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationContext:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ctx = await self._get_or_create_active(conn, channel, external_id)
                await conn.execute(
                    """
                    INSERT INTO messages (conversation_id, role, content, metadata)
                    VALUES ($1, $2, $3, $4::jsonb)
                    """,
                    ctx.conversation_id,
                    role,
                    content,
                    json.dumps(metadata or {}),
                )
                return ctx

    async def get_ai_context(
        self,
        channel: str,
        external_id: str,
        *,
        limit: int = 20,
    ) -> list[dict[str, str]]:
        async with self._pool.acquire() as conn:
            ctx = await self._fetch_active(conn, channel, external_id)
            if ctx is None:
                return []

            rows = await conn.fetch(
                """
                SELECT role, content
                FROM messages
                WHERE conversation_id = $1
                ORDER BY created_at DESC, id DESC
                LIMIT $2
                """,
                ctx.conversation_id,
                limit,
            )
            return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]

    async def create_lead(
        self,
        channel: str,
        external_id: str,
        *,
        snapshot: dict[str, Any],
    ) -> LeadRecord | None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                ctx = await self._fetch_active(conn, channel, external_id)
                if ctx is None:
                    return None

                lead_source = ctx.source if ctx.source != "unknown" else ctx.first_source
                existing = await conn.fetchrow(
                    "SELECT id, conversation_id, source FROM leads WHERE conversation_id = $1",
                    ctx.conversation_id,
                )
                if existing:
                    return LeadRecord(
                        id=existing["id"],
                        conversation_id=existing["conversation_id"],
                        source=existing["source"],
                        created=False,
                        webhook_enqueued=False,
                    )

                lead_id = await conn.fetchval(
                    """
                    INSERT INTO leads (conversation_id, source, snapshot)
                    VALUES ($1, $2, $3::jsonb)
                    RETURNING id
                    """,
                    ctx.conversation_id,
                    lead_source,
                    json.dumps(snapshot),
                )
                await conn.execute(
                    """
                    INSERT INTO webhook_events (event_type, payload_ref, payload)
                    VALUES ('lead.created', $1, $2::jsonb)
                    """,
                    str(lead_id),
                    json.dumps(
                        {"lead_id": str(lead_id), "source": lead_source, "snapshot": snapshot}
                    ),
                )
                return LeadRecord(
                    id=lead_id,
                    conversation_id=ctx.conversation_id,
                    source=lead_source,
                    created=True,
                    webhook_enqueued=True,
                )

    async def has_lead(self, channel: str, external_id: str) -> bool:
        async with self._pool.acquire() as conn:
            ctx = await self._fetch_active(conn, channel, external_id)
            if ctx is None:
                return False
            exists = await conn.fetchval(
                "SELECT 1 FROM leads WHERE conversation_id = $1",
                ctx.conversation_id,
            )
            return exists is not None

    async def record_topic_event(
        self,
        channel: str,
        external_id: str,
        *,
        topic: str,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, "unknown")
                await conn.execute(
                    """
                    INSERT INTO topic_events (user_id, topic)
                    VALUES ($1, $2)
                    """,
                    user_id,
                    topic,
                )

    async def schedule_partner_follow_up(
        self,
        channel: str,
        external_id: str,
        topic: str,
        *,
        at: datetime | None = None,
    ) -> None:
        tapped_at = at or datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                follow_up_text = await conn.fetchval(
                    "SELECT follow_up_text FROM partner_types WHERE slug = $1",
                    topic,
                )
                if not follow_up_text:
                    return

                user_id, _ = await self._ensure_user(conn, channel, external_id, "unknown")
                blocked = await conn.fetchval(
                    "SELECT follow_up_blocked_at FROM users WHERE id = $1",
                    user_id,
                )
                if blocked is not None:
                    return

                await conn.execute(
                    """
                    UPDATE users
                    SET last_inbound_at = $2
                    WHERE id = $1
                    """,
                    user_id,
                    tapped_at,
                )

                recent_sent = await conn.fetchval(
                    """
                    SELECT 1
                    FROM follow_up_jobs
                    WHERE user_id = $1
                      AND kind = 'partner_topic'
                      AND status = 'sent'
                      AND sent_at > $2
                    LIMIT 1
                    """,
                    user_id,
                    tapped_at - PARTNER_FOLLOW_UP_COOLDOWN,
                )
                if recent_sent is not None:
                    await self._reschedule_win_back(conn, user_id, tapped_at)
                    return

                await conn.execute(
                    """
                    UPDATE follow_up_jobs
                    SET status = 'cancelled'
                    WHERE user_id = $1
                      AND kind = 'partner_topic'
                      AND status = 'pending'
                    """,
                    user_id,
                )
                await conn.execute(
                    """
                    INSERT INTO follow_up_jobs (user_id, kind, topic, scheduled_at)
                    VALUES ($1, 'partner_topic', $2, $3)
                    """,
                    user_id,
                    topic,
                    tapped_at + PARTNER_FOLLOW_UP_DELAY,
                )
                await self._reschedule_win_back(conn, user_id, tapped_at)

    async def record_inbound(
        self,
        channel: str,
        external_id: str,
        *,
        at: datetime | None = None,
    ) -> None:
        inbound_at = at or datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, "unknown")
                await conn.execute(
                    """
                    UPDATE users
                    SET last_inbound_at = $2
                    WHERE id = $1
                    """,
                    user_id,
                    inbound_at,
                )
                await conn.execute(
                    """
                    UPDATE follow_up_jobs
                    SET status = 'cancelled'
                    WHERE user_id = $1
                      AND kind = 'partner_topic'
                      AND status = 'pending'
                    """,
                    user_id,
                )
                await self._reschedule_win_back(conn, user_id, inbound_at)

    async def _reschedule_win_back(
        self,
        conn: asyncpg.Connection,
        user_id: UUID,
        inbound_at: datetime,
    ) -> None:
        blocked = await conn.fetchval(
            "SELECT follow_up_blocked_at FROM users WHERE id = $1",
            user_id,
        )
        if blocked is not None:
            return
        already_sent = await conn.fetchval(
            """
            SELECT 1
            FROM follow_up_jobs
            WHERE user_id = $1
              AND kind = 'win_back'
              AND status = 'sent'
            LIMIT 1
            """,
            user_id,
        )
        if already_sent is not None:
            return
        await conn.execute(
            """
            UPDATE follow_up_jobs
            SET status = 'cancelled'
            WHERE user_id = $1
              AND kind = 'win_back'
              AND status = 'pending'
            """,
            user_id,
        )
        await conn.execute(
            """
            INSERT INTO follow_up_jobs (user_id, kind, topic, scheduled_at)
            VALUES ($1, 'win_back', NULL, $2)
            """,
            user_id,
            inbound_at + WIN_BACK_DELAY,
        )

    async def claim_due_jobs(
        self,
        *,
        now: datetime | None = None,
        limit: int = 50,
    ) -> list[DueFollowUpJob]:
        claim_at = now or datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                from broadcasts import claim_due_broadcasts, claim_due_interval_broadcasts

                rows = await conn.fetch(
                    """
                    WITH due AS (
                        SELECT j.id
                        FROM follow_up_jobs j
                        WHERE j.status = 'pending'
                          AND j.scheduled_at <= $1
                        ORDER BY
                            CASE j.kind WHEN 'partner_topic' THEN 0 ELSE 1 END,
                            j.scheduled_at ASC
                        LIMIT $2
                        FOR UPDATE OF j SKIP LOCKED
                    )
                    UPDATE follow_up_jobs AS j
                    SET status = 'claimed'
                    FROM due
                    WHERE j.id = due.id
                    RETURNING j.id, j.kind, j.topic, j.user_id
                    """,
                    claim_at,
                    limit,
                )
                jobs: list[DueFollowUpJob] = []
                for row in rows:
                    identity = await conn.fetchrow(
                        """
                        SELECT channel, external_id
                        FROM identities
                        WHERE user_id = $1
                        ORDER BY created_at ASC
                        LIMIT 1
                        """,
                        row["user_id"],
                    )
                    if identity is None:
                        continue
                    if row["kind"] == "partner_topic":
                        message_text = await conn.fetchval(
                            "SELECT follow_up_text FROM partner_types WHERE slug = $1",
                            row["topic"],
                        )
                        message_text = message_text or ""
                    else:
                        message_text = WIN_BACK_TEXT
                    if not message_text:
                        await conn.execute(
                            """
                            UPDATE follow_up_jobs
                            SET status = 'cancelled'
                            WHERE id = $1
                            """,
                            row["id"],
                        )
                        continue
                    jobs.append(
                        DueFollowUpJob(
                            id=row["id"],
                            kind=row["kind"],
                            topic=row["topic"],
                            message_text=message_text,
                            channel=identity["channel"],
                            external_id=identity["external_id"],
                        )
                    )
                jobs.extend(await claim_due_broadcasts(conn, claim_at))
                jobs.extend(await claim_due_interval_broadcasts(conn, claim_at))
                return jobs

    async def mark_job_sent(
        self,
        job_id: UUID,
        *,
        message_text: str,
        at: datetime | None = None,
    ) -> None:
        sent_at = at or datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT j.user_id, i.channel, i.external_id
                    FROM follow_up_jobs j
                    JOIN identities i ON i.user_id = j.user_id
                    WHERE j.id = $1
                    ORDER BY i.created_at ASC
                    LIMIT 1
                    """,
                    job_id,
                )
                if row is None:
                    raise KeyError(job_id)
                await conn.execute(
                    """
                    UPDATE follow_up_jobs
                    SET status = 'sent', sent_at = $2, last_error = NULL
                    WHERE id = $1
                    """,
                    job_id,
                    sent_at,
                )
                ctx = await self._get_or_create_active(
                    conn, row["channel"], row["external_id"]
                )
                await conn.execute(
                    """
                    INSERT INTO messages (conversation_id, role, content, metadata)
                    VALUES ($1, 'assistant', $2, '{}'::jsonb)
                    """,
                    ctx.conversation_id,
                    message_text,
                )

    async def mark_job_failed(
        self,
        job_id: UUID,
        *,
        permanent: bool = False,
        error: str | None = None,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT user_id FROM follow_up_jobs WHERE id = $1",
                    job_id,
                )
                if row is None:
                    raise KeyError(job_id)
                await conn.execute(
                    """
                    UPDATE follow_up_jobs
                    SET status = 'failed', last_error = $2
                    WHERE id = $1
                    """,
                    job_id,
                    error,
                )
                if permanent:
                    await conn.execute(
                        """
                        UPDATE users
                        SET follow_up_blocked_at = COALESCE(follow_up_blocked_at, now())
                        WHERE id = $1
                        """,
                        row["user_id"],
                    )
                    await conn.execute(
                        """
                        UPDATE follow_up_jobs
                        SET status = 'cancelled'
                        WHERE user_id = $1
                          AND status = 'pending'
                        """,
                        row["user_id"],
                    )

    async def get_user_stats(self, *, timezone: str = "Asia/Bangkok") -> UserStats:
        channels = list(TELEGRAM_CHANNELS)
        async with self._pool.acquire() as conn:
            total_users = await conn.fetchval(
                """
                SELECT count(DISTINCT external_id)
                FROM identities
                WHERE channel = ANY($1::text[])
                """,
                channels,
            )
            active_today = await conn.fetchval(
                """
                SELECT count(DISTINCT i.external_id)
                FROM identities i
                WHERE i.channel = ANY($2::text[])
                  AND i.user_id IN (
                    SELECT c.user_id
                    FROM messages m
                    JOIN conversations c ON c.id = m.conversation_id
                    WHERE m.role = 'user'
                      AND (m.created_at AT TIME ZONE $1)::date
                          = (now() AT TIME ZONE $1)::date
                    UNION
                    SELECT id
                    FROM users
                    WHERE last_inbound_at IS NOT NULL
                      AND (last_inbound_at AT TIME ZONE $1)::date
                          = (now() AT TIME ZONE $1)::date
                    UNION
                    SELECT user_id
                    FROM topic_events
                    WHERE (created_at AT TIME ZONE $1)::date
                          = (now() AT TIME ZONE $1)::date
                  )
                """,
                timezone,
                channels,
            )
            new_users_today = await conn.fetchval(
                """
                SELECT count(*)
                FROM (
                    SELECT i.external_id
                    FROM identities i
                    JOIN users u ON u.id = i.user_id
                    WHERE i.channel = ANY($2::text[])
                    GROUP BY i.external_id
                    HAVING (min(u.created_at) AT TIME ZONE $1)::date
                           = (now() AT TIME ZONE $1)::date
                ) people
                """,
                timezone,
                channels,
            )
            new_users_7d = await conn.fetchval(
                """
                SELECT count(*)
                FROM (
                    SELECT i.external_id
                    FROM identities i
                    JOIN users u ON u.id = i.user_id
                    WHERE i.channel = ANY($1::text[])
                    GROUP BY i.external_id
                    HAVING min(u.created_at) >= now() - interval '7 days'
                ) people
                """,
                channels,
            )
            return UserStats(
                total_users=int(total_users or 0),
                active_today=int(active_today or 0),
                new_users_today=int(new_users_today or 0),
                new_users_7d=int(new_users_7d or 0),
            )

    async def get_bot_stats(self, *, timezone: str = "Asia/Bangkok") -> BotStats:
        user_stats = await self.get_user_stats(timezone=timezone)
        async with self._pool.acquire() as conn:
            topics_all_time = await self._fetch_topic_counts(conn)
            topics_7d = await self._fetch_topic_counts(
                conn,
                since_interval="7 days",
            )
            leads_all_time = await conn.fetchval("SELECT count(*) FROM leads")
            leads_7d = await conn.fetchval(
                """
                SELECT count(*)
                FROM leads
                WHERE created_at >= now() - interval '7 days'
                """
            )
            source_rows = await conn.fetch(
                """
                SELECT first_source, count(*)::int AS count
                FROM (
                    SELECT DISTINCT ON (i.external_id) u.first_source
                    FROM identities i
                    JOIN users u ON u.id = i.user_id
                    WHERE i.channel = ANY($1::text[])
                    ORDER BY i.external_id, u.created_at ASC, u.id ASC
                ) people
                GROUP BY first_source
                ORDER BY count DESC, first_source ASC
                """,
                list(TELEGRAM_CHANNELS),
            )
            new_users_yesterday = await conn.fetchval(
                """
                SELECT count(*)
                FROM (
                    SELECT i.external_id
                    FROM identities i
                    JOIN users u ON u.id = i.user_id
                    WHERE i.channel = ANY($2::text[])
                    GROUP BY i.external_id
                    HAVING (min(u.created_at) AT TIME ZONE $1)::date
                           = (now() AT TIME ZONE $1)::date - 1
                ) people
                """,
                timezone,
                list(TELEGRAM_CHANNELS),
            )
            new_users_prior_7d = await conn.fetchval(
                """
                SELECT count(*)
                FROM (
                    SELECT i.external_id
                    FROM identities i
                    JOIN users u ON u.id = i.user_id
                    WHERE i.channel = ANY($1::text[])
                    GROUP BY i.external_id
                    HAVING min(u.created_at) >= now() - interval '14 days'
                       AND min(u.created_at) < now() - interval '7 days'
                ) people
                """,
                list(TELEGRAM_CHANNELS),
            )
            leads_prior_7d = await conn.fetchval(
                """
                SELECT count(*)
                FROM leads
                WHERE created_at >= now() - interval '14 days'
                  AND created_at < now() - interval '7 days'
                """
            )
            activity_rows = await conn.fetch(
                """
                WITH days AS (
                    SELECT generate_series(
                        (now() AT TIME ZONE $1)::date - 6,
                        (now() AT TIME ZONE $1)::date,
                        interval '1 day'
                    )::date AS day
                ),
                active_users AS (
                    SELECT (m.created_at AT TIME ZONE $1)::date AS day, c.user_id
                    FROM messages m
                    JOIN conversations c ON c.id = m.conversation_id
                    WHERE m.role = 'user'
                      AND (m.created_at AT TIME ZONE $1)::date
                          >= (now() AT TIME ZONE $1)::date - 6
                    UNION
                    SELECT (u.last_inbound_at AT TIME ZONE $1)::date, u.id
                    FROM users u
                    WHERE u.last_inbound_at IS NOT NULL
                      AND (u.last_inbound_at AT TIME ZONE $1)::date
                          >= (now() AT TIME ZONE $1)::date - 6
                    UNION
                    SELECT (t.created_at AT TIME ZONE $1)::date, t.user_id
                    FROM topic_events t
                    WHERE (t.created_at AT TIME ZONE $1)::date
                          >= (now() AT TIME ZONE $1)::date - 6
                )
                SELECT d.day, count(DISTINCT i.external_id)::int AS active_users
                FROM days d
                LEFT JOIN active_users a ON a.day = d.day
                LEFT JOIN identities i
                  ON i.user_id = a.user_id
                 AND i.channel = ANY($2::text[])
                GROUP BY d.day
                ORDER BY d.day
                """,
                timezone,
                list(TELEGRAM_CHANNELS),
            )
        activity = tuple(
            ActivityDay(date=row["day"].isoformat(), active_users=int(row["active_users"]))
            for row in activity_rows
        )
        return BotStats(
            total_users=user_stats.total_users,
            new_users_today=user_stats.new_users_today,
            active_today=user_stats.active_today,
            new_users_7d=user_stats.new_users_7d,
            topics_all_time=topics_all_time,
            topics_7d=topics_7d,
            leads_all_time=int(leads_all_time or 0),
            leads_7d=int(leads_7d or 0),
            users_by_first_source={row["first_source"]: int(row["count"]) for row in source_rows},
            activity=activity,
            deltas={
                "total_users": _percent_change(
                    user_stats.total_users,
                    user_stats.total_users - user_stats.new_users_7d,
                ),
                "new_users_today": _percent_change(
                    user_stats.new_users_today,
                    int(new_users_yesterday or 0),
                ),
                "active_today": _percent_change(
                    user_stats.active_today,
                    activity[-2].active_users if len(activity) >= 2 else 0,
                ),
                "leads_all_time": _percent_change(
                    int(leads_all_time or 0),
                    int(leads_all_time or 0) - int(leads_7d or 0),
                ),
                "new_users_7d": _percent_change(
                    user_stats.new_users_7d,
                    int(new_users_prior_7d or 0),
                ),
                "leads_7d": _percent_change(
                    int(leads_7d or 0),
                    int(leads_prior_7d or 0),
                ),
            },
        )

    async def list_place_categories(self) -> list[PlaceCategory]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, slug, label, sort_order
                FROM place_categories
                ORDER BY sort_order ASC, slug ASC
                """
            )
            return [_place_category_from_row(row) for row in rows]

    async def create_place_category(
        self, *, slug: str, label: str, sort_order: int
    ) -> PlaceCategory:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO place_categories (slug, label, sort_order)
                VALUES ($1, $2, $3)
                RETURNING id, slug, label, sort_order
                """,
                slug,
                label,
                sort_order,
            )
        return _place_category_from_row(row)

    async def update_place_category(
        self, slug: str, *, label: str, sort_order: int
    ) -> PlaceCategory:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE place_categories
                SET label = $2, sort_order = $3
                WHERE slug = $1
                RETURNING id, slug, label, sort_order
                """,
                slug,
                label,
                sort_order,
            )
        return _place_category_from_row(row)

    async def delete_place_category(self, slug: str) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM place_categories WHERE slug = $1",
                slug,
            )

    async def create_place(
        self,
        *,
        name: str,
        category_id: UUID,
        google_place_id: str | None,
        latitude: float,
        longitude: float,
        partner_id: UUID | None = None,
        advertiser_id: UUID | None = None,
        blurb: str | None = None,
        is_active: bool = True,
        maps_url: str | None = None,
        mike_recommends: bool = False,
    ) -> Place:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO places (
                    name, category_id, partner_id, advertiser_id, google_place_id,
                    latitude, longitude, blurb, is_active, maps_url, mike_recommends
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                RETURNING {_PLACE_COLUMNS}
                """,
                name,
                category_id,
                partner_id,
                advertiser_id,
                google_place_id,
                latitude,
                longitude,
                blurb,
                is_active,
                maps_url,
                mike_recommends,
            )
        return _place_from_row(row)

    async def update_place(
        self,
        place_id: UUID,
        *,
        name: str,
        category_id: UUID,
        google_place_id: str | None,
        latitude: float,
        longitude: float,
        partner_id: UUID | None = None,
        advertiser_id: UUID | None = None,
        blurb: str | None = None,
        is_active: bool = True,
        maps_url: str | None = None,
        mike_recommends: bool = False,
    ) -> Place:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                UPDATE places SET
                    name = $2,
                    category_id = $3,
                    partner_id = $4,
                    advertiser_id = $5,
                    google_place_id = $6,
                    latitude = $7,
                    longitude = $8,
                    blurb = $9,
                    is_active = $10,
                    maps_url = $11,
                    mike_recommends = $12
                WHERE id = $1
                RETURNING {_PLACE_COLUMNS}
                """,
                place_id,
                name,
                category_id,
                partner_id,
                advertiser_id,
                google_place_id,
                latitude,
                longitude,
                blurb,
                is_active,
                maps_url,
                mike_recommends,
            )
        if row is None:
            raise KeyError(place_id)
        return _place_from_row(row)

    async def list_visible_places(self) -> list[Place]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT place.id, place.name, place.category_id, place.partner_id,
                       place.advertiser_id, place.google_place_id, place.latitude,
                       place.longitude, place.blurb, place.is_active, place.maps_url,
                       place.mike_recommends
                FROM places AS place
                LEFT JOIN partners AS partner ON partner.id = place.partner_id
                LEFT JOIN advertisers AS advertiser ON advertiser.id = place.advertiser_id
                WHERE {VISIBLE_PLACE_SQL}
                ORDER BY place.mike_recommends DESC, place.name ASC
                """
            )
        return [_place_from_row(row) for row in rows]

    async def ensure_identity(self, channel: str, external_id: str, *, source: str) -> UUID:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, source)
                return user_id

    async def set_place_favourite(
        self,
        channel: str,
        external_id: str,
        place_id: UUID,
        *,
        saved: bool,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, "tma")
                if saved:
                    await conn.execute(
                        """
                        INSERT INTO place_favourites (user_id, place_id)
                        VALUES ($1, $2)
                        ON CONFLICT (user_id, place_id) DO NOTHING
                        """,
                        user_id,
                        place_id,
                    )
                    return
                await conn.execute(
                    """
                    DELETE FROM place_favourites
                    WHERE user_id = $1 AND place_id = $2
                    """,
                    user_id,
                    place_id,
                )

    async def set_partner_favourite(
        self,
        channel: str,
        external_id: str,
        partner_id: UUID,
        *,
        saved: bool,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, "tma")
                if saved:
                    await conn.execute(
                        """
                        INSERT INTO partner_favourites (user_id, partner_id)
                        VALUES ($1, $2)
                        ON CONFLICT (user_id, partner_id) DO NOTHING
                        """,
                        user_id,
                        partner_id,
                    )
                    return
                await conn.execute(
                    """
                    DELETE FROM partner_favourites
                    WHERE user_id = $1 AND partner_id = $2
                    """,
                    user_id,
                    partner_id,
                )

    async def set_advertiser_favourite(
        self,
        channel: str,
        external_id: str,
        advertiser_id: UUID,
        *,
        saved: bool,
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                user_id, _ = await self._ensure_user(conn, channel, external_id, "tma")
                if saved:
                    await conn.execute(
                        """
                        INSERT INTO advertiser_favourites (user_id, advertiser_id)
                        VALUES ($1, $2)
                        ON CONFLICT (user_id, advertiser_id) DO NOTHING
                        """,
                        user_id,
                        advertiser_id,
                    )
                    return
                await conn.execute(
                    """
                    DELETE FROM advertiser_favourites
                    WHERE user_id = $1 AND advertiser_id = $2
                    """,
                    user_id,
                    advertiser_id,
                )

    async def list_favourite_refs(
        self, channel: str, external_id: str
    ) -> list[tuple[str, UUID]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT kind, id
                FROM (
                    SELECT 'place' AS kind, fav.place_id AS id, fav.created_at
                    FROM place_favourites AS fav
                    JOIN identities AS i ON i.user_id = fav.user_id
                    JOIN places AS place ON place.id = fav.place_id
                    LEFT JOIN partners AS partner ON partner.id = place.partner_id
                    LEFT JOIN advertisers AS advertiser ON advertiser.id = place.advertiser_id
                    WHERE i.channel = $1
                      AND i.external_id = $2
                      AND place.is_active
                      AND (place.partner_id IS NULL OR partner.is_active)
                      AND (place.advertiser_id IS NULL OR advertiser.is_active)
                    UNION ALL
                    SELECT 'partner' AS kind, fav.partner_id AS id, fav.created_at
                    FROM partner_favourites AS fav
                    JOIN identities AS i ON i.user_id = fav.user_id
                    JOIN partners AS partner ON partner.id = fav.partner_id
                    WHERE i.channel = $1
                      AND i.external_id = $2
                      AND partner.is_active
                    UNION ALL
                    SELECT 'advertiser' AS kind, fav.advertiser_id AS id, fav.created_at
                    FROM advertiser_favourites AS fav
                    JOIN identities AS i ON i.user_id = fav.user_id
                    JOIN advertisers AS advertiser ON advertiser.id = fav.advertiser_id
                    WHERE i.channel = $1
                      AND i.external_id = $2
                      AND advertiser.is_active
                ) AS saved
                ORDER BY created_at DESC, id
                """,
                channel,
                external_id,
            )
        return [(row["kind"], row["id"]) for row in rows]

    async def list_favourite_places(self, channel: str, external_id: str) -> list[Place]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT place.id, place.name, place.category_id, place.partner_id,
                       place.advertiser_id, place.google_place_id, place.latitude,
                       place.longitude, place.blurb, place.is_active, place.maps_url,
                       place.mike_recommends
                FROM place_favourites AS fav
                JOIN identities AS i ON i.user_id = fav.user_id
                JOIN places AS place ON place.id = fav.place_id
                LEFT JOIN partners AS partner ON partner.id = place.partner_id
                LEFT JOIN advertisers AS advertiser ON advertiser.id = place.advertiser_id
                WHERE i.channel = $1
                  AND i.external_id = $2
                  AND place.is_active
                  AND (place.partner_id IS NULL OR partner.is_active)
                  AND (place.advertiser_id IS NULL OR advertiser.is_active)
                ORDER BY fav.created_at DESC, place.id
                """,
                channel,
                external_id,
            )
        return [_place_from_row(row) for row in rows]

    async def list_places(self) -> list[Place]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT {_PLACE_COLUMNS}
                FROM places
                ORDER BY name ASC
                """
            )
        return [_place_from_row(row) for row in rows]

    async def add_place_asset(
        self, place_id: UUID, path: str, sort_order: int = 0
    ) -> PlaceAsset:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO place_assets (place_id, path, sort_order)
                VALUES ($1, $2, $3)
                RETURNING id, place_id, path, sort_order
                """,
                place_id,
                path,
                sort_order,
            )
        return _place_asset_from_row(row)

    async def list_place_assets(self, place_id: UUID) -> list[PlaceAsset]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, place_id, path, sort_order
                FROM place_assets
                WHERE place_id = $1
                ORDER BY sort_order ASC, id ASC
                """,
                place_id,
            )
        return [_place_asset_from_row(row) for row in rows]

    async def delete_place_assets(self, asset_ids: list[UUID]) -> None:
        if not asset_ids:
            return
        async with self._pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM place_assets WHERE id = ANY($1::uuid[])",
                asset_ids,
            )

    async def list_partner_types(self) -> list[PartnerType]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT *
                FROM partner_types
                ORDER BY sort_order ASC, slug ASC
                """
            )
            return [_partner_type_from_row(row) for row in rows]

    async def get_partner_type(self, slug: str) -> PartnerType | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM partner_types WHERE slug = $1",
                slug,
            )
            if row is None:
                return None
            return _partner_type_from_row(row)

    async def create_partner_type(self, partner_type: PartnerType) -> PartnerType:
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO partner_types (
                    slug, is_menu_visible, sort_order, button_label, topic_label,
                    intro, fallback, caption_emoji, caption_cta, button_template,
                    follow_up_text, choice_phrase
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                """,
                partner_type.slug,
                partner_type.is_menu_visible,
                partner_type.sort_order,
                partner_type.button_label,
                partner_type.topic_label,
                partner_type.intro,
                partner_type.fallback,
                partner_type.caption_emoji,
                partner_type.caption_cta,
                partner_type.button_template,
                partner_type.follow_up_text,
                partner_type.choice_phrase,
            )
        return partner_type

    async def update_partner_type(self, slug: str, partner_type: PartnerType) -> PartnerType:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                existing = await conn.fetchrow(
                    "SELECT slug FROM partner_types WHERE slug = $1",
                    slug,
                )
                if existing is None:
                    raise KeyError(slug)

                if partner_type.slug != slug:
                    conflict = await conn.fetchrow(
                        "SELECT slug FROM partner_types WHERE slug = $1",
                        partner_type.slug,
                    )
                    if conflict is not None:
                        raise ValueError("partner type slug already exists")

                await conn.execute(
                    """
                    UPDATE partner_types SET
                        slug = $2,
                        is_menu_visible = $3,
                        sort_order = $4,
                        button_label = $5,
                        topic_label = $6,
                        intro = $7,
                        fallback = $8,
                        caption_emoji = $9,
                        caption_cta = $10,
                        button_template = $11,
                        follow_up_text = $12,
                        choice_phrase = $13
                    WHERE slug = $1
                    """,
                    slug,
                    partner_type.slug,
                    partner_type.is_menu_visible,
                    partner_type.sort_order,
                    partner_type.button_label,
                    partner_type.topic_label,
                    partner_type.intro,
                    partner_type.fallback,
                    partner_type.caption_emoji,
                    partner_type.caption_cta,
                    partner_type.button_template,
                    partner_type.follow_up_text,
                    partner_type.choice_phrase,
                )
                return partner_type

    async def create_advertiser(
        self,
        *,
        name: str,
        blurb: str = "",
        is_active: bool = True,
        whatsapp: str = "",
        telegram: str = "",
        site: str = "",
        phone: str = "",
        sort_order: int = 0,
    ) -> Advertiser:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO advertisers (
                    name, blurb, is_active, whatsapp, telegram, site, phone, sort_order
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                RETURNING {_ADVERTISER_COLUMNS}
                """,
                name,
                blurb or None,
                is_active,
                whatsapp,
                telegram,
                site,
                phone,
                sort_order,
            )
        return _advertiser_from_row(row)

    async def update_advertiser(
        self,
        advertiser_id: UUID,
        *,
        name: str,
        blurb: str = "",
        is_active: bool = True,
        sort_order: int = 0,
        whatsapp: str = "",
        telegram: str = "",
        site: str = "",
        phone: str = "",
    ) -> Advertiser:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                UPDATE advertisers SET
                    name = $2,
                    blurb = $3,
                    is_active = $4,
                    sort_order = $5,
                    whatsapp = $6,
                    telegram = $7,
                    site = $8,
                    phone = $9
                WHERE id = $1
                RETURNING {_ADVERTISER_COLUMNS}
                """,
                advertiser_id,
                name,
                blurb or None,
                is_active,
                sort_order,
                whatsapp,
                telegram,
                site,
                phone,
            )
        if row is None:
            raise KeyError(advertiser_id)
        return _advertiser_from_row(row)

    async def delete_advertiser(self, advertiser_id: UUID) -> None:
        async with self._pool.acquire() as conn:
            result = await conn.execute(
                "DELETE FROM advertisers WHERE id = $1",
                advertiser_id,
            )
        if result == "DELETE 0":
            raise KeyError(advertiser_id)

    async def set_advertiser_logo(
        self, advertiser_id: UUID, logo_path: str | None
    ) -> tuple[str | None, Advertiser]:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                WITH old AS (
                    SELECT logo_path FROM advertisers WHERE id = $1 FOR UPDATE
                ),
                updated AS (
                    UPDATE advertisers SET logo_path = $2
                    FROM old
                    WHERE advertisers.id = $1
                    RETURNING advertisers.id, advertisers.name, advertisers.blurb,
                        advertisers.logo_path, advertisers.is_active, advertisers.sort_order,
                        advertisers.whatsapp, advertisers.telegram, advertisers.site,
                        advertisers.phone, old.logo_path AS previous_logo_path
                )
                SELECT * FROM updated
                """,
                advertiser_id,
                logo_path,
            )
        if row is None:
            raise KeyError(advertiser_id)
        return row["previous_logo_path"], _advertiser_from_row(row)

    async def list_visible_advertisers(self) -> list[Advertiser]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT {_ADVERTISER_COLUMNS}
                FROM advertisers
                WHERE is_active
                ORDER BY sort_order ASC, name ASC
                """
            )
        return [_advertiser_from_row(row) for row in rows]

    async def list_advertisers(self) -> list[Advertiser]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT {_ADVERTISER_COLUMNS}
                FROM advertisers
                ORDER BY sort_order ASC, name ASC
                """
            )
        return [_advertiser_from_row(row) for row in rows]

    async def list_partners(self) -> list[Partner]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT partner.id, partner.name, partner_type.slug AS type,
                       partner.referral_url, partner.blurb, partner.logo_path,
                       partner.is_active, partner.sort_order
                FROM partners AS partner
                JOIN partner_types AS partner_type
                    ON partner_type.id = partner.partner_type_id
                ORDER BY partner_type.slug ASC, partner.sort_order ASC, partner.name ASC
                """
            )
            return [_partner_from_row(row) for row in rows]

    async def list_active_partners(self, partner_type: str) -> list[Partner]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT partner.id, partner.name, partner_type.slug AS type,
                       partner.referral_url, partner.blurb, partner.logo_path,
                       partner.sort_order
                FROM partners AS partner
                JOIN partner_types AS partner_type
                    ON partner_type.id = partner.partner_type_id
                WHERE partner_type.slug = $1 AND partner.is_active = true
                ORDER BY partner.sort_order ASC, partner.name ASC
                """,
                partner_type,
            )
            return [_partner_from_row(row, is_active=True) for row in rows]

    async def create_partner(
        self,
        *,
        name: str,
        type: str,
        referral_url: str,
        blurb: str = "",
        is_active: bool = True,
        sort_order: int = 0,
    ) -> Partner:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                WITH inserted AS (
                    INSERT INTO partners (
                        name, partner_type_id, referral_url, blurb, logo_path,
                        is_active, sort_order
                    )
                    SELECT $1, id, $3, $4, '', $5, $6
                    FROM partner_types
                    WHERE slug = $2
                    RETURNING id, name, partner_type_id, referral_url, blurb,
                        logo_path, is_active, sort_order
                )
                SELECT inserted.id, inserted.name, partner_type.slug AS type,
                       inserted.referral_url, inserted.blurb, inserted.logo_path,
                       inserted.is_active, inserted.sort_order
                FROM inserted
                JOIN partner_types AS partner_type
                    ON partner_type.id = inserted.partner_type_id
                """,
                name,
                type,
                referral_url,
                blurb,
                is_active,
                sort_order,
            )
        if row is None:
            raise KeyError(type)
        return _partner_from_row(row)

    async def update_partner(
        self,
        partner_id: UUID,
        *,
        name: str,
        type: str,
        referral_url: str,
        blurb: str = "",
        is_active: bool = True,
        sort_order: int = 0,
    ) -> Partner:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                WITH updated AS (
                    UPDATE partners SET
                        name = $2,
                        partner_type_id = (
                            SELECT id FROM partner_types WHERE slug = $3
                        ),
                        referral_url = $4,
                        blurb = $5,
                        is_active = $6,
                        sort_order = $7
                    WHERE id = $1
                    RETURNING id, name, partner_type_id, referral_url, blurb,
                        logo_path, is_active, sort_order
                )
                SELECT updated.id, updated.name, partner_type.slug AS type,
                       updated.referral_url, updated.blurb, updated.logo_path,
                       updated.is_active, updated.sort_order
                FROM updated
                JOIN partner_types AS partner_type
                    ON partner_type.id = updated.partner_type_id
                """,
                partner_id,
                name,
                type,
                referral_url,
                blurb,
                is_active,
                sort_order,
            )
        if row is None:
            raise KeyError(partner_id)
        return _partner_from_row(row)

    async def set_partner_logo(
        self, partner_id: UUID, logo_path: str | None
    ) -> tuple[str | None, Partner]:
        """Replace a partner's logo; returns (previous logo_path, updated partner)."""
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                WITH old AS (
                    SELECT logo_path FROM partners WHERE id = $1 FOR UPDATE
                ),
                updated AS (
                    UPDATE partners SET logo_path = $2
                    FROM old
                    WHERE partners.id = $1
                    RETURNING partners.id, partners.name, partners.partner_type_id,
                        partners.referral_url, partners.blurb, partners.logo_path,
                        partners.is_active, partners.sort_order,
                        old.logo_path AS previous_logo_path
                )
                SELECT updated.id, updated.name, partner_type.slug AS type,
                       updated.referral_url, updated.blurb, updated.logo_path,
                       updated.is_active, updated.sort_order, updated.previous_logo_path
                FROM updated
                JOIN partner_types AS partner_type
                    ON partner_type.id = updated.partner_type_id
                """,
                partner_id,
                logo_path,
            )
        if row is None:
            raise KeyError(partner_id)
        return row["previous_logo_path"], _partner_from_row(row)

    async def _fetch_topic_counts(
        self,
        conn: asyncpg.Connection,
        *,
        since_interval: str | None = None,
    ) -> dict[str, TopicCount]:
        if since_interval:
            rows = await conn.fetch(
                """
                SELECT topic,
                       count(*)::int AS taps,
                       count(DISTINCT user_id)::int AS unique_users
                FROM topic_events
                WHERE created_at >= now() - ($1::text)::interval
                GROUP BY topic
                """,
                since_interval,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT topic,
                       count(*)::int AS taps,
                       count(DISTINCT user_id)::int AS unique_users
                FROM topic_events
                GROUP BY topic
                """
            )
        return {
            row["topic"]: TopicCount(
                unique_users=row["unique_users"],
                taps=row["taps"],
            )
            for row in rows
        }

    async def _ensure_user(
        self,
        conn: asyncpg.Connection,
        channel: str,
        external_id: str,
        source: str,
    ) -> tuple[UUID, str]:
        row = await conn.fetchrow(
            """
            SELECT u.id, u.first_source
            FROM identities i
            JOIN users u ON u.id = i.user_id
            WHERE i.channel = $1 AND i.external_id = $2
            """,
            channel,
            external_id,
        )
        if row:
            if row["first_source"] == "unknown" and source != "unknown":
                await conn.execute(
                    "UPDATE users SET first_source = $1 WHERE id = $2",
                    source,
                    row["id"],
                )
                return row["id"], source
            return row["id"], row["first_source"]

        user_id = await conn.fetchval(
            """
            INSERT INTO users (first_source)
            VALUES ($1)
            RETURNING id
            """,
            source,
        )
        await conn.execute(
            """
            INSERT INTO identities (user_id, channel, external_id)
            VALUES ($1, $2, $3)
            """,
            user_id,
            channel,
            external_id,
        )
        return user_id, source

    async def _close_active_conversation(self, conn: asyncpg.Connection, user_id: UUID) -> None:
        await conn.execute(
            """
            UPDATE conversations
            SET status = 'closed', ended_at = now()
            WHERE user_id = $1 AND status = 'active'
            """,
            user_id,
        )

    async def _open_conversation(
        self,
        conn: asyncpg.Connection,
        user_id: UUID,
        source: str,
    ) -> UUID:
        return await conn.fetchval(
            """
            INSERT INTO conversations (user_id, source, status)
            VALUES ($1, $2, 'active')
            RETURNING id
            """,
            user_id,
            source,
        )

    async def place_partner_is_in_knowledge_base(self, place_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT 1
                FROM places
                JOIN knowledge_base ON knowledge_base.partner_id = places.partner_id
                WHERE places.id = $1
                """,
                place_id,
            )
        return row is not None

    async def partner_place_is_in_knowledge_base(self, partner_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT 1
                FROM knowledge_base
                JOIN places ON places.id = knowledge_base.place_id
                WHERE places.partner_id = $1
                """,
                partner_id,
            )
        return row is not None

    async def _knowledge_base_entry_by_id(
        self, conn: asyncpg.Connection, entry_id: UUID
    ) -> KnowledgeBaseEntry:
        row = await conn.fetchrow(
            _KNOWLEDGE_BASE_ROWS + " WHERE knowledge_base.id = $1",
            entry_id,
        )
        return _knowledge_base_entry(row)

    async def add_knowledge_base_partner(self, partner_id: UUID) -> KnowledgeBaseEntry:
        async with self._pool.acquire() as conn:
            entry_id = await conn.fetchval(
                """
                INSERT INTO knowledge_base (partner_id)
                VALUES ($1)
                RETURNING id
                """,
                partner_id,
            )
            return await self._knowledge_base_entry_by_id(conn, entry_id)

    async def add_knowledge_base_place(self, place_id: UUID) -> KnowledgeBaseEntry:
        async with self._pool.acquire() as conn:
            entry_id = await conn.fetchval(
                """
                INSERT INTO knowledge_base (place_id)
                VALUES ($1)
                RETURNING id
                """,
                place_id,
            )
            return await self._knowledge_base_entry_by_id(conn, entry_id)

    async def add_knowledge_base_advertiser(self, advertiser_id: UUID) -> KnowledgeBaseEntry:
        async with self._pool.acquire() as conn:
            entry_id = await conn.fetchval(
                """
                INSERT INTO knowledge_base (advertiser_id)
                VALUES ($1)
                RETURNING id
                """,
                advertiser_id,
            )
            return await self._knowledge_base_entry_by_id(conn, entry_id)

    async def list_knowledge_base(self) -> list[KnowledgeBaseEntry]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                _KNOWLEDGE_BASE_ROWS + " ORDER BY name ASC"
            )
        return [_knowledge_base_entry(row) for row in rows]

    async def delete_knowledge_base_entry(self, entry_id: UUID) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM knowledge_base WHERE id = $1",
                entry_id,
            )

    async def _fetch_active(
        self,
        conn: asyncpg.Connection,
        channel: str,
        external_id: str,
    ) -> ConversationContext | None:
        row = await conn.fetchrow(
            """
            SELECT u.id AS user_id,
                   c.id AS conversation_id,
                   c.source,
                   u.first_source
            FROM identities i
            JOIN users u ON u.id = i.user_id
            JOIN conversations c ON c.user_id = u.id AND c.status = 'active'
            WHERE i.channel = $1 AND i.external_id = $2
            """,
            channel,
            external_id,
        )
        if row is None:
            return None
        return ConversationContext(
            user_id=row["user_id"],
            conversation_id=row["conversation_id"],
            source=row["source"],
            first_source=row["first_source"],
        )

    async def _get_or_create_active(
        self,
        conn: asyncpg.Connection,
        channel: str,
        external_id: str,
    ) -> ConversationContext:
        ctx = await self._fetch_active(conn, channel, external_id)
        if ctx is not None:
            return ctx

        user_id, first_source = await self._ensure_user(conn, channel, external_id, "unknown")
        conversation_id = await self._open_conversation(conn, user_id, "unknown")
        return ConversationContext(
            user_id=user_id,
            conversation_id=conversation_id,
            source="unknown",
            first_source=first_source,
        )

    async def create_guest_session(self, *, guest_id: str, token_hash: str) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO guest_sessions (guest_id, token_hash)
                    VALUES ($1, $2)
                    """,
                    guest_id,
                    token_hash,
                )
                await self._get_or_create_active(conn, "guest", guest_id)

    async def mark_guest_lead_ready(self, guest_id: str) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE guest_sessions SET lead_ready = TRUE WHERE guest_id = $1",
                guest_id,
            )

    async def guest_lead_ready(self, guest_id: str) -> bool:
        async with self._pool.acquire() as conn:
            value = await conn.fetchval(
                "SELECT lead_ready FROM guest_sessions WHERE guest_id = $1",
                guest_id,
            )
            return bool(value)

    async def guest_id_for_token_hash(self, token_hash: str) -> str | None:
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT guest_id FROM guest_sessions WHERE token_hash = $1",
                token_hash,
            )

    async def get_thread_messages(
        self,
        channel: str,
        external_id: str,
        *,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            ctx = await self._fetch_active(conn, channel, external_id)
            if ctx is None:
                return []

            rows = await conn.fetch(
                """
                SELECT role, content, metadata
                FROM messages
                WHERE conversation_id = $1
                ORDER BY created_at DESC, id DESC
                LIMIT $2
                """,
                ctx.conversation_id,
                limit,
            )
            messages = []
            for row in reversed(rows):
                metadata = row["metadata"] or {}
                if isinstance(metadata, str):
                    metadata = json.loads(metadata)
                item = {"role": row["role"], "content": row["content"]}
                if metadata.get("kind"):
                    item["kind"] = metadata["kind"]
                if metadata.get("place_id"):
                    item["place_id"] = metadata["place_id"]
                if metadata.get("maps_url"):
                    item["maps_url"] = metadata["maps_url"]
                if metadata.get("places"):
                    item["places"] = metadata["places"]
                messages.append(item)
            return messages

    async def create_collection(
        self,
        *,
        title: str = "",
        description: str = "",
        status: str = "draft",
        is_featured: bool = False,
        interests: list[str] | None = None,
        sort_order: int = 0,
        place_ids: list[UUID] | None = None,
    ) -> Collection:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    INSERT INTO collections (
                        title, description, status, is_featured, interests, sort_order
                    )
                    VALUES ($1, $2, $3, $4, $5, $6)
                    RETURNING id
                    """,
                    title,
                    description,
                    status,
                    is_featured,
                    interests or [],
                    sort_order,
                )
                collection_id = row["id"]
                for index, place_id in enumerate(place_ids or []):
                    await conn.execute(
                        """
                        INSERT INTO collection_places (collection_id, place_id, sort_order)
                        VALUES ($1, $2, $3)
                        """,
                        collection_id,
                        place_id,
                        index,
                    )
                stored = await conn.fetchrow(
                    f"""
                    SELECT {_COLLECTION_COLUMNS}
                    FROM collections AS collection
                    WHERE collection.id = $1
                    """,
                    collection_id,
                )
        return _collection_from_row(stored)

    async def list_collections(self) -> list[Collection]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT {_COLLECTION_COLUMNS}
                FROM collections AS collection
                ORDER BY collection.sort_order ASC, collection.id ASC
                """
            )
        return [_collection_from_row(row) for row in rows]

    async def get_collection(self, collection_id: UUID) -> Collection | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                SELECT {_COLLECTION_COLUMNS}
                FROM collections AS collection
                WHERE collection.id = $1
                """,
                collection_id,
            )
        return None if row is None else _collection_from_row(row)

    async def update_collection(
        self,
        collection_id: UUID,
        *,
        title: str | None = None,
        description: str | None = None,
        status: str | None = None,
        is_featured: bool | None = None,
        interests: list[str] | None = None,
        sort_order: int | None = None,
        place_ids: list[UUID] | None = None,
    ) -> Collection:
        current = await self.get_collection(collection_id)
        if current is None:
            raise KeyError(collection_id)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    UPDATE collections
                    SET title = $2,
                        description = $3,
                        status = $4,
                        is_featured = $5,
                        interests = $6,
                        sort_order = $7,
                        updated_at = now()
                    WHERE id = $1
                    """,
                    collection_id,
                    current.title if title is None else title,
                    current.description if description is None else description,
                    current.status if status is None else status,
                    current.is_featured if is_featured is None else is_featured,
                    list(current.interests) if interests is None else interests,
                    current.sort_order if sort_order is None else sort_order,
                )
                if place_ids is not None:
                    await conn.execute(
                        "DELETE FROM collection_places WHERE collection_id = $1",
                        collection_id,
                    )
                    for index, place_id in enumerate(place_ids):
                        await conn.execute(
                            """
                            INSERT INTO collection_places (collection_id, place_id, sort_order)
                            VALUES ($1, $2, $3)
                            """,
                            collection_id,
                            place_id,
                            index,
                        )
        updated = await self.get_collection(collection_id)
        assert updated is not None
        return updated

    async def delete_collection(self, collection_id: UUID) -> None:
        async with self._pool.acquire() as conn:
            result = await conn.execute(
                "DELETE FROM collections WHERE id = $1",
                collection_id,
            )
        if result == "DELETE 0":
            raise KeyError(collection_id)

    async def set_collection_cover(self, collection_id: UUID, cover_path: str) -> Collection:
        async with self._pool.acquire() as conn:
            updated = await conn.execute(
                """
                UPDATE collections
                SET cover_path = $2, updated_at = now()
                WHERE id = $1
                """,
                collection_id,
                cover_path,
            )
            if updated == "UPDATE 0":
                raise KeyError(collection_id)
        collection = await self.get_collection(collection_id)
        assert collection is not None
        return collection
