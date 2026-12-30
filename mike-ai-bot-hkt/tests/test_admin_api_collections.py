from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import S3_ENV, requires_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _admin_jwt_secret(monkeypatch):
    monkeypatch.setenv("ADMIN_JWT_SECRET", "test-admin-jwt-secret-at-least-32-chars")


@asynccontextmanager
async def authed_client(store, storage=None):
    from admin_api.app import create_app

    await store.create_admin_user(email="admin@example.com", password="admin123")
    kwargs = {}
    if storage is not None:
        kwargs["storage"] = storage
    app = create_app(store=store, **kwargs)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": "admin123"},
        )
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield client


@requires_db
@pytest.mark.asyncio
async def test_admin_can_create_draft_collection_and_read_it_back(store):
    async with authed_client(store) as client:
        created = await client.post(
            "/api/collections",
            json={
                "title": "Лучшие пляжи Пхукета",
                "description": "Спокойные пляжи на день.",
            },
        )
        assert created.status_code == 201
        body = created.json()
        assert body["title"] == "Лучшие пляжи Пхукета"
        assert body["description"] == "Спокойные пляжи на день."
        assert body["status"] == "draft"
        assert body["is_featured"] is False
        assert body["interests"] == []
        assert body["place_ids"] == []
        assert isinstance(body["id"], str)

        fetched = await client.get(f"/api/collections/{body['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["id"] == body["id"]
        assert fetched.json()["status"] == "draft"
        assert fetched.json()["title"] == "Лучшие пляжи Пхукета"


@requires_db
@pytest.mark.asyncio
async def test_admin_collection_routes_require_authentication(store):
    from admin_api.app import create_app

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        created = await client.post("/api/collections", json={"title": "Черновик"})
        listed = await client.get("/api/collections")
    assert created.status_code == 401
    assert listed.status_code == 401


@requires_db
@pytest.mark.asyncio
async def test_public_catalog_hides_draft_collections(store):
    from admin_api.app import create_app

    async with authed_client(store) as client:
        created = await client.post(
            "/api/collections",
            json={"title": "Черновик пляжей", "description": "Ещё не опубликовано"},
        )
        assert created.status_code == 201
        collection_id = created.json()["id"]

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        listed = await public.get("/api/catalog/collections")
        detail = await public.get(f"/api/catalog/collections/{collection_id}")
    assert listed.status_code == 200
    assert listed.json() == []
    assert detail.status_code == 404


PROMTEP_MAPS = (
    "https://www.google.com/maps/place/Promthep+Cape/"
    "@7.7600,98.3000,17z/data=!4m6!3m5!1s0x0!8m2!3d7.7622!4d98.3055"
)
KATA_MAPS = (
    "https://www.google.com/maps/place/Kata/"
    "@7.8200,98.3000,17z/data=!4m6!3m5!1s0x0!8m2!3d7.8201!4d98.2980"
)


async def _create_place(client, name, maps_url):
    created = await client.post(
        "/api/places",
        json={"name": name, "category": "beach", "maps_url": maps_url},
    )
    assert created.status_code == 201
    return created.json()["id"]


@requires_db
@pytest.mark.asyncio
async def test_admin_can_attach_ordered_catalogue_places(store):
    async with authed_client(store) as client:
        first = await _create_place(client, "Мыс Промтеп", PROMTEP_MAPS)
        second = await _create_place(client, "Ката", KATA_MAPS)
        created = await client.post(
            "/api/collections",
            json={
                "title": "Закаты",
                "description": "Два вида.",
                "place_ids": [second, first],
            },
        )
        assert created.status_code == 201
        assert created.json()["place_ids"] == [second, first]

        fetched = await client.get(f"/api/collections/{created.json()['id']}")
        assert fetched.json()["place_ids"] == [second, first]


@requires_db
@pytest.mark.asyncio
async def test_duplicate_place_ids_are_rejected(store):
    async with authed_client(store) as client:
        place_id = await _create_place(client, "Мыс Промтеп", PROMTEP_MAPS)
        created = await client.post(
            "/api/collections",
            json={"title": "Дубли", "place_ids": [place_id, place_id]},
        )
        assert created.status_code == 400
        listed = await client.get("/api/collections")
        assert listed.json() == []


@requires_db
@pytest.mark.asyncio
async def test_unknown_place_ids_are_rejected(store):
    async with authed_client(store) as client:
        created = await client.post(
            "/api/collections",
            json={
                "title": "Нет места",
                "place_ids": ["71707bb7-adf3-4e74-a8ae-a55f7655dd01"],
            },
        )
        assert created.status_code == 400
        listed = await client.get("/api/collections")
        assert listed.json() == []


async def _publishable_collection(client):
    place_id = await _create_place(client, "Мыс Промтеп", PROMTEP_MAPS)
    uploaded = await client.post(
        "/api/collection-photos/uploads",
        files={"file": ("cover.jpg", JPEG, "image/jpeg")},
    )
    created = await client.post(
        "/api/collections",
        json={
            "title": "Закаты",
            "description": "Два вида.",
            "place_ids": [place_id],
            "cover_upload_token": uploaded.json()["upload_token"],
        },
    )
    assert created.status_code == 201
    return created.json()


@requires_db
@pytest.mark.asyncio
async def test_published_collection_appears_in_public_catalog(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        published = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "published"},
        )
        assert published.status_code == 200
        assert published.json()["status"] == "published"
        assert published.json()["id"] == draft["id"]

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        listed = await public.get("/api/catalog/collections")
        detail = await public.get(f"/api/catalog/collections/{draft['id']}")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [draft["id"]]
    assert listed.json()[0]["place_ids"] == draft["place_ids"]
    assert detail.status_code == 200
    assert detail.json()["place_ids"] == draft["place_ids"]
    assert "status" not in detail.json()
    assert "cover_path" not in detail.json()


