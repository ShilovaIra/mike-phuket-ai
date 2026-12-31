from __future__ import annotations

import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import List, Literal, Optional
from uuid import UUID

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from admin_api.broadcasts import router as broadcasts_router
from admin_api.crm import router as crm_router
from admin_api.map import router as map_router
from admin_api.deps import require_admin
from admin_api.partner_logos import router as partner_logos_router
from admin_api.place_photos import (
    attach_place_photos,
    clear_place_photos,
    replace_place_photos,
)
from admin_api.collection_photos import attach_collection_cover, require_collection_upload_token
from admin_api.collection_photos import router as collection_photos_router
from admin_api.place_photos import router as place_photos_router
from admin_api.passwords import verify_password
from admin_api.payloads import advertiser_payload, partner_payload
from editorial_collections import Collection
from knowledge_base import KnowledgeBaseEntry
from admin_api.tokens import create_access_token
from db.store import AdminUser, SessionStore
from db.url import resolve_database_url
from partner_dashboard.router import router as partner_dashboard_router
from maps_pin import follow_maps_redirect, resolve_maps_link
from advertisers import contact_links
from partners import PartnerType
from place_maps import tracked_maps_url
from guest_chat import (
    GUEST_CHANNEL,
    enforce_rate_limit,
    guest_id_for_token,
    InvalidGuestToken,
    MikeUnavailable as GuestMikeUnavailable,
    RateLimited as GuestRateLimited,
    ReplyInFlight as GuestReplyInFlight,
    LeadNotReady as GuestLeadNotReady,
    create_session as guest_create_session,
    save_catalog_turn as guest_save_catalog_turn,
    send_llm as guest_send_llm,
    submit_lead as guest_submit_lead,
    thread as guest_thread,
)
from tma_chat import (
    InvalidInitData,
    MikeUnavailable,
    ReplyInFlight,
    default_mike_model,
    history as tma_history,
    notify_admins,
    open_topic as tma_open_topic,
    send as tma_send,
)
from property_requests import deliver_property_request, DeliveryUnavailable
from tma_favourites import list_places as tma_favourite_places
from tma_favourites import list_saved as tma_list_saved
from tma_favourites import open_session as tma_open_session
from tma_favourites import save_advertiser as tma_save_advertiser
from tma_favourites import save_partner as tma_save_partner
from tma_favourites import save_place as tma_save_place
from tma_offers import offer_for_user, open_partner_offer as tma_open_partner_offer
from place_catalog import Place, PlaceAsset, PlaceCategory
from storage import AssetStorage
from topic_labels import labeled_topic_rows

PLACEHOLDER_COVER = "media/places/placeholder.jpg"


def _type_label(topic_label: str) -> str:
    text = topic_label.strip()
    while text and not text[0].isalnum():
        text = text[1:]
    return text.lstrip()


def _catalog_advertiser(advertiser, storage: AssetStorage | None = None) -> dict:
    card = advertiser_payload(advertiser, storage)
    return {
        "id": card["id"],
        "name": card["name"],
        "blurb": card["blurb"],
        "logo_url": card["logo_url"],
        "sort_order": card["sort_order"],
    }


def _catalog_partner(partner, storage: AssetStorage | None) -> dict:
    logo = partner.logo_path or ""
    logo_url = storage.public_url(logo) if logo and storage is not None else logo
    return {
        "id": str(partner.id),
        "name": partner.name,
        "blurb": partner.blurb or "",
        "logo_url": logo_url,
        "sort_order": partner.sort_order,
    }


def _catalog_card(
    place: Place,
    category: str,
    photo_url: str,
    partner: dict | None = None,
    *,
    category_slug: str = "",
    advertiser: dict | None = None,
) -> dict:
    return {
        "id": str(place.id),
        "name": place.name,
        "category": category,
        "category_slug": category_slug,
        "blurb": place.blurb or "",
        "maps_url": tracked_maps_url(
            place_id=place.id, partner_id=place.partner_id, maps_url=place.maps_url
        ),
        "photo_url": photo_url,
        "mike_recommends": place.mike_recommends,
        "partner": partner,
        "advertiser": advertiser,
    }


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TmaMessageIn(BaseModel):
    text: str


class GuestCatalogTurnIn(BaseModel):
    question: str
    text: str
    place_id: Optional[str] = None


class GuestLlmTurnIn(BaseModel):
    text: str


class GuestPropertyIn(BaseModel):
    request_id: str = Field(min_length=10, max_length=80, pattern=r"^[a-zA-Z0-9-]+$")
    intent: Literal["Арендовать", "Купить", "Задать вопрос"]
    details: str = Field(max_length=650)
    budget: str = Field(max_length=100)
    contact: str = Field(max_length=40, pattern=r"^(@[A-Za-z][A-Za-z0-9_]{3,31}|[+]?[0-9 ()-]{7,24})$")
    consent: Literal[True]

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: str) -> str:
        if not value.startswith("@") and sum(c.isdigit() for c in value) < 7:
            raise ValueError("invalid phone")
        return value


class GuestLeadIn(BaseModel):
    contact: str


