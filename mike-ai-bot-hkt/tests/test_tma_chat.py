from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from contextlib import asynccontextmanager
from urllib.parse import urlencode

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import requires_db

BOT_TOKEN = "123456:test-bot-token"
MAPS_URL = "https://www.google.com/maps/search/?api=1&query=Kata+Beach+Phuket"


@pytest.fixture(autouse=True)
def _tma_env(monkeypatch):
    monkeypatch.setenv("ADMIN_JWT_SECRET", "test-admin-jwt-secret-at-least-32-chars")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT_TOKEN)


def signed_init_data(*, token: str = BOT_TOKEN, user_id: int = 42) -> str:
    user = json.dumps(
        {"id": user_id, "first_name": "Анна", "username": "anna"},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    fields = {
        "auth_date": str(int(time.time())),
        "user": user,
    }
    data_check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def tma_headers(init_data: str | None = None) -> dict[str, str]:
    return {"Authorization": f"tma {init_data if init_data is not None else signed_init_data()}"}


@asynccontextmanager
async def tma_client(store, model, notify=None):
    from admin_api.app import create_app

    app = create_app(store=store, mike_model=model, notify_lead=notify)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@requires_db
@pytest.mark.asyncio
async def test_signed_user_reads_back_mikes_reply_without_the_lead_marker(store):
    async def model(_messages):
        return f"Пляж Ката. {MAPS_URL}\nЗАЯВКА_ГОТОВА"

    async with tma_client(store, model) as client:
        sent = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где пляж в Кате?"},
        )

        assert sent.status_code == 200
        replies = sent.json()["replies"]
        assert len(replies) == 1
        reply = replies[0]
        assert MAPS_URL in reply
        assert "ЗАЯВКА_ГОТОВА" not in reply

        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert history.status_code == 200
    assert history.json()["messages"] == [
        {"role": "user", "content": "Где пляж в Кате?"},
        {"role": "assistant", "content": reply},
    ]


@requires_db
@pytest.mark.asyncio
async def test_two_places_are_stored_and_returned_as_separate_replies(store):
    smile = "https://www.google.com/maps/search/?api=1&query=Smile+Bar+Phuket"

    async def model(_messages):
        return (
            "Вот ссылки:\n\n"
            f"Kata Beach:\n{MAPS_URL}\n\n"
            f"Smile Bar:\n{smile}"
        )

    async with tma_client(store, model) as client:
        sent = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где поесть и пляж?"},
        )
        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert sent.status_code == 200
    assert sent.json()["replies"] == [
        f"Kata Beach:\n{MAPS_URL}",
        f"Smile Bar:\n{smile}",
    ]
    assert history.json()["messages"] == [
        {"role": "user", "content": "Где поесть и пляж?"},
        {"role": "assistant", "content": f"Kata Beach:\n{MAPS_URL}"},
        {"role": "assistant", "content": f"Smile Bar:\n{smile}"},
    ]


@requires_db
@pytest.mark.asyncio
async def test_bad_or_missing_signature_is_rejected_and_stores_nothing(store):
    async def model(_messages):
        raise AssertionError("model should not run")

    forged = signed_init_data().replace("hash=", "hash=00", 1)

    async with tma_client(store, model) as client:
        forged_post = await client.post(
            "/api/tma/messages",
            headers={"Authorization": f"tma {forged}"},
            json={"text": "Привет"},
        )
        missing = await client.post(
            "/api/tma/messages",
            json={"text": "Привет"},
        )
        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert forged_post.status_code == 401
    assert missing.status_code == 401
    assert history.status_code == 200
    assert history.json()["messages"] == []


@requires_db
@pytest.mark.asyncio
async def test_tma_thread_does_not_include_the_telegram_bot_thread(store):
    await store.append_message("telegram", "42", role="user", content="Из бота")
    await store.append_message("telegram", "42", role="assistant", content="Ответ бота")

    async def model(_messages):
        return "Ответ мини-приложения"

    async with tma_client(store, model) as client:
        await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Из мини-приложения"},
        )
        history = await client.get("/api/tma/messages", headers=tma_headers())

    contents = [message["content"] for message in history.json()["messages"]]
    assert contents == ["Из мини-приложения", "Ответ мини-приложения"]


