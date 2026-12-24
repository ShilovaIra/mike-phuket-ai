from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import requires_db


@asynccontextmanager
async def guest_client(store, model=None, notify=None):
    from admin_api.app import create_app
    from guest_chat import reset_rate_limits

    reset_rate_limits()
    app = create_app(store=store, mike_model=model, notify_lead=notify)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def guest_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@requires_db
@pytest.mark.asyncio
async def test_new_guest_session_reads_an_empty_thread(store):
    async with guest_client(store) as client:
        created = await client.post("/api/guest/session")

        assert created.status_code == 200
        body = created.json()
        assert body["guest_id"]
        assert body["token"]

        thread = await client.get("/api/guest/thread", headers=guest_headers(body["token"]))

    assert thread.status_code == 200
    assert thread.json()["messages"] == []


@requires_db
@pytest.mark.asyncio
async def test_missing_or_bad_guest_token_is_rejected(store):
    async with guest_client(store) as client:
        created = await client.post("/api/guest/session")
        token = created.json()["token"]

        missing = await client.get("/api/guest/thread")
        bad = await client.get("/api/guest/thread", headers=guest_headers("not-a-guest-token"))
        good = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert missing.status_code == 401
    assert bad.status_code == 401
    assert good.status_code == 200
    assert good.json()["messages"] == []


@requires_db
@pytest.mark.asyncio
async def test_catalog_turn_is_saved_and_read_back(store):
    async with guest_client(store) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        saved = await client.post(
            "/api/guest/thread/catalog",
            headers=guest_headers(token),
            json={
                "question": "Какой пляж выбрать?",
                "text": "Небольшая бухта к югу от Каты.",
                "place_id": "kata",
            },
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert saved.status_code == 200
    assert thread.status_code == 200
    assert thread.json()["messages"] == [
        {
            "role": "user",
            "content": "Какой пляж выбрать?",
            "kind": "catalog",
        },
        {
            "role": "assistant",
            "content": "Небольшая бухта к югу от Каты.",
            "kind": "catalog",
            "place_id": "kata",
        },
    ]


@requires_db
@pytest.mark.asyncio
async def test_llm_question_returns_reply_and_stores_both_sides(store):
    async def model(_messages):
        return "Для заката лучше мыс Промтеп."

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Куда поехать вечером без пляжа?"},
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert sent.status_code == 200
    body = sent.json()
    assert body["replies"] == ["Для заката лучше мыс Промтеп."]
    assert body["places"] == []
    assert body["lead_ready"] is False
    assert thread.json()["messages"] == [
        {
            "role": "user",
            "content": "Куда поехать вечером без пляжа?",
            "kind": "llm",
        },
        {
            "role": "assistant",
            "content": "Для заката лучше мыс Промтеп.",
            "kind": "llm",
        },
    ]


KATA_MAPS = "https://www.google.com/maps/search/?api=1&query=Kata+Beach+Phuket"
KARON_MAPS = "https://www.google.com/maps/search/?api=1&query=Karon+Beach+Phuket"


@requires_db
@pytest.mark.asyncio
async def test_maps_links_come_back_as_separate_messages_without_the_raw_url(store):
    async def model(_messages):
        return (
            "Kata Beach, пляж для утреннего отдыха и кофе\n"
            f"{KATA_MAPS}\n\n"
            "Karon Beach, второй популярный пляж\n"
            f"{KARON_MAPS}"
        )

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Какие пляжи выбрать утром?"},
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert sent.status_code == 200
    body = sent.json()
    assert body["replies"] == [
        "Kata Beach, пляж для утреннего отдыха и кофе",
        "Karon Beach, второй популярный пляж",
    ]
    assert body["maps_urls"] == [KATA_MAPS, KARON_MAPS]
    assistant = [message for message in thread.json()["messages"] if message["role"] == "assistant"]
    assert [message["content"] for message in assistant] == body["replies"]
    assert [message["maps_url"] for message in assistant] == [KATA_MAPS, KARON_MAPS]
    assert KATA_MAPS not in "".join(body["replies"])
    assert KARON_MAPS not in "".join(body["replies"])


@requires_db
@pytest.mark.asyncio
async def test_an_opening_line_without_a_maps_link_stays_its_own_message(store):
    async def model(_messages):
        return (
            "Утром можно выбрать один из этих пляжей.\n\n"
            "Kata Beach, пляж для утреннего отдыха и кофе\n"
            f"{KATA_MAPS}\n\n"
            "Karon Beach, второй популярный пляж\n"
            f"{KARON_MAPS}"
        )

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Какие пляжи выбрать утром?"},
        )

    assert sent.status_code == 200
    body = sent.json()
    assert body["replies"] == [
        "Утром можно выбрать один из этих пляжей.",
        "Kata Beach, пляж для утреннего отдыха и кофе",
        "Karon Beach, второй популярный пляж",
    ]
    assert body["maps_urls"] == [None, KATA_MAPS, KARON_MAPS]