@requires_db
@pytest.mark.asyncio
async def test_patch_omitted_fields_stay_and_empty_lists_clear(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        patched = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"title": "Новое имя"},
        )
        assert patched.status_code == 200
        assert patched.json()["title"] == "Новое имя"
        assert patched.json()["description"] == draft["description"]
        assert patched.json()["place_ids"] == draft["place_ids"]
        assert patched.json()["cover_url"] == draft["cover_url"]

        cleared = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"place_ids": [], "interests": []},
        )
        assert cleared.status_code == 200
        assert cleared.json()["place_ids"] == []
        assert cleared.json()["interests"] == []
        assert cleared.json()["title"] == "Новое имя"


@requires_db
@pytest.mark.asyncio
async def test_invalid_lifecycle_transition_returns_conflict(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        archived = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "archived"},
        )
        assert archived.status_code == 409
        fetched = await client.get(f"/api/collections/{draft['id']}")
        assert fetched.json()["status"] == "draft"


@requires_db
@pytest.mark.asyncio
async def test_unpublish_archive_and_restore_control_public_visibility(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        published = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "published", "is_featured": True},
        )
        assert published.status_code == 200

        unpublished = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "draft"},
        )
        assert unpublished.status_code == 200
        assert unpublished.json()["status"] == "draft"

        republished = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "published"},
        )
        assert republished.status_code == 200

        archived = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "archived"},
        )
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"
        assert archived.json()["is_featured"] is False

        restored = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "draft"},
        )
        assert restored.status_code == 200
        assert restored.json()["status"] == "draft"

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        listed = await public.get("/api/catalog/collections")
        detail = await public.get(f"/api/catalog/collections/{draft['id']}")
    assert listed.json() == []
    assert detail.status_code == 404