@requires_db
@pytest.mark.asyncio
async def test_model_failure_saves_nothing(store):
    async def model(_messages):
        raise RuntimeError("openai down")

    async with tma_client(store, model) as client:
        failed = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где поесть?"},
        )
        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert failed.status_code == 502
    assert history.json()["messages"] == []


@requires_db
@pytest.mark.asyncio
async def test_ready_lead_notifies_admins_and_hides_the_marker(store):
    notices = []

    async def model(_messages):
        return f"Заявка принята. {MAPS_URL}\nЗАЯВКА_ГОТОВА"

    async def notify(text):
        notices.append(text)

    await store.create_admin_user(email="admin@example.com", password="admin123")

    async with tma_client(store, model, notify=notify) as client:
        sent = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Хочу квартиру в Кате"},
        )
        login = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": "admin123"},
        )
        stats = await client.get(
            "/api/stats",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

    replies = sent.json()["replies"]
    assert len(replies) == 1
    reply = replies[0]
    assert "ЗАЯВКА_ГОТОВА" not in reply
    assert MAPS_URL in reply
    assert stats.json()["leads_all_time"] == 1
    assert len(notices) == 1
    assert "Хочу квартиру в Кате" in notices[0]
    assert "ЗАЯВКА_ГОТОВА" not in notices[0]
    assert "Анна" in notices[0]
    assert "Telegram ID: 42" in notices[0]


@requires_db
@pytest.mark.asyncio
async def test_second_send_while_a_reply_is_in_flight_is_refused(store):
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def model(_messages):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await release.wait()
        return "Готово"

    async with tma_client(store, model) as client:
        first = asyncio.create_task(
            client.post(
                "/api/tma/messages",
                headers=tma_headers(),
                json={"text": "первый"},
            )
        )
        await started.wait()
        second = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "второй"},
        )
        release.set()
        first_response = await first
        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert second.status_code == 409
    assert first_response.status_code == 200
    assert calls == 1
    assert [message["content"] for message in history.json()["messages"]] == [
        "первый",
        "Готово",
    ]


@requires_db
@pytest.mark.asyncio
async def test_mike_hears_the_same_system_prompt_as_the_bot(store):
    from bot import MIKE_PROMPT

    seen = []

    async def model(messages):
        seen.append(list(messages))
        return "Ок"

    async with tma_client(store, model) as client:
        await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Привет"},
        )

    prompt = seen[0][0]["content"]
    assert MIKE_PROMPT in prompt
    assert "Источник правды выбирает сервер" in prompt
    assert seen[0][-1] == {"role": "user", "content": "Привет"}


@requires_db
@pytest.mark.asyncio
async def test_free_chat_hears_a_partner_referral_and_prefers_it_over_google(store):
    partner = await store.create_partner(
        name="Reef Divers",
        type="excursions",
        referral_url="https://example.com/reef",
        blurb="Дайвинг у кораллов",
        is_active=True,
    )
    await store.add_knowledge_base_partner(partner.id)
    seen = []

    async def model(messages):
        seen.append(list(messages))
        return "Ок"

    async with tma_client(store, model) as client:
        sent = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где дайвинг?"},
        )

    assert sent.status_code == 200
    prompt = seen[0][0]["content"]
    assert "Reef Divers" in prompt
    assert "Экскурсии" in prompt
    assert "Дайвинг у кораллов" in prompt
    assert "https://example.com/reef" in prompt
    assert "Не ищи места в Google" in prompt


@requires_db
@pytest.mark.asyncio
async def test_free_chat_omits_an_unlisted_partner(store):
    partner = await store.create_partner(
        name="Hidden Divers",
        type="excursions",
        referral_url="https://example.com/hidden",
        blurb="",
        is_active=False,
    )
    await store.add_knowledge_base_partner(partner.id)
    seen = []

    async def model(messages):
        seen.append(list(messages))
        return "Ок"

    async with tma_client(store, model) as client:
        await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где дайвинг?"},
        )

    prompt = seen[0][0]["content"]
    assert "Hidden Divers" not in prompt
    assert "https://example.com/hidden" not in prompt


