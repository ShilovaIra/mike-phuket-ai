from __future__ import annotations

import json

import pytest

from rag.query_analyzer import analyze_query
from tests.conftest import requires_db


def test_scope_examples_keep_semantic_intent_apart_from_keywords():
    job = analyze_query("Find me a job")
    cafe = analyze_query("Find a cafe where I can work remotely")
    restaurant = analyze_query("Recommend a restaurant near my hotel")
    apartment = analyze_query("Find me an apartment to rent")
    exchange = analyze_query("Where can I exchange money?")

    assert job.intent == "out_of_scope"
    assert job.requires_retrieval is False

    assert cafe.intent == "place_recommendation"
    assert cafe.category == "cafe"
    assert cafe.requires_retrieval is True
    assert "remote_work" in cafe.preferences

    assert restaurant.intent == "place_recommendation"
    assert restaurant.category == "restaurant"
    assert restaurant.requires_retrieval is True

    assert apartment.intent == "real_estate"
    assert apartment.requires_retrieval is False

    assert exchange.intent == "service_recommendation"
    assert exchange.category == "exchange"
    assert exchange.requires_retrieval is True


def test_unsupported_russian_requests_are_out_of_scope():
    assert analyze_query("Найди мне работу").intent == "out_of_scope"
    assert analyze_query("Хочу забронировать отель").intent == "out_of_scope"
    assert analyze_query("Хочу снять офис").intent == "out_of_scope"
    assert analyze_query("Хочу купить магазин").intent == "out_of_scope"
    assert analyze_query("Какая столица Франции?").intent == "out_of_scope"
    assert analyze_query("Посоветуй магазин сувениров").intent == "place_recommendation"
    assert analyze_query("Посоветуй ресторан рядом с моим отелем").category == "restaurant"
    assert analyze_query("Найди кафе, где можно поработать с ноутбуком").category == "cafe"


def test_explicit_topic_change_is_not_overridden_by_history():
    after_job = analyze_query(
        "Find a cafe where I can work remotely",
        [{"role": "user", "content": "Find me a job"}],
    )
    after_housing = analyze_query(
        "Find me a job",
        [{"role": "user", "content": "Find me an apartment to rent"}],
    )
    after_exchange = analyze_query(
        "Recommend a restaurant near my hotel",
        [{"role": "user", "content": "Where can I exchange money?"}],
    )

    assert after_job.intent == "place_recommendation"
    assert after_job.category == "cafe"
    assert after_housing.intent == "out_of_scope"
    assert after_exchange.intent == "place_recommendation"
    assert after_exchange.category == "restaurant"


async def _seed_places(store):
    categories = {item.slug: item for item in await store.list_place_categories()}
    cafe = await store.create_place(
        name="Rawai Laptop Cafe",
        category_id=categories["cafe"].id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Кафе, где можно поработать с ноутбуком",
        maps_url="https://maps.example/laptop-cafe",
        is_active=True,
    )
    restaurant = await store.create_place(
        name="Rawai Kitchen",
        category_id=categories["restaurant"].id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Ресторан на Раваи",
        maps_url="https://maps.example/rawai-kitchen",
        is_active=True,
    )
    beach = await store.create_place(
        name="Nai Harn Beach",
        category_id=categories["beach"].id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.30,
        blurb="Пляж Най Харн",
        maps_url="https://maps.example/nai-harn",
        is_active=True,
    )
    exchange = await store.create_partner(
        name="Super Rich Exchange",
        type="money_exchange",
        referral_url="https://example.com/exchange",
        blurb="Обмен валюты и наличных",
        is_active=True,
    )
    await store.add_knowledge_base_partner(exchange.id)
    return {"cafe": cafe, "restaurant": restaurant, "beach": beach, "exchange": exchange}