@requires_db
@pytest.mark.asyncio
async def test_only_draft_collections_can_be_deleted(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        published = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "published"},
        )
        assert published.status_code == 200
        blocked = await client.delete(f"/api/collections/{draft['id']}")
        assert blocked.status_code == 409

        unpublished = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "draft"},
        )
        assert unpublished.status_code == 200
        deleted = await client.delete(f"/api/collections/{draft['id']}")
        assert deleted.status_code == 204
        missing = await client.get(f"/api/collections/{draft['id']}")
        assert missing.status_code == 404


@requires_db
@pytest.mark.asyncio
async def test_public_collection_omits_inactive_places(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        first = await _create_place(client, "Мыс Промтеп", PROMTEP_MAPS)
        second = await _create_place(client, "Ката", KATA_MAPS)
        uploaded = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("cover.jpg", JPEG, "image/jpeg")},
        )
        created = await client.post(
            "/api/collections",
            json={
                "title": "Два места",
                "description": "Одно скроют",
                "place_ids": [first, second],
                "cover_upload_token": uploaded.json()["upload_token"],
            },
        )
        published = await client.patch(
            f"/api/collections/{created.json()['id']}",
            json={"status": "published"},
        )
        assert published.status_code == 200
        hidden = await client.patch(
            f"/api/places/{second}",
            json={
                "name": "Ката",
                "category": "beach",
                "maps_url": KATA_MAPS,
                "is_active": False,
            },
        )
        assert hidden.status_code == 200
        admin_view = await client.get(f"/api/collections/{created.json()['id']}")
        assert admin_view.json()["place_ids"] == [first, second]

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        detail = await public.get(f"/api/catalog/collections/{created.json()['id']}")
    assert detail.status_code == 200
    assert detail.json()["place_ids"] == [first]
    assert detail.json()["place_count"] == 1


@requires_db
@pytest.mark.asyncio
async def test_published_collection_without_visible_places_is_hidden(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        published = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"status": "published"},
        )
        assert published.status_code == 200
        hidden = await client.patch(
            f"/api/places/{draft['place_ids'][0]}",
            json={
                "name": "Мыс Промтеп",
                "category": "beach",
                "maps_url": PROMTEP_MAPS,
                "is_active": False,
            },
        )
        assert hidden.status_code == 200
        admin_view = await client.get(f"/api/collections/{draft['id']}")
        assert admin_view.status_code == 200
        assert admin_view.json()["place_ids"] == draft["place_ids"]

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        listed = await public.get("/api/catalog/collections")
        detail = await public.get(f"/api/catalog/collections/{draft['id']}")
    assert listed.json() == []
    assert detail.status_code == 404


@requires_db
@pytest.mark.asyncio
async def test_public_collection_omits_places_of_inactive_owners(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        partner = await client.post(
            "/api/partners",
            json={
                "name": "Закрытый партнёр",
                "type": "money_exchange",
                "referral_url": "https://example.com/closed",
                "is_active": False,
            },
        )
        advertiser = await client.post(
            "/api/advertisers",
            json={"name": "Закрытый рекламодатель", "is_active": False},
        )
        visible = await _create_place(client, "Мыс Промтеп", PROMTEP_MAPS)
        partner_place = await client.post(
            "/api/places",
            json={
                "name": "Касса",
                "category": "shop",
                "maps_url": KATA_MAPS,
                "partner_id": partner.json()["id"],
            },
        )
        advertiser_place = await client.post(
            "/api/places",
            json={
                "name": "Офис",
                "category": "shop",
                "maps_url": KATA_MAPS.replace("Kata", "Office"),
                "advertiser_id": advertiser.json()["id"],
            },
        )
        uploaded = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("cover.jpg", JPEG, "image/jpeg")},
        )
        created = await client.post(
            "/api/collections",
            json={
                "title": "С владельцами",
                "description": "Часть скрыта",
                "place_ids": [
                    visible,
                    partner_place.json()["id"],
                    advertiser_place.json()["id"],
                ],
                "cover_upload_token": uploaded.json()["upload_token"],
            },
        )
        published = await client.patch(
            f"/api/collections/{created.json()['id']}",
            json={"status": "published"},
        )
        assert published.status_code == 200

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        detail = await public.get(f"/api/catalog/collections/{created.json()['id']}")
    assert detail.status_code == 200
    assert detail.json()["place_ids"] == [visible]


