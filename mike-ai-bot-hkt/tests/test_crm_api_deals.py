from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import requires_db


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _admin_jwt_secret(monkeypatch):
    monkeypatch.setenv("ADMIN_JWT_SECRET", "test-admin-jwt-secret-at-least-32-chars")


async def _login(client: AsyncClient, email: str, password: str = "secret") -> str:
    response = await client.post(
        "/api/crm/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@requires_db
@pytest.mark.asyncio
async def test_manager_sees_only_their_own_deal(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="boris@example.com", password="secret", role="manager")

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = _auth(await _login(client, "anna@example.com"))
        created = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Credo Tour", "contact_name": "Nina"},
        )
        assert created.status_code == 201
        annas = await client.get("/api/crm/deals", headers=anna)
        boris = _auth(await _login(client, "boris@example.com"))
        boriss = await client.get("/api/crm/deals", headers=boris)

    deal = created.json()
    assert deal["company_name"] == "Credo Tour"
    assert deal["contact_name"] == "Nina"
    assert deal["stage"] == "Новый лид"
    assert deal["owner_email"] == "anna@example.com"
    assert annas.status_code == 200
    assert annas.json() == [deal]
    assert boriss.status_code == 200
    assert boriss.json() == []


@requires_db
@pytest.mark.asyncio
async def test_admin_sees_every_deal_and_can_reassign_it(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="boris@example.com", password="secret", role="manager")
    await store.create_crm_user(email="lead@example.com", password="secret", role="admin")

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = _auth(await _login(client, "anna@example.com"))
        created = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Credo Tour", "contact_name": "Nina"},
        )
        deal_id = created.json()["id"]
        refused = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={"owner_email": "boris@example.com"},
        )
        admin = _auth(await _login(client, "lead@example.com"))
        board = await client.get("/api/crm/deals", headers=admin)
        moved = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=admin,
            json={"owner_email": "boris@example.com"},
        )
        annas = await client.get("/api/crm/deals", headers=anna)
        boris = _auth(await _login(client, "boris@example.com"))
        boriss = await client.get("/api/crm/deals", headers=boris)

    assert refused.status_code == 403
    assert created.json()["owner_email"] == "anna@example.com"
    assert board.status_code == 200
    assert [item["id"] for item in board.json()] == [deal_id]
    assert moved.status_code == 200
    assert moved.json()["owner_email"] == "boris@example.com"
    assert annas.json() == []
    assert boriss.json()[0]["owner_email"] == "boris@example.com"


@requires_db
@pytest.mark.asyncio
async def test_paid_stage_copies_the_list_price_and_rejects_an_incomplete_sale(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="lead@example.com", password="secret", role="admin")

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = _auth(await _login(client, "anna@example.com"))
        admin = _auth(await _login(client, "lead@example.com"))
        created = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Credo Tour", "contact_name": "Nina"},
        )
        deal_id = created.json()["id"]
        bare = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={"stage": "Оплачено"},
        )
        packages = await client.get("/api/crm/packages", headers=admin)
        basic = next(item for item in packages.json() if item["name"] == "Basic")
        priced = await client.patch(
            f"/api/crm/packages/{basic['id']}",
            headers=admin,
            json={"regular_price": 10000},
        )
        backwards = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={
                "stage": "Оплачено",
                "package_id": basic["id"],
                "start_date": "2027-10-01",
                "end_date": "2026-10-01",
                "final_price": 8000,
            },
        )
        paid = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={
                "stage": "Оплачено",
                "package_id": basic["id"],
                "start_date": "2026-10-01",
                "end_date": "2027-10-01",
                "final_price": 8000,
            },
        )

    assert bare.status_code == 400
    assert packages.status_code == 200
    assert priced.status_code == 200
    assert priced.json()["regular_price"] == 10000
    assert backwards.status_code == 400
    assert paid.status_code == 200
    body = paid.json()
    assert body["stage"] == "Оплачено"
    assert body["payment_status"] == "paid"
    assert body["currency"] == "THB"
    assert body["regular_price"] == 10000
    assert body["discount"] == 2000
    assert body["final_price"] == 8000
    assert body["start_date"] == "2026-10-01"
    assert body["end_date"] == "2027-10-01"


async def _pay(client: AsyncClient, token: str, deal_id: str, package_id: str) -> None:
    paid = await client.patch(
        f"/api/crm/deals/{deal_id}",
        headers=_auth(token),
        json={
            "stage": "Оплачено",
            "package_id": package_id,
            "start_date": "2026-10-01",
            "end_date": "2027-10-01",
            "final_price": 8000,
        },
    )
    assert paid.status_code == 200