@requires_db
@pytest.mark.asyncio
async def test_a_non_maps_link_stays_in_the_message_text(store):
    partner = "https://example.com/kata-cafe"

    async def model(_messages):
        return (
            "Kata Beach, пляж для утреннего отдыха и кофе\n"
            f"{partner}\n"
            f"{KATA_MAPS}\n\n"
            "Karon Beach, второй популярный пляж\n"
            f"{KARON_MAPS}"
        )

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Какие пляжи выбрать утром?"},
        )

    assert sent.status_code == 200
    body = sent.json()
    assert partner in body["replies"][0]
    assert KATA_MAPS not in body["replies"][0]
    assert body["maps_urls"] == [KATA_MAPS, KARON_MAPS]


@requires_db
@pytest.mark.asyncio
async def test_a_maps_url_alone_keeps_the_link_and_drops_the_text(store):
    async def model(_messages):
        return KATA_MAPS

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Дай ссылку на Кату"},
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert sent.status_code == 200
    body = sent.json()
    assert body["replies"] == [""]
    assert body["maps_urls"] == [KATA_MAPS]
    assistant = [message for message in thread.json()["messages"] if message["role"] == "assistant"]
    assert assistant == [
        {"role": "assistant", "content": "", "kind": "llm", "maps_url": KATA_MAPS}
    ]


@requires_db
@pytest.mark.asyncio
async def test_one_maps_link_keeps_the_opening_line_separate(store):
    async def model(_messages):
        return (
            "Вот место на утро.\n\n"
            "Kata Beach, пляж для утреннего отдыха и кофе\n"
            f"{KATA_MAPS}"
        )

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Куда утром?"},
        )

    assert sent.status_code == 200
    body = sent.json()
    assert body["replies"] == [
        "Вот место на утро.",
        "Kata Beach, пляж для утреннего отдыха и кофе",
    ]
    assert body["maps_urls"] == [None, KATA_MAPS]


@requires_db
@pytest.mark.asyncio
async def test_model_failure_saves_nothing(store):
    async def model(_messages):
        raise RuntimeError("openai down")

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        failed = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Где поесть?"},
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert failed.status_code == 502
    assert thread.json()["messages"] == []


@requires_db
@pytest.mark.asyncio
async def test_second_llm_request_is_rejected_while_reply_is_in_flight(store):
    started = asyncio.Event()
    release = asyncio.Event()

    async def model(_messages):
        started.set()
        await release.wait()
        return "Первый ответ."

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        first = asyncio.create_task(
            client.post(
                "/api/guest/thread/llm",
                headers=guest_headers(token),
                json={"text": "Первый вопрос"},
            )
        )
        await started.wait()
        second = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Второй вопрос"},
        )
        release.set()
        first_response = await first
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert first_response.status_code == 200
    assert second.status_code == 409
    assert [message["content"] for message in thread.json()["messages"]] == [
        "Первый вопрос",
        "Первый ответ.",
    ]