@requires_db
@pytest.mark.asyncio
async def test_place_photo_token_cannot_attach_collection_cover(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        uploaded = await client.post(
            "/api/place-photos/uploads",
            files={"file": ("cover.jpg", JPEG, "image/jpeg")},
        )
        created = await client.post(
            "/api/collections",
            json={
                "title": "Чужой токен",
                "cover_upload_token": uploaded.json()["upload_token"],
            },
        )
        assert created.status_code == 400


@requires_db
@pytest.mark.asyncio
async def test_replacing_cover_updates_public_url(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        draft = await _publishable_collection(client)
        replacement = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("new.png", PNG, "image/png")},
        )
        updated = await client.patch(
            f"/api/collections/{draft['id']}",
            json={"cover_upload_token": replacement.json()["upload_token"]},
        )
        assert updated.status_code == 200
        assert updated.json()["cover_url"] != draft["cover_url"]
        assert updated.json()["cover_url"].startswith(
            S3_ENV["S3_PUBLIC_BASE_URL"] + "/collections/"
        )


@requires_db
@pytest.mark.asyncio
async def test_public_collections_are_ordered_by_sort_order_then_id(store, asset_storage):
    from admin_api.app import create_app

    async with authed_client(store, asset_storage) as client:
        first = await _publishable_collection(client)
        second_place = await _create_place(client, "Ката", KATA_MAPS)
        uploaded = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("cover.jpg", JPEG, "image/jpeg")},
        )
        second = await client.post(
            "/api/collections",
            json={
                "title": "Вторая",
                "description": "Позже",
                "place_ids": [second_place],
                "cover_upload_token": uploaded.json()["upload_token"],
                "sort_order": 1,
            },
        )
        await client.patch(
            f"/api/collections/{first['id']}",
            json={"status": "published", "sort_order": 5},
        )
        await client.patch(
            f"/api/collections/{second.json()['id']}",
            json={"status": "published"},
        )

    app = create_app(store=store, storage=asset_storage)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as public:
        listed = await public.get("/api/catalog/collections")
    assert [item["title"] for item in listed.json()] == ["Вторая", "Закаты"]


@requires_db
@pytest.mark.asyncio
async def test_admin_can_upload_collection_cover(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        uploaded = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("cover.png", PNG, "image/png")},
        )
        assert uploaded.status_code == 201
        body = uploaded.json()
        assert isinstance(body["upload_token"], str)
        assert body["preview_url"].startswith(S3_ENV["S3_PUBLIC_BASE_URL"])


@requires_db
@pytest.mark.asyncio
async def test_creating_collection_with_cover_token_sets_cover_url(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        uploaded = await client.post(
            "/api/collection-photos/uploads",
            files={"file": ("cover.jpg", JPEG, "image/jpeg")},
        )
        created = await client.post(
            "/api/collections",
            json={
                "title": "С обложкой",
                "description": "Черновик",
                "cover_upload_token": uploaded.json()["upload_token"],
            },
        )
        assert created.status_code == 201
        cover_url = created.json()["cover_url"]
        assert cover_url.startswith(S3_ENV["S3_PUBLIC_BASE_URL"] + "/collections/")
        fetched = await client.get(f"/api/collections/{created.json()['id']}")
        assert fetched.json()["cover_url"] == cover_url


@requires_db
@pytest.mark.asyncio
async def test_publishing_incomplete_collection_is_rejected(store, asset_storage):
    async with authed_client(store, asset_storage) as client:
        created = await client.post(
            "/api/collections",
            json={"title": "", "description": "", "status": "published"},
        )
        assert created.status_code == 400
        listed = await client.get("/api/collections")
        assert listed.json() == []