@requires_db
@pytest.mark.asyncio
async def test_paid_deal_creates_one_hidden_advertiser_and_goes_live_later(store):
    from admin_api.app import create_app
    from admin_api.tokens import create_access_token

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="lead@example.com", password="secret", role="admin")
    operator = await store.create_admin_user(email="ops@example.com", password="admin123")

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = await _login(client, "anna@example.com")
        admin = await _login(client, "lead@example.com")
        packages = await client.get("/api/crm/packages", headers=_auth(admin))
        basic = next(item for item in packages.json() if item["name"] == "Basic")
        await client.patch(
            f"/api/crm/packages/{basic['id']}",
            headers=_auth(admin),
            json={"regular_price": 10000},
        )
        created = await client.post(
            "/api/crm/deals",
            headers=_auth(anna),
            json={
                "company_name": "Credo Tour",
                "description": "Туры по Пхукету",
                "site": "https://credo.example",
                "contact_name": "Nina",
                "phone": "+66812345678",
                "whatsapp": "+66812345678",
                "telegram": "@credo",
            },
        )
        deal_id = created.json()["id"]
        await _pay(client, anna, deal_id, basic["id"])
        made = await client.post(f"/api/crm/deals/{deal_id}/advertiser", headers=_auth(anna))
        again = await client.post(f"/api/crm/deals/{deal_id}/advertiser", headers=_auth(anna))
        other = await client.post(
            "/api/crm/deals",
            headers=_auth(anna),
            json={"company_name": "Other Co", "contact_name": "Ole"},
        )
        await _pay(client, anna, other.json()["id"], basic["id"])
        too_soon = await client.patch(
            f"/api/crm/deals/{other.json()['id']}",
            headers=_auth(anna),
            json={"stage": "Активный рекламодатель"},
        )
        live = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=_auth(anna),
            json={"stage": "Активный рекламодатель"},
        )
        ops = create_access_token(admin_id=operator.id, email=operator.email)
        catalog = await client.get(
            "/api/advertisers",
            headers={"Authorization": f"Bearer {ops}"},
        )

    assert made.status_code == 201
    assert made.json()["is_active"] is False
    assert again.status_code == 409
    assert too_soon.status_code == 400
    assert live.status_code == 200
    assert live.json()["stage"] == "Активный рекламодатель"
    credo = next(item for item in catalog.json() if item["name"] == "Credo Tour")
    assert credo["is_active"] is True
    assert credo["blurb"] == "Туры по Пхукету"
    assert credo["site"] == "https://credo.example"
    assert credo["phone"] == "+66812345678"
    assert credo["whatsapp"] == "+66812345678"
    assert credo["telegram"] == "@credo"


@requires_db
@pytest.mark.asyncio
async def test_refusal_needs_a_reason_and_contact_later_needs_a_task(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = _auth(await _login(client, "anna@example.com"))
        created = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Credo Tour", "contact_name": "Nina"},
        )
        deal_id = created.json()["id"]
        missing = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={"stage": "Отказ / Неактуально"},
        )
        bogus = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={"stage": "Отказ / Неактуально", "loss_reason": "Связаться позже"},
        )
        refused = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=anna,
            json={"stage": "Отказ / Неактуально", "loss_reason": "Дорого"},
        )
        other = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Later Co", "contact_name": "Ole"},
        )
        other_id = other.json()["id"]
        no_task = await client.patch(
            f"/api/crm/deals/{other_id}",
            headers=anna,
            json={"stage": "Связаться позже"},
        )
        task = await client.post(
            f"/api/crm/deals/{other_id}/tasks",
            headers=anna,
            json={"title": "Позвонить", "due_at": "2026-10-07T14:00:00+07:00"},
        )
        later = await client.patch(
            f"/api/crm/deals/{other_id}",
            headers=anna,
            json={"stage": "Связаться позже"},
        )

    assert missing.status_code == 400
    assert bogus.status_code == 400
    assert refused.status_code == 200
    assert refused.json()["stage"] == "Отказ / Неактуально"
    assert refused.json()["loss_reason"] == "Дорого"
    assert no_task.status_code == 400
    assert task.status_code == 201
    assert later.status_code == 200
    assert later.json()["stage"] == "Связаться позже"


def _renewal(tasks: list[dict]) -> dict:
    return next(task for task in tasks if task["kind"] == "renewal")