@requires_db
@pytest.mark.asyncio
async def test_guest_session_limit_rejects_extra_llm_requests(store, monkeypatch):
    monkeypatch.setenv("GUEST_LLM_SESSION_LIMIT", "1")
    monkeypatch.setenv("GUEST_LLM_IP_LIMIT", "100")

    async def model(_messages):
        return "Ответ."

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        first = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Первый"},
        )
        second = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Второй"},
        )

    assert first.status_code == 200
    assert second.status_code == 429


@requires_db
@pytest.mark.asyncio
async def test_guest_ip_limit_rejects_extra_llm_requests(store, monkeypatch):
    monkeypatch.setenv("GUEST_LLM_SESSION_LIMIT", "100")
    monkeypatch.setenv("GUEST_LLM_IP_LIMIT", "1")

    async def model(_messages):
        return "Ответ."

    async with guest_client(store, model=model) as client:
        first_token = (await client.post("/api/guest/session")).json()["token"]
        second_token = (await client.post("/api/guest/session")).json()["token"]
        first = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(first_token),
            json={"text": "Первый гость"},
        )
        second = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(second_token),
            json={"text": "Второй гость"},
        )

    assert first.status_code == 200
    assert second.status_code == 429


@requires_db
@pytest.mark.asyncio
async def test_ready_lead_does_not_notify_admins_until_contact_is_submitted(store):
    notices = []

    async def model(_messages):
        return "Могу помочь с квартирой.\nЗАЯВКА_ГОТОВА"

    async def notify(text):
        notices.append(text)

    async with guest_client(store, model=model, notify=notify) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Хочу квартиру в Кате"},
        )

    assert sent.status_code == 200
    assert sent.json()["lead_ready"] is True
    assert sent.json()["replies"] == ["Могу помочь с квартирой."]
    assert notices == []


@requires_db
@pytest.mark.asyncio
async def test_submitting_contact_notifies_admins_with_dialogue_and_contact(store):
    notices = []

    async def model(_messages):
        return "Могу помочь с квартирой.\nЗАЯВКА_ГОТОВА"

    async def notify(text):
        notices.append(text)

    async with guest_client(store, model=model, notify=notify) as client:
        created = (await client.post("/api/guest/session")).json()
        token = created["token"]
        await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Хочу квартиру в Кате"},
        )
        submitted = await client.post(
            "/api/guest/lead",
            headers=guest_headers(token),
            json={"contact": "+66 81 234 5678"},
        )

    assert submitted.status_code == 200
    assert len(notices) == 1
    assert "Хочу квартиру в Кате" in notices[0]
    assert "Могу помочь с квартирой." in notices[0]
    assert "+66 81 234 5678" in notices[0]
    assert created["guest_id"] in notices[0]
    assert "ЗАЯВКА_ГОТОВА" not in notices[0]


@requires_db
@pytest.mark.asyncio
async def test_guest_thread_stays_separate_from_telegram_and_tma(store, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:test-bot-token")

    from tests.test_tma_chat import tma_headers

    await store.append_message("telegram", "42", role="user", content="Из бота")
    await store.append_message("tma", "42", role="user", content="Из мини-приложения")

    async def model(_messages):
        return "Ответ гостю."

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Вопрос гостя"},
        )
        guest_thread = await client.get("/api/guest/thread", headers=guest_headers(token))
        tma_thread = await client.get("/api/tma/messages", headers=tma_headers())

    guest_contents = [message["content"] for message in guest_thread.json()["messages"]]
    tma_contents = [message["content"] for message in tma_thread.json()["messages"]]
    assert guest_contents == ["Вопрос гостя", "Ответ гостю."]
    assert "Из бота" not in guest_contents
    assert "Из мини-приложения" not in guest_contents
    assert "Вопрос гостя" not in tma_contents
    assert "Ответ гостю." not in tma_contents