@requires_db
@pytest.mark.asyncio
async def test_free_chat_hides_an_active_place_when_its_partner_is_unlisted(store):
    partner = await store.create_partner(
        name="Hidden Divers",
        type="excursions",
        referral_url="https://example.com/hidden",
        blurb="",
        is_active=False,
    )
    category = next(
        item for item in await store.list_place_categories() if item.slug == "shop"
    )
    place = await store.create_place(
        name="Reef Divers Pier",
        category_id=category.id,
        google_place_id=None,
        latitude=7.7622,
        longitude=98.3055,
        partner_id=partner.id,
        maps_url="https://maps.example/reef",
        is_active=True,
    )
    await store.add_knowledge_base_place(place.id)
    seen = []

    async def model(messages):
        seen.append(list(messages))
        return "Ок"

    async with tma_client(store, model) as client:
        await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Где дайвинг?"},
        )

    prompt = seen[0][0]["content"]
    assert "Reef Divers Pier" not in prompt
    assert "https://maps.example/reef" not in prompt
    assert "https://example.com/hidden" not in prompt


@requires_db
@pytest.mark.asyncio
async def test_mike_can_search_places_when_the_key_is_set(store, monkeypatch):
    import bot

    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-places-key")
    previous = bot.places
    bot.places = None
    seen = []

    async def model(messages):
        seen.append(list(messages))
        return "Ок"

    try:
        async with tma_client(store, model) as client:
            await client.post(
                "/api/tma/messages",
                headers=tma_headers(),
                json={"text": "Где поесть?"},
            )
    finally:
        bot.places = previous

    assert "Можно вызвать find_places" in seen[0][0]["content"]


@requires_db
@pytest.mark.asyncio
async def test_topic_opener_is_saved_once_until_the_thread_moves_on(store):
    calls = 0

    async def model(_messages):
        nonlocal calls
        calls += 1
        return "Смотрю варианты"

    property_line = "Напишите сюда — помогу с арендой или покупкой жилья."
    other_line = "Напишите сюда, и я попробую помочь."

    async with tma_client(store, model) as client:
        opened = await client.post(
            "/api/tma/openers",
            headers=tma_headers(),
            json={"kind": "property"},
        )
        again = await client.post(
            "/api/tma/openers",
            headers=tma_headers(),
            json={"kind": "property"},
        )
        other = await client.post(
            "/api/tma/openers",
            headers=tma_headers(),
            json={"kind": "other"},
        )
        assert calls == 0
        sent = await client.post(
            "/api/tma/messages",
            headers=tma_headers(),
            json={"text": "Студия у пляжа"},
        )
        returned = await client.post(
            "/api/tma/openers",
            headers=tma_headers(),
            json={"kind": "property"},
        )

    assert opened.status_code == 200
    assert opened.json()["messages"] == [{"role": "assistant", "content": property_line}]
    assert again.json()["messages"] == opened.json()["messages"]
    assert [item["content"] for item in other.json()["messages"]] == [
        property_line,
        other_line,
    ]
    assert sent.status_code == 200
    assert [item["content"] for item in returned.json()["messages"]] == [
        property_line,
        other_line,
        "Студия у пляжа",
        "Смотрю варианты",
        property_line,
    ]


@requires_db
@pytest.mark.asyncio
async def test_topic_opener_rejects_a_bad_signature_and_an_unknown_kind(store):
    async def model(_messages):
        raise AssertionError("model should not run")

    forged = signed_init_data().replace("hash=", "hash=00", 1)
    async with tma_client(store, model) as client:
        rejected = await client.post(
            "/api/tma/openers",
            headers={"Authorization": f"tma {forged}"},
            json={"kind": "property"},
        )
        unknown = await client.post(
            "/api/tma/openers",
            headers=tma_headers(),
            json={"kind": "beaches"},
        )
        history = await client.get("/api/tma/messages", headers=tma_headers())

    assert rejected.status_code == 401
    assert unknown.status_code == 422
    assert history.json()["messages"] == []
