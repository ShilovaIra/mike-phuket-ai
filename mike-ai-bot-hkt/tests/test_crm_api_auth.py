from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import requires_db


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _admin_jwt_secret(monkeypatch):
    monkeypatch.setenv("ADMIN_JWT_SECRET", "test-admin-jwt-secret-at-least-32-chars")


@requires_db
@pytest.mark.asyncio
async def test_crm_user_can_log_in_and_see_their_role(store):
    from admin_api.app import create_app

    await store.create_crm_user(
        email="manager@example.com",
        password="secret",
        role="manager",
    )

    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        login = await client.post(
            "/api/crm/login",
            json={"email": "manager@example.com", "password": "secret"},
        )
        assert login.status_code == 200
        body = login.json()
        assert body["token_type"] == "bearer"
        me = await client.get(
            "/api/crm/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )

    assert me.status_code == 200
    assert me.json() == {"email": "manager@example.com", "role": "manager"}


@requires_db
@pytest.mark.asyncio
async def test_operator_token_cannot_open_the_crm(store):
    from admin_api.app import create_app
    from admin_api.tokens import create_access_token

    admin = await store.create_admin_user(email="admin@example.com", password="admin123")
    token = create_access_token(admin_id=admin.id, email=admin.email)
    app = create_app(store=store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        me = await client.get(
            "/api/crm/me",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert me.status_code == 401
