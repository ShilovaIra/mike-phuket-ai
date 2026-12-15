from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import requires_db
from tests.test_tma_chat import BOT_TOKEN, tma_headers

PROMTEP_MAPS = (
    "https://www.google.com/maps/place/Promthep+Cape/"
    "@7.7600,98.3000,17z/data=!4m6!3m5!1s0x0!8m2!3d7.7622!4d98.3055"
)


@pytest.fixture(autouse=True)
def _admin_jwt_secret(monkeypatch):
    monkeypatch.setenv("ADMIN_JWT_SECRET", "test-admin-jwt-secret-at-least-32-chars")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)


@asynccontextmanager
async def authed_client(store):
    from admin_api.app import create_app

    await store.create_admin_user(email="admin@example.com", password="admin123")
    app = create_app(store=store)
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
async def test_named_advertiser_appears_in_the_catalog_without_contacts(store):
    async with authed_client(store) as client:
        created = await client.post("/api/advertisers", json={"name": "Sea Ads"})
        assert created.status_code == 201

        catalog = await client.get("/api/catalog/advertisers")

    assert catalog.status_code == 200
    assert catalog.json() == [
        {
            "id": created.json()["id"],
            "name": "Sea Ads",
            "blurb": "",
            "logo_url": "",
            "sort_order": 0,
            "contacts": [],
        }
    ]


@requires_db
@pytest.mark.asyncio
async def test_hiding_an_advertiser_removes_it_and_its_offices_from_the_catalog(store):
    async with authed_client(store) as client:
        created = await client.post("/api/advertisers", json={"name": "Sea Ads"})
        advertiser_id = created.json()["id"]
        office = await client.post(
            "/api/places",
            json={
                "name": "Офис Sea Ads",
                "category": "shop",
                "maps_url": PROMTEP_MAPS,
                "advertiser_id": advertiser_id,
            },
        )
        assert office.status_code == 201

        visible_names = [item["name"] for item in (await client.get("/api/catalog/advertisers")).json()]
        visible_places = [item["name"] for item in (await client.get("/api/catalog/places")).json()]
        assert visible_names == ["Sea Ads"]
        assert "Офис Sea Ads" in visible_places

        hidden = await client.patch(
            f"/api/advertisers/{advertiser_id}",
            json={"name": "Sea Ads", "is_active": False},
        )
        assert hidden.status_code == 200

        names = [item["name"] for item in (await client.get("/api/catalog/advertisers")).json()]
        places = [item["name"] for item in (await client.get("/api/catalog/places")).json()]

    assert names == []
    assert "Офис Sea Ads" not in places


@requires_db
@pytest.mark.asyncio
async def test_catalog_links_valid_contacts_and_keeps_invalid_ones_stored(store):
    async with authed_client(store) as client:
        created = await client.post(
            "/api/advertisers",
            json={
                "name": "Sea Ads",
                "whatsapp": "+66 81 234 5678",
                "telegram": "not a link",
                "site": "https://sea.example/promo",
                "phone": "call me",
            },
        )
        pier = await client.post(
            "/api/advertisers",
            json={
                "name": "Pier Ads",
                "telegram": "@pier_ads",
                "phone": "+7 999 123-45-67",
                "site": "pier.example",
            },
        )
        assert created.status_code == 201
        assert pier.status_code == 201
        sea_id = created.json()["id"]
        pier_id = pier.json()["id"]

        listed = await client.get("/api/advertisers")
        saved = {item["id"]: item for item in listed.json()}
        catalog = await client.get("/api/catalog/advertisers")

    assert saved[sea_id]["whatsapp"] == "+66 81 234 5678"
    assert saved[sea_id]["telegram"] == "not a link"
    assert saved[sea_id]["site"] == "https://sea.example/promo"
    assert saved[sea_id]["phone"] == "call me"
    assert saved[pier_id]["telegram"] == "@pier_ads"
    assert saved[pier_id]["phone"] == "+7 999 123-45-67"
    assert saved[pier_id]["site"] == "pier.example"
    assert catalog.json() == [
        {
            "id": pier_id,
            "name": "Pier Ads",
            "blurb": "",
            "logo_url": "",
            "sort_order": 0,
            "contacts": [
                {"kind": "telegram", "label": "Telegram", "url": "https://t.me/pier_ads"},
                {"kind": "phone", "label": "Позвонить", "url": "tel:+79991234567"},
            ],
        },
        {
            "id": sea_id,
            "name": "Sea Ads",
            "blurb": "",
            "logo_url": "",
            "sort_order": 0,
            "contacts": [
                {
                    "kind": "whatsapp",
                    "label": "WhatsApp",
                    "url": "https://wa.me/66812345678",
                },
                {
                    "kind": "site",
                    "label": "Сайт",
                    "url": "https://sea.example/promo",
                },
            ],
        },
    ]


@requires_db
@pytest.mark.asyncio
async def test_deleting_an_advertiser_drops_its_heart_and_keeps_the_office(store):
    async with authed_client(store) as client:
        created = await client.post("/api/advertisers", json={"name": "Sea Ads"})
        advertiser_id = created.json()["id"]
        office = await client.post(
            "/api/places",
            json={
                "name": "Офис Sea Ads",
                "category": "shop",
                "maps_url": PROMTEP_MAPS,
                "advertiser_id": advertiser_id,
            },
        )
        assert office.status_code == 201
        linked = next(
            item
            for item in (await client.get("/api/catalog/places")).json()
            if item["name"] == "Офис Sea Ads"
        )
        assert linked["advertiser"]["id"] == advertiser_id
        assert linked["partner"] is None

        saved = await client.put(
            f"/api/tma/favourites/advertisers/{advertiser_id}",
            headers=tma_headers(),
            json={"saved": True},
        )
        assert saved.status_code == 200
        before = await client.get("/api/tma/favourites", headers=tma_headers())
        assert before.json() == [
            {
                "kind": "advertiser",
                "id": advertiser_id,
                "name": "Sea Ads",
                "blurb": "",
                "logo_url": "",
                "contacts": [],
            }
        ]

        deleted = await client.delete(f"/api/advertisers/{advertiser_id}")
        assert deleted.status_code == 204

        places = await client.get("/api/catalog/places")
        advertisers = await client.get("/api/catalog/advertisers")
        hearts = await client.get("/api/tma/favourites", headers=tma_headers())

    office_card = next(item for item in places.json() if item["name"] == "Офис Sea Ads")
    assert office_card["advertiser"] is None
    assert office_card["partner"] is None
    assert advertisers.json() == []
    assert hearts.json() == []