@requires_db
@pytest.mark.asyncio
async def test_out_of_scope_returns_the_predefined_reply_without_rag_or_leads(store):
    from rag.mike_service import OUT_OF_SCOPE_REPLY, MikeService

    records = await _seed_places(store)
    called = []

    async def model(messages, **kwargs):
        called.append({"messages": messages, "kwargs": kwargs})
        return json.dumps(
            {
                "answer": "Вот Nai Harn Beach. ЗАЯВКА_ГОТОВА",
                "recommendations": [
                    {
                        "source": "catalogue",
                        "entity_type": "place",
                        "entity_id": str(records["beach"].id),
                    }
                ],
                "lead_ready": True,
            }
        )

    service = MikeService(store)
    for text in (
        "Find me a job",
        "Хочу забронировать отель",
        "Хочу снять офис",
        "Какая столица Франции?",
    ):
        result = await service.answer(
            text=text,
            history=[{"role": "user", "content": "Какие пляжи стоит посмотреть?"}],
            model=model,
            places_configured=True,
        )
        assert result.analysis.intent == "out_of_scope"
        assert result.text == OUT_OF_SCOPE_REPLY
        assert result.recommendations == []
        assert result.lead_ready is False
        assert result.selected_source == "none"
        assert result.allow_google is False
        assert "Nai Harn Beach" not in result.text
        assert str(records["beach"].id) not in result.text

    assert called == []


@requires_db
@pytest.mark.asyncio
async def test_supported_scope_examples_still_route_to_retrieval_or_housing(store):
    from rag.mike_service import MikeService

    records = await _seed_places(store)
    seen = []

    async def model(messages, **kwargs):
        seen.append({"messages": list(messages), "kwargs": kwargs})
        return json.dumps({"answer": "Смотрю текущий запрос.", "recommendations": []})

    service = MikeService(store)

    cafe = await service.answer(
        text="Find a cafe where I can work remotely",
        history=[{"role": "user", "content": "Find me a job"}],
        model=model,
        places_configured=True,
    )
    restaurant = await service.answer(
        text="Recommend a restaurant near my hotel",
        history=[],
        model=model,
        places_configured=True,
    )
    apartment = await service.answer(
        text="Find me an apartment to rent",
        history=[],
        model=model,
        places_configured=True,
    )
    exchange = await service.answer(
        text="Where can I exchange money?",
        history=[],
        model=model,
        places_configured=True,
    )

    assert cafe.analysis.intent == "place_recommendation"
    assert cafe.analysis.category == "cafe"
    assert cafe.selected_source == "catalogue"
    assert cafe.allow_google is False
    assert "Rawai Laptop Cafe" in seen[0]["messages"][0]["content"]
    assert "Nai Harn Beach" not in seen[0]["messages"][0]["content"]
    assert cafe.lead_ready is False

    assert restaurant.analysis.intent == "place_recommendation"
    assert restaurant.analysis.category == "restaurant"
    assert restaurant.selected_source == "catalogue"
    assert "Rawai Kitchen" in seen[1]["messages"][0]["content"]

    assert apartment.analysis.intent == "real_estate"
    assert apartment.analysis.requires_retrieval is False
    assert apartment.selected_source == "none"
    assert apartment.allow_google is False
    assert "мягко выясняй" in seen[2]["messages"][0]["content"]
    assert apartment.recommendations == []

    assert exchange.analysis.intent == "service_recommendation"
    assert exchange.analysis.category == "exchange"
    assert exchange.selected_source == "knowledge_base"
    assert "Super Rich Exchange" in seen[3]["messages"][0]["content"]
    assert str(records["exchange"].id) not in {item.entity_id for item in exchange.recommendations}


@requires_db
@pytest.mark.asyncio
async def test_job_request_after_housing_does_not_create_a_lead(store):
    from rag.mike_service import OUT_OF_SCOPE_REPLY, MikeService

    async def model(messages, **kwargs):
        raise AssertionError("out-of-scope requests must not call the model")

    result = await MikeService(store).answer(
        text="Find me a job",
        history=[{"role": "user", "content": "Find me an apartment to rent"}],
        model=model,
        places_configured=True,
    )

    assert result.analysis.intent == "out_of_scope"
    assert result.text == OUT_OF_SCOPE_REPLY
    assert result.lead_ready is False
    assert result.recommendations == []