class TmaOpenerIn(BaseModel):
    kind: Literal["property", "other"]


class KnowledgeBaseIn(BaseModel):
    partner_id: Optional[UUID] = None
    place_id: Optional[UUID] = None
    advertiser_id: Optional[UUID] = None

    @model_validator(mode="after")
    def one_target(self):
        chosen = [self.partner_id, self.place_id, self.advertiser_id]
        if sum(item is not None for item in chosen) != 1:
            raise ValueError("Укажите место, партнёра или рекламодателя")
        return self


def _knowledge_base_payload(entry: KnowledgeBaseEntry) -> dict:
    return {
        "id": str(entry.id),
        "partner_id": None if entry.partner_id is None else str(entry.partner_id),
        "place_id": None if entry.place_id is None else str(entry.place_id),
        "advertiser_id": None if entry.advertiser_id is None else str(entry.advertiser_id),
        "name": entry.name,
        "kind": entry.kind,
        "blurb": entry.blurb,
        "referral_url": entry.referral_url,
        "maps_url": entry.maps_url,
        "contacts": contact_links(entry),
        "in_chat": entry.is_visible,
    }


class FavouriteIn(BaseModel):
    saved: bool


class PartnerTypeIn(BaseModel):
    slug: str
    is_menu_visible: bool
    sort_order: int
    button_label: str
    topic_label: str
    intro: str
    fallback: str
    caption_emoji: str
    caption_cta: str
    button_template: str
    follow_up_text: str = ""
    choice_phrase: str

    @field_validator("choice_phrase")
    @classmethod
    def choice_phrase_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("choice_phrase is required")
        return stripped


class PlaceCategoryIn(BaseModel):
    slug: str
    label: str
    sort_order: int


class PlaceCategoryUpdate(BaseModel):
    label: str
    sort_order: int


class PlacePhotoIn(BaseModel):
    upload_token: str
    is_cover: bool = False


class CollectionIn(BaseModel):
    title: str = ""
    description: str = ""
    status: str = "draft"
    is_featured: bool = False
    interests: List[str] = []
    sort_order: int = 0
    place_ids: List[UUID] = []
    cover_upload_token: Optional[str] = None


ALLOWED_COLLECTION_STATUSES = {"draft", "published", "archived"}
ALLOWED_COLLECTION_INTERESTS = {"beaches", "food", "walks", "viewpoints", "excursions"}
ALLOWED_COLLECTION_TRANSITIONS = {
    ("draft", "published"),
    ("published", "draft"),
    ("published", "archived"),
    ("archived", "draft"),
}


def _validate_collection_write(
    *,
    title: str,
    description: str,
    status: str,
    interests: list[str],
    place_ids: list[UUID],
    has_cover: bool,
) -> None:
    if status not in ALLOWED_COLLECTION_STATUSES:
        raise HTTPException(status_code=400, detail="Некорректный статус подборки")
    unknown = [item for item in interests if item not in ALLOWED_COLLECTION_INTERESTS]
    if unknown:
        raise HTTPException(status_code=400, detail="Некорректный интерес")
    if status == "published":
        if not title.strip() or not description.strip() or not has_cover or not place_ids:
            raise HTTPException(
                status_code=400,
                detail="Для публикации нужны название, описание, обложка и место",
            )


class CollectionUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    is_featured: Optional[bool] = None
    interests: Optional[List[str]] = None
    sort_order: Optional[int] = None
    place_ids: Optional[List[UUID]] = None
    cover_upload_token: Optional[str] = None


def _public_collection_payload(collection: Collection, storage=None) -> dict:
    payload = _collection_payload(collection, storage)
    return {
        "id": payload["id"],
        "title": payload["title"],
        "description": payload["description"],
        "cover_url": payload["cover_url"],
        "is_featured": payload["is_featured"],
        "interests": payload["interests"],
        "sort_order": payload["sort_order"],
        "place_ids": payload["place_ids"],
        "place_count": len(payload["place_ids"]),
    }


def _collection_payload(collection: Collection, storage=None) -> dict:
    cover_url = None
    if collection.cover_path:
        cover_url = (
            storage.public_url(collection.cover_path)
            if storage is not None
            else collection.cover_path
        )
    return {
        "id": str(collection.id),
        "title": collection.title,
        "description": collection.description,
        "status": collection.status,
        "is_featured": collection.is_featured,
        "interests": list(collection.interests),
        "sort_order": collection.sort_order,
        "place_ids": [str(place_id) for place_id in collection.place_ids],
        "cover_url": cover_url,
        "created_at": collection.created_at.isoformat(),
        "updated_at": collection.updated_at.isoformat(),
    }


class PlaceIn(BaseModel):
    name: str
    category: str
    maps_url: str
    blurb: str = ""
    partner_id: Optional[UUID] = None
    advertiser_id: Optional[UUID] = None
    is_active: bool = True
    mike_recommends: bool = False
    photos: Optional[List[PlacePhotoIn]] = None

    @model_validator(mode="after")
    def one_owner(self):
        if self.partner_id is not None and self.advertiser_id is not None:
            raise ValueError("У места один владелец")
        return self