@requires_db
@pytest.mark.asyncio
async def test_renewal_task_follows_the_end_date_and_is_cancelled_on_refusal(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="lead@example.com", password="secret", role="admin")
    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = await _login(client, "anna@example.com")
        admin = await _login(client, "lead@example.com")
        packages = await client.get("/api/crm/packages", headers=_auth(admin))
        basic = next(item for item in packages.json() if item["name"] == "Basic")
        await client.patch(
            f"/api/crm/packages/{basic['id']}",
            headers=_auth(admin),
            json={"regular_price": 10000},
        )
        created = await client.post(
            "/api/crm/deals",
            headers=_auth(anna),
            json={"company_name": "Credo Tour", "contact_name": "Nina"},
        )
        deal_id = created.json()["id"]
        await _pay(client, anna, deal_id, basic["id"])
        first = await client.get(f"/api/crm/deals/{deal_id}/tasks", headers=_auth(anna))
        moved = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=_auth(anna),
            json={
                "stage": "Оплачено",
                "package_id": basic["id"],
                "start_date": "2026-10-01",
                "end_date": "2027-11-15",
                "final_price": 8000,
            },
        )
        second = await client.get(f"/api/crm/deals/{deal_id}/tasks", headers=_auth(anna))
        refused = await client.patch(
            f"/api/crm/deals/{deal_id}",
            headers=_auth(anna),
            json={"stage": "Отказ / Неактуально", "loss_reason": "Дорого"},
        )
        after = await client.get(f"/api/crm/deals/{deal_id}/tasks", headers=_auth(anna))

    assert moved.status_code == 200
    assert refused.status_code == 200
    assert _renewal(first.json())["due_at"].startswith("2027-09-01")
    assert _renewal(second.json())["due_at"].startswith("2027-10-16")
    assert [task for task in after.json() if task["kind"] == "renewal"] == []


@requires_db
@pytest.mark.asyncio
async def test_dashboard_counts_this_month_in_bangkok_for_the_deals_you_can_see(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="manager")
    await store.create_crm_user(email="boris@example.com", password="secret", role="manager")
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        anna = _auth(await _login(client, "anna@example.com"))
        boris = _auth(await _login(client, "boris@example.com"))
        packages = await client.get("/api/crm/packages", headers=anna)
        basic = next(item for item in packages.json() if item["name"] == "Basic")
        await client.patch(
            f"/api/crm/packages/{basic['id']}",
            headers=anna,
            json={"regular_price": 10000},
        )
        proposal = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Open Co", "contact_name": "Oleg"},
        )
        await client.patch(
            f"/api/crm/deals/{proposal.json()['id']}",
            headers=anna,
            json={"stage": "Отправлено предложение", "potential_amount": 5000},
        )
        sale = await client.post(
            "/api/crm/deals",
            headers=anna,
            json={"company_name": "Paid Co", "contact_name": "Pavel"},
        )
        end = today + timedelta(days=20)
        paid = await client.patch(
            f"/api/crm/deals/{sale.json()['id']}",
            headers=anna,
            json={
                "stage": "Оплачено",
                "package_id": basic["id"],
                "start_date": today.isoformat(),
                "end_date": end.isoformat(),
                "final_price": 8000,
            },
        )
        made = await client.post(
            f"/api/crm/deals/{sale.json()['id']}/advertiser",
            headers=anna,
        )
        live = await client.patch(
            f"/api/crm/deals/{sale.json()['id']}",
            headers=anna,
            json={"stage": "Активный рекламодатель"},
        )
        own = await client.get("/api/crm/dashboard", headers=anna)
        other = await client.get("/api/crm/dashboard", headers=boris)

    assert paid.status_code == 200
    assert made.status_code == 201
    assert live.status_code == 200
    assert own.status_code == 200
    assert own.json() == {
        "new_leads": 2,
        "in_progress": 1,
        "proposals": 1,
        "sales": 1,
        "revenue": 8000,
        "average_check": 8000,
        "conversion": 0.5,
        "active_advertisers": 1,
        "potential": 5000,
        "expected_renewals": 1,
    }
    assert other.json()["new_leads"] == 0
    assert other.json()["sales"] == 0


@requires_db
@pytest.mark.asyncio
async def test_admin_can_create_a_tariff_and_a_duplicate_name_is_rejected(store):
    from admin_api.app import create_app

    await store.create_crm_user(email="anna@example.com", password="secret", role="admin")
    await store.create_crm_user(email="boris@example.com", password="secret", role="manager")

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        admin = _auth(await _login(client, "anna@example.com"))
        manager = _auth(await _login(client, "boris@example.com"))
        forbidden = await client.post(
            "/api/crm/packages",
            headers=manager,
            json={"name": "Season", "regular_price": 15000},
        )
        created = await client.post(
            "/api/crm/packages",
            headers=admin,
            json={"name": "  Season  ", "regular_price": 15000},
        )
        listed = await client.get("/api/crm/packages", headers=admin)
        duplicate = await client.post(
            "/api/crm/packages",
            headers=admin,
            json={"name": "Season"},
        )
        blank = await client.post(
            "/api/crm/packages",
            headers=admin,
            json={"name": "   "},
        )

    assert forbidden.status_code == 403
    assert created.status_code == 201
    assert created.json()["name"] == "Season"
    assert created.json()["regular_price"] == 15000
    assert any(item["name"] == "Season" for item in listed.json())
    assert duplicate.status_code == 409
    assert blank.status_code == 400