class PartnerIn(BaseModel):
    name: str
    type: str
    referral_url: str
    blurb: str = ""
    is_active: bool = True
    sort_order: int = 0


class AdvertiserIn(BaseModel):
    name: str
    blurb: str = ""
    whatsapp: str = ""
    telegram: str = ""
    site: str = ""
    phone: str = ""
    is_active: bool = True
    sort_order: int = 0


def _partner_type_payload(partner_type: PartnerType) -> dict:
    return asdict(partner_type)


def _place_category_payload(category: PlaceCategory) -> dict:
    payload = asdict(category)
    payload["id"] = str(category.id)
    return payload


def _place_payload(
    place: Place,
    category_slug: str,
    assets: list[PlaceAsset] | None = None,
    storage: AssetStorage | None = None,
) -> dict:
    photos = []
    for asset in assets or ():
        photo = {"id": str(asset.id), "path": asset.path}
        if storage is not None:
            photo["url"] = storage.public_url(asset.path)
        photos.append(photo)
    return {
        "id": str(place.id),
        "name": place.name,
        "category": category_slug,
        "maps_url": place.maps_url or "",
        "blurb": place.blurb or "",
        "latitude": place.latitude,
        "longitude": place.longitude,
        "partner_id": None if place.partner_id is None else str(place.partner_id),
        "advertiser_id": None if place.advertiser_id is None else str(place.advertiser_id),
        "is_active": place.is_active,
        "mike_recommends": place.mike_recommends,
        "photos": photos,
        "cover": photos[0]["path"] if photos else PLACEHOLDER_COVER,
    }


_FROM_ENV = object()


def create_app(
    *,
    store: SessionStore | None = None,
    storage: AssetStorage | None | object = _FROM_ENV,
    maps_fetch=None,
    mike_model=None,
    notify_lead=None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owned = False
        if store is not None:
            app.state.store = store
        else:
            database_url = resolve_database_url()
            if not database_url:
                raise RuntimeError("DATABASE_URL or POSTGRES_* is required")
            app.state.store = await SessionStore.create(database_url)
            owned = True
        yield
        if owned:
            await app.state.store.close()

    app = FastAPI(title="Mike AI Admin API", lifespan=lifespan)
    if store is not None:
        app.state.store = store
    app.state.storage = AssetStorage.from_env(os.environ) if storage is _FROM_ENV else storage
    app.state.maps_fetch = maps_fetch or follow_maps_redirect
    app.state.mike_model = mike_model
    app.state.notify_lead = notify_admins if notify_lead is None else notify_lead

    origins = [
        origin.strip()
        for origin in os.environ.get("ADMIN_CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _store(request: Request) -> SessionStore:
        return request.app.state.store

    @app.post("/api/auth/login", response_model=LoginResponse)
    async def login(request: Request, body: LoginRequest) -> LoginResponse:
        admin = await _store(request).get_admin_by_email(body.email)
        if admin is None or not verify_password(body.password, admin.password_hash):
            raise HTTPException(status_code=401, detail="Неверный email или пароль")
        token = create_access_token(admin_id=admin.id, email=admin.email)
        return LoginResponse(access_token=token)

    @app.get("/api/auth/me")
    async def me(admin: AdminUser = Depends(require_admin)) -> dict:
        return {"email": admin.email}

    @app.get("/api/stats")
    async def stats(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        store = _store(request)
        bot_stats = await store.get_bot_stats()
        partner_types = await store.list_partner_types()
        payload = asdict(bot_stats)
        payload["topics_all_time"] = labeled_topic_rows(
            bot_stats.topics_all_time, partner_types
        )
        payload["topics_7d"] = labeled_topic_rows(bot_stats.topics_7d, partner_types)
        return payload

    @app.get("/api/partner-types")
    @app.get("/api/partner-types/", include_in_schema=False)
    async def list_partner_types(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        try:
            items = await _store(request).list_partner_types()
            return [_partner_type_payload(item) for item in items]
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/partner-types", status_code=201)
    async def create_partner_type(
        request: Request,
        body: PartnerTypeIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        try:
            created = await _store(request).create_partner_type(PartnerType(**body.model_dump()))
        except asyncpg.UniqueViolationError:
            raise HTTPException(status_code=409, detail="Тип с таким slug уже существует") from None
        return _partner_type_payload(created)

    @app.patch("/api/partner-types/{slug}")
    async def update_partner_type(
        request: Request,
        slug: str,
        body: PartnerTypeIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        try:
            updated = await _store(request).update_partner_type(slug, PartnerType(**body.model_dump()))
        except KeyError:
            raise HTTPException(status_code=404, detail="Тип партнёра не найден") from None
        except ValueError:
            raise HTTPException(status_code=409, detail="Тип с таким slug уже существует") from None
        return _partner_type_payload(updated)

    @app.get("/api/place-categories")
    async def list_place_categories(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        items = await _store(request).list_place_categories()
        return [_place_category_payload(item) for item in items]

    @app.post("/api/place-categories", status_code=201)
    async def create_place_category(
        request: Request,
        body: PlaceCategoryIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        created = await _store(request).create_place_category(
            slug=body.slug,
            label=body.label,
            sort_order=body.sort_order,
        )
        return _place_category_payload(created)

    @app.patch("/api/place-categories/{slug}")
    async def update_place_category(
        request: Request,
        slug: str,
        body: PlaceCategoryUpdate,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        updated = await _store(request).update_place_category(
            slug,
            label=body.label,
            sort_order=body.sort_order,
        )
        return _place_category_payload(updated)

    @app.delete("/api/place-categories/{slug}", status_code=204)
    async def delete_place_category(
        request: Request,
        slug: str,
        admin: AdminUser = Depends(require_admin),
    ) -> None:
        _ = admin
        try:
            await _store(request).delete_place_category(slug)
        except asyncpg.ForeignKeyViolationError:
            raise HTTPException(
                status_code=409, detail="Категорию используют места"
            ) from None

    @app.get("/api/collections")
    async def list_collections(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        return [
            _collection_payload(collection, request.app.state.storage)
            for collection in await _store(request).list_collections()
        ]

    @app.post("/api/collections", status_code=201)
    async def create_collection(
        request: Request,
        body: CollectionIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        if len(body.place_ids) != len(set(body.place_ids)):
            raise HTTPException(status_code=400, detail="Место уже есть в подборке")
        if body.status not in {"draft", "published"}:
            raise HTTPException(status_code=409, detail="Нельзя изменить статус подборки")
        _validate_collection_write(
            title=body.title,
            description=body.description,
            status=body.status,
            interests=body.interests,
            place_ids=body.place_ids,
            has_cover=bool(body.cover_upload_token),
        )
        if body.cover_upload_token:
            require_collection_upload_token(body.cover_upload_token)
        try:
            created = await _store(request).create_collection(
                title=body.title,
                description=body.description,
                status=body.status,
                is_featured=body.is_featured,
                interests=body.interests,
                sort_order=body.sort_order,
                place_ids=body.place_ids,
            )
        except asyncpg.ForeignKeyViolationError:
            raise HTTPException(status_code=400, detail="Место не найдено") from None
        if body.cover_upload_token:
            try:
                created = await attach_collection_cover(
                    request, created.id, body.cover_upload_token
                )
            except HTTPException:
                await _store(request).delete_collection(created.id)
                raise
        return _collection_payload(created, request.app.state.storage)

    @app.get("/api/collections/{collection_id}")
    async def get_collection(
        request: Request,
        collection_id: UUID,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        collection = await _store(request).get_collection(collection_id)
        if collection is None:
            raise HTTPException(status_code=404, detail="Подборка не найдена")
        return _collection_payload(collection, request.app.state.storage)

    @app.patch("/api/collections/{collection_id}")
    async def update_collection(
        request: Request,
        collection_id: UUID,
        body: CollectionUpdate,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        current = await _store(request).get_collection(collection_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Подборка не найдена")
        title = current.title if body.title is None else body.title
        description = current.description if body.description is None else body.description
        status = current.status if body.status is None else body.status
        if status != current.status and (current.status, status) not in ALLOWED_COLLECTION_TRANSITIONS:
            raise HTTPException(status_code=409, detail="Нельзя изменить статус подборки")
        featured = current.is_featured if body.is_featured is None else body.is_featured
        if status == "archived":
            if body.is_featured:
                raise HTTPException(
                    status_code=400, detail="Архивную подборку нельзя сделать избранной"
                )
            featured = False
        interests = list(current.interests) if body.interests is None else body.interests
        place_ids = list(current.place_ids) if body.place_ids is None else body.place_ids
        if len(place_ids) != len(set(place_ids)):
            raise HTTPException(status_code=400, detail="Место уже есть в подборке")
        _validate_collection_write(
            title=title,
            description=description,
            status=status,
            interests=interests,
            place_ids=place_ids,
            has_cover=bool(current.cover_path or body.cover_upload_token),
        )
        try:
            updated = await _store(request).update_collection(
                collection_id,
                title=body.title,
                description=body.description,
                status=body.status,
                is_featured=featured,
                interests=body.interests,
                sort_order=body.sort_order,
                place_ids=body.place_ids,
            )
        except asyncpg.ForeignKeyViolationError:
            raise HTTPException(status_code=400, detail="Место не найдено") from None
        if body.cover_upload_token:
            updated = await attach_collection_cover(
                request, collection_id, body.cover_upload_token
            )
        return _collection_payload(updated, request.app.state.storage)

    @app.delete("/api/collections/{collection_id}", status_code=204)
    async def delete_collection(
        request: Request,
        collection_id: UUID,
        admin: AdminUser = Depends(require_admin),
    ) -> None:
        _ = admin
        current = await _store(request).get_collection(collection_id)
        if current is None:
            raise HTTPException(status_code=404, detail="Подборка не найдена")
        if current.status != "draft":
            raise HTTPException(status_code=409, detail="Удалить можно только черновик")
        await _store(request).delete_collection(collection_id)

    @app.get("/api/places")
    async def list_places(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        store = _store(request)
        categories = {item.id: item.slug for item in await store.list_place_categories()}
        payloads = []
        for place in await store.list_places():
            assets = await store.list_place_assets(place.id)
            payloads.append(
                _place_payload(
                    place,
                    categories[place.category_id],
                    assets,
                    request.app.state.storage,
                )
            )
        return payloads

    async def _public_collection(
        request: Request, collection: Collection
    ) -> dict | None:
        visible = {place.id for place in await _store(request).list_visible_places()}
        place_ids = tuple(place_id for place_id in collection.place_ids if place_id in visible)
        if collection.status != "published" or not place_ids:
            return None
        visible_collection = Collection(
            id=collection.id,
            title=collection.title,
            description=collection.description,
            cover_path=collection.cover_path,
            status=collection.status,
            is_featured=collection.is_featured,
            interests=collection.interests,
            sort_order=collection.sort_order,
            created_at=collection.created_at,
            updated_at=collection.updated_at,
            place_ids=place_ids,
        )
        return _public_collection_payload(visible_collection, request.app.state.storage)

    @app.get("/api/catalog/collections")
    async def list_catalog_collections(request: Request) -> list[dict]:
        payloads = []
        for collection in await _store(request).list_collections():
            payload = await _public_collection(request, collection)
            if payload is not None:
                payloads.append(payload)
        return payloads

    @app.get("/api/catalog/collections/{collection_id}")
    async def get_catalog_collection(request: Request, collection_id: UUID) -> dict:
        collection = await _store(request).get_collection(collection_id)
        payload = None if collection is None else await _public_collection(request, collection)
        if payload is None:
            raise HTTPException(status_code=404, detail="Подборка не найдена")
        return payload

    @app.get("/api/catalog/places")
    async def list_catalog_places(request: Request) -> list[dict]:
        store = _store(request)
        categories = {item.id: item for item in await store.list_place_categories()}
        partners = {item.id: item for item in await store.list_partners()}
        advertisers = {item.id: item for item in await store.list_advertisers()}
        storage = request.app.state.storage
        payloads = []
        for place in await store.list_visible_places():
            assets = await store.list_place_assets(place.id)
            cover = assets[0].path if assets else PLACEHOLDER_COVER
            photo_url = storage.public_url(cover) if storage is not None else cover
            bound = partners.get(place.partner_id) if place.partner_id else None
            partner = _catalog_partner(bound, storage) if bound is not None else None
            owner = advertisers.get(place.advertiser_id) if place.advertiser_id else None
            advertiser = _catalog_advertiser(owner, storage) if owner is not None else None
            category = categories[place.category_id]
            payloads.append(
                _catalog_card(
                    place,
                    category.label,
                    photo_url,
                    partner,
                    category_slug=category.slug,
                    advertiser=advertiser,
                )
            )
        return payloads

    @app.get("/api/catalog/partners")
    async def list_catalog_partners(request: Request) -> list[dict]:
        store = _store(request)
        types = {item.slug: item for item in await store.list_partner_types()}
        storage = request.app.state.storage
        payloads = []
        for partner in await store.list_partners():
            if not partner.is_active:
                continue
            card = _catalog_partner(partner, storage)
            card["type"] = partner.type
            card["type_label"] = _type_label(types[partner.type].topic_label)
            payloads.append(card)
        return payloads

    @app.get("/api/catalog/advertisers")
    async def list_catalog_advertisers(request: Request) -> list[dict]:
        storage = request.app.state.storage
        payloads = []
        for advertiser in await _store(request).list_visible_advertisers():
            card = _catalog_advertiser(advertiser, storage)
            card["contacts"] = contact_links(advertiser)
            payloads.append(card)
        return payloads

    @app.post("/api/places", status_code=201)
    async def create_place(
        request: Request,
        body: PlaceIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        store = _store(request)
        category = next(
            (
                item
                for item in await store.list_place_categories()
                if item.slug == body.category
            ),
            None,
        )
        if category is None:
            raise HTTPException(status_code=404, detail="Категория не найдена")
        resolved = resolve_maps_link(body.maps_url, request.app.state.maps_fetch)
        if resolved is None:
            raise HTTPException(status_code=400, detail="В ссылке нет координат")
        maps_url, latitude, longitude = resolved
        try:
            created = await store.create_place(
                name=body.name,
                category_id=category.id,
                google_place_id=None,
                latitude=latitude,
                longitude=longitude,
                maps_url=maps_url,
                partner_id=body.partner_id,
                advertiser_id=body.advertiser_id,
                is_active=body.is_active,
                blurb=body.blurb or None,
                mike_recommends=body.mike_recommends,
            )
        except asyncpg.UniqueViolationError:
            raise HTTPException(status_code=409, detail="Это место уже есть") from None
        assets = await attach_place_photos(request, created.id, body.photos or [])
        from rag.indexer import safe_refresh

        await safe_refresh(store)
        return _place_payload(created, category.slug, assets, request.app.state.storage)

    @app.patch("/api/places/{place_id}")
    async def update_place(
        request: Request,
        place_id: UUID,
        body: PlaceIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        store = _store(request)
        category = next(
            (
                item
                for item in await store.list_place_categories()
                if item.slug == body.category
            ),
            None,
        )
        if category is None:
            raise HTTPException(status_code=404, detail="Категория не найдена")
        resolved = resolve_maps_link(body.maps_url, request.app.state.maps_fetch)
        if resolved is None:
            raise HTTPException(status_code=400, detail="В ссылке нет координат")
        maps_url, latitude, longitude = resolved
        try:
            updated = await store.update_place(
                place_id,
                name=body.name,
                category_id=category.id,
                google_place_id=None,
                latitude=latitude,
                longitude=longitude,
                maps_url=maps_url,
                partner_id=body.partner_id,
                advertiser_id=body.advertiser_id,
                is_active=body.is_active,
                blurb=body.blurb or None,
                mike_recommends=body.mike_recommends,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Место не найдено") from None
        except asyncpg.UniqueViolationError:
            raise HTTPException(status_code=409, detail="Это место уже есть") from None
        if body.photos is None:
            assets = await store.list_place_assets(place_id)
        elif body.photos:
            assets = await replace_place_photos(request, place_id, body.photos)
        else:
            assets = await clear_place_photos(request, place_id)
        from rag.indexer import safe_refresh

        await safe_refresh(store)
        return _place_payload(updated, category.slug, assets, request.app.state.storage)

    @app.get("/api/partners")
    async def list_partners(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        storage = request.app.state.storage
        return [partner_payload(item, storage) for item in await _store(request).list_partners()]

    @app.post("/api/partners", status_code=201)
    async def create_partner(
        request: Request,
        body: PartnerIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        created = await _store(request).create_partner(
            name=body.name,
            type=body.type,
            referral_url=body.referral_url,
            blurb=body.blurb,
            is_active=body.is_active,
            sort_order=body.sort_order,
        )
        from rag.indexer import safe_refresh

        await safe_refresh(_store(request))
        return partner_payload(created, request.app.state.storage)

    @app.post("/api/advertisers", status_code=201)
    async def create_advertiser(
        request: Request,
        body: AdvertiserIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        created = await _store(request).create_advertiser(
            name=body.name,
            blurb=body.blurb,
            is_active=body.is_active,
            whatsapp=body.whatsapp,
            telegram=body.telegram,
            site=body.site,
            phone=body.phone,
            sort_order=body.sort_order,
        )
        from rag.indexer import safe_refresh

        await safe_refresh(_store(request))
        return advertiser_payload(created, request.app.state.storage)

    @app.get("/api/advertisers")
    async def list_advertisers(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        storage = request.app.state.storage
        return [
            advertiser_payload(advertiser, storage)
            for advertiser in await _store(request).list_advertisers()
        ]

    @app.patch("/api/advertisers/{advertiser_id}")
    async def update_advertiser(
        request: Request,
        advertiser_id: UUID,
        body: AdvertiserIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        try:
            updated = await _store(request).update_advertiser(
                advertiser_id,
                name=body.name,
                blurb=body.blurb,
                is_active=body.is_active,
                sort_order=body.sort_order,
                whatsapp=body.whatsapp,
                telegram=body.telegram,
                site=body.site,
                phone=body.phone,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Рекламодатель не найден") from None
        from rag.indexer import safe_refresh

        await safe_refresh(_store(request))
        return advertiser_payload(updated, request.app.state.storage)

    @app.delete("/api/advertisers/{advertiser_id}", status_code=204)
    async def delete_advertiser(
        request: Request,
        advertiser_id: UUID,
        admin: AdminUser = Depends(require_admin),
    ) -> None:
        _ = admin
        try:
            await _store(request).delete_advertiser(advertiser_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Рекламодатель не найден") from None

    @app.patch("/api/partners/{partner_id}")
    async def update_partner(
        request: Request,
        partner_id: UUID,
        body: PartnerIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        try:
            updated = await _store(request).update_partner(
                partner_id,
                name=body.name,
                type=body.type,
                referral_url=body.referral_url,
                blurb=body.blurb,
                is_active=body.is_active,
                sort_order=body.sort_order,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Партнёр не найден") from None
        from rag.indexer import safe_refresh

        await safe_refresh(_store(request))
        return partner_payload(updated, request.app.state.storage)

    @app.get("/api/knowledge-base")
    async def list_knowledge_base(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> list[dict]:
        _ = admin
        store = _store(request)
        entries = await store.list_knowledge_base()
        from rag.indexer import index_status_for_kb, safe_refresh

        await safe_refresh(store)
        statuses = await index_status_for_kb(store)
        payload = []
        for entry in entries:
            item = _knowledge_base_payload(entry)
            status = statuses.get(str(entry.id), {})
            item["index_status"] = status.get("index_status") or "pending"
            item["indexed_at"] = status.get("indexed_at")
            payload.append(item)
        return payload

    @app.post("/api/knowledge-base", status_code=201)
    async def add_knowledge_base_entry(
        request: Request,
        body: KnowledgeBaseIn,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        store = _store(request)
        try:
            if body.place_id is not None:
                if await store.place_partner_is_in_knowledge_base(body.place_id):
                    raise HTTPException(status_code=409, detail="Уже в базе знаний")
                entry = await store.add_knowledge_base_place(body.place_id)
            elif body.advertiser_id is not None:
                entry = await store.add_knowledge_base_advertiser(body.advertiser_id)
            else:
                partner_id = body.partner_id
                assert partner_id is not None
                if await store.partner_place_is_in_knowledge_base(partner_id):
                    raise HTTPException(status_code=409, detail="Уже в базе знаний")
                entry = await store.add_knowledge_base_partner(partner_id)
        except asyncpg.UniqueViolationError:
            raise HTTPException(status_code=409, detail="Уже в базе знаний") from None
        from rag.indexer import safe_refresh

        await safe_refresh(store)
        return _knowledge_base_payload(entry)

    @app.delete("/api/knowledge-base/{entry_id}", status_code=204)
    async def delete_knowledge_base_entry(
        request: Request,
        entry_id: UUID,
        admin: AdminUser = Depends(require_admin),
    ) -> None:
        _ = admin
        store = _store(request)
        await store.delete_knowledge_base_entry(entry_id)
        from rag.indexer import safe_refresh

        await safe_refresh(store)


    @app.post("/api/search-index/reindex")
    async def reindex_search_documents(
        request: Request,
        admin: AdminUser = Depends(require_admin),
    ) -> dict:
        _ = admin
        from rag.embeddings import embedder_from_env
        from rag.indexer import refresh_all

        counts = await refresh_all(_store(request), embedder_from_env())
        return {"ok": True, "counts": counts}

    def _tma_init_data(authorization: Optional[str]) -> str:
        if not authorization or not authorization.startswith("tma "):
            raise HTTPException(status_code=401, detail="unauthorized")
        return authorization[4:].strip()

    def _guest_token(authorization: Optional[str]) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="unauthorized")
        token = authorization[7:].strip()
        if not token:
            raise HTTPException(status_code=401, detail="unauthorized")
        return token

    @app.post("/api/guest/session")
    async def create_guest_session(request: Request) -> dict:
        return await guest_create_session(_store(request))

    @app.get("/api/guest/thread")
    async def list_guest_thread(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            messages = await guest_thread(
                _store(request),
                token=_guest_token(authorization),
            )
        except InvalidGuestToken:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"messages": messages}

    @app.post("/api/guest/thread/catalog")
    async def save_guest_catalog_turn(
        request: Request,
        body: GuestCatalogTurnIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            await guest_save_catalog_turn(
                _store(request),
                token=_guest_token(authorization),
                question=body.question,
                text=body.text,
                place_id=body.place_id,
            )
        except InvalidGuestToken:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"ok": True}

    @app.post("/api/guest/thread/llm")
    async def send_guest_llm_turn(
        request: Request,
        body: GuestLlmTurnIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        model = request.app.state.mike_model or default_mike_model
        try:
            return await guest_send_llm(
                _store(request),
                model,
                token=_guest_token(authorization),
                text=body.text,
                client_ip=request.client.host if request.client else "unknown",
            )
        except InvalidGuestToken:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        except GuestMikeUnavailable:
            raise HTTPException(status_code=502, detail="mike unavailable") from None
        except GuestReplyInFlight:
            raise HTTPException(status_code=409, detail="reply in flight") from None
        except GuestRateLimited:
            raise HTTPException(status_code=429, detail="rate limited") from None

    async def service_guest(request, authorization):
        try:
            return await guest_id_for_token(_store(request), _guest_token(authorization))
        except InvalidGuestToken:
            raise HTTPException(status_code=401, detail="unauthorized") from None

    @app.post("/api/guest/partners/{partner_id}/offer")
    async def guest_offer(request: Request, partner_id: UUID, authorization: Optional[str] = Header(default=None)):
        guest_id = await service_guest(request, authorization)
        store = _store(request)
        user_id = await store.ensure_identity(GUEST_CHANNEL, guest_id, source="guest")
        try:
            return await offer_for_user(store, user_id=user_id, partner_id=partner_id,
                                        public_base=os.environ.get("PARTNER_OFFER_BASE_URL", ""))
        except KeyError:
            raise HTTPException(status_code=404, detail="partner unavailable") from None

    @app.post("/api/guest/property")
    async def guest_property(request: Request, body: GuestPropertyIn, authorization: Optional[str] = Header(default=None)):
        guest_id = await service_guest(request, authorization)
        try:
            enforce_rate_limit(guest_id=guest_id, client_ip=request.client.host if request.client else "unknown")
            await deliver_property_request(_store(request).pool, guest_id, body)
        except GuestRateLimited:
            raise HTTPException(status_code=429, detail="rate limited") from None
        except DeliveryUnavailable:
            raise HTTPException(status_code=503, detail="delivery unconfirmed") from None
        return {"sent": True}

    @app.post("/api/guest/lead")
    async def submit_guest_lead(
        request: Request,
        body: GuestLeadIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            await guest_submit_lead(
                _store(request),
                token=_guest_token(authorization),
                contact=body.contact,
                notify=request.app.state.notify_lead,
            )
        except InvalidGuestToken:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        except GuestLeadNotReady:
            raise HTTPException(status_code=409, detail="lead not ready") from None
        return {"ok": True}

    def _bot_token() -> str:
        return os.environ.get("TELEGRAM_BOT_TOKEN") or ""

    @app.get("/api/tma/messages")
    async def list_tma_messages(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            messages = await tma_history(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"messages": messages}

    @app.post("/api/tma/messages")
    async def create_tma_message(
        request: Request,
        body: TmaMessageIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        model = request.app.state.mike_model or default_mike_model
        try:
            replies = await tma_send(
                _store(request),
                model,
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                text=body.text,
                notify=request.app.state.notify_lead,
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        except MikeUnavailable:
            raise HTTPException(status_code=502, detail="mike unavailable") from None
        except ReplyInFlight:
            raise HTTPException(status_code=409, detail="reply in flight") from None
        return {"replies": replies}

    @app.post("/api/tma/openers")
    async def create_tma_opener(
        request: Request,
        body: TmaOpenerIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            messages = await tma_open_topic(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                kind=body.kind,
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"messages": messages}

    @app.post("/api/tma/session", status_code=204)
    async def open_tma_session(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> None:
        try:
            await tma_open_session(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None

    @app.post("/api/tma/partners/{partner_id}/offer")
    async def create_tma_partner_offer(
        request: Request,
        partner_id: UUID,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            return await tma_open_partner_offer(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                partner_id=partner_id,
                public_base=os.environ.get("PARTNER_OFFER_BASE_URL", ""),
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        except KeyError:
            raise HTTPException(status_code=404, detail="Партнёр не найден") from None

    @app.get("/api/tma/favourites")
    async def list_tma_favourites(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> list[dict]:
        store = _store(request)
        try:
            init_data = _tma_init_data(authorization)
            bot_token = _bot_token()
            saved = await tma_list_saved(store, init_data=init_data, bot_token=bot_token)
            places = {
                place.id: place
                for place in await tma_favourite_places(
                    store,
                    init_data=init_data,
                    bot_token=bot_token,
                )
            }
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        categories = {item.id: item for item in await store.list_place_categories()}
        partners = {item.id: item for item in await store.list_partners()}
        advertisers = {item.id: item for item in await store.list_advertisers()}
        types = {item.slug: item for item in await store.list_partner_types()}
        storage = request.app.state.storage
        payloads = []
        for kind, item_id in saved:
            if kind == "place":
                place = places.get(item_id)
                if place is None:
                    continue
                assets = await store.list_place_assets(place.id)
                cover = assets[0].path if assets else PLACEHOLDER_COVER
                photo_url = storage.public_url(cover) if storage is not None else cover
                category = categories[place.category_id]
                card = _catalog_card(
                    place,
                    category.label,
                    photo_url,
                    category_slug=category.slug,
                )
                card["kind"] = "place"
                payloads.append(card)
                continue
            if kind == "advertiser":
                advertiser = advertisers.get(item_id)
                if advertiser is None or not advertiser.is_active:
                    continue
                logo = advertiser.logo_path or ""
                payloads.append(
                    {
                        "kind": "advertiser",
                        "id": str(advertiser.id),
                        "name": advertiser.name,
                        "blurb": advertiser.blurb or "",
                        "logo_url": (
                            storage.public_url(logo) if logo and storage is not None else ""
                        ),
                        "contacts": contact_links(advertiser),
                    }
                )
                continue
            partner = partners.get(item_id)
            if partner is None or not partner.is_active:
                continue
            logo = partner.logo_path or ""
            logo_url = storage.public_url(logo) if logo and storage is not None else logo
            payloads.append(
                {
                    "kind": "partner",
                    "id": str(partner.id),
                    "name": partner.name,
                    "type_label": _type_label(types[partner.type].topic_label),
                    "blurb": partner.blurb or "",
                    "logo_url": logo_url,
                }
            )
        return payloads

    @app.put("/api/tma/favourites/advertisers/{advertiser_id}")
    async def set_tma_advertiser_favourite(
        request: Request,
        advertiser_id: UUID,
        body: FavouriteIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            saved = await tma_save_advertiser(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                advertiser_id=advertiser_id,
                saved=body.saved,
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"saved": saved}

    @app.put("/api/tma/favourites/partners/{partner_id}")
    async def set_tma_partner_favourite(
        request: Request,
        partner_id: UUID,
        body: FavouriteIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            saved = await tma_save_partner(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                partner_id=partner_id,
                saved=body.saved,
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"saved": saved}

    @app.put("/api/tma/favourites/{place_id}")
    async def set_tma_favourite(
        request: Request,
        place_id: UUID,
        body: FavouriteIn,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        try:
            saved = await tma_save_place(
                _store(request),
                init_data=_tma_init_data(authorization),
                bot_token=_bot_token(),
                place_id=place_id,
                saved=body.saved,
            )
        except InvalidInitData:
            raise HTTPException(status_code=401, detail="unauthorized") from None
        return {"saved": saved}

    app.include_router(map_router)
    app.include_router(broadcasts_router)
    app.include_router(partner_logos_router)
    app.include_router(place_photos_router)
    app.include_router(collection_photos_router)
    app.include_router(partner_dashboard_router)
    app.include_router(crm_router)
    return app
