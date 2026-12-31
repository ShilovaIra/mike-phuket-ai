from __future__ import annotations

import json
from uuid import uuid4

import pytest

from tests.conftest import requires_db


async def _category(store, slug: str):
    return next(item for item in await store.list_place_categories() if item.slug == slug)


async def _seed_tourism(store):
    beach_category = await _category(store, "beach")
    shop_category = await _category(store, "shop")
    restaurant_category = await _category(store, "restaurant")
    beach = await store.create_place(
        name="Nai Harn Beach",
        category_id=beach_category.id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.30,
        blurb="Пляж Най Харн",
        maps_url="https://maps.example/nai-harn",
        is_active=True,
    )
    market = await store.create_place(
        name="Chillva Market",
        category_id=shop_category.id,
        google_place_id=None,
        latitude=7.89,
        longitude=98.37,
        blurb="Вечерний рынок и магазины",
        maps_url="https://maps.example/chillva",
        is_active=True,
    )
    restaurant = await store.create_place(
        name="Rawai Kitchen",
        category_id=restaurant_category.id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Ресторан на Раваи",
        maps_url="https://maps.example/rawai-kitchen",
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
    return {
        "beach": beach,
        "market": market,
        "restaurant": restaurant,
        "exchange": exchange,
    }


def _empty_model(answer: str = "Смотрю текущий запрос."):
    seen = []

    async def model(messages, **kwargs):
        seen.append({"messages": list(messages), "kwargs": kwargs})
        return json.dumps({"answer": answer, "recommendations": [], "lead_ready": False})

    return model, seen


async def _ask(service, text, history, model, places_configured=True):
    result = await service.answer(
        text=text,
        history=history,
        model=model,
        places_configured=places_configured,
    )
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": result.text})
    return result


def _prompt(seen) -> str:
    return seen[-1]["messages"][0]["content"]


@requires_db
@pytest.mark.asyncio
async def test_beaches_then_markets_then_currency_exchange_keep_the_current_topic(store):
    from rag.mike_service import MikeService

    records = await _seed_tourism(store)
    model, seen = _empty_model()
    service = MikeService(store)
    history = []

    beach = await _ask(service, "Какие пляжи стоит посмотреть?", history, model)
    market = await _ask(service, "Какой рынок посетить?", history, model)
    exchange = await _ask(service, "Где обменять деньги?", history, model)

    assert beach.analysis.intent == "place_recommendation"
    assert beach.analysis.category == "beach"
    assert beach.analysis.requires_retrieval is True
    assert beach.selected_source == "catalogue"
    assert beach.allow_google is False
    assert seen[0]["kwargs"].get("allow_place_search") is False
    assert "Nai Harn Beach" in _prompt([seen[0]])
    assert "мягко выясняй" not in _prompt([seen[0]])
    assert "Не пиши ЗАЯВКА_ГОТОВА." in _prompt([seen[0]])
    assert beach.recommendations == []
    assert "Nai Harn Beach" not in beach.text

    assert market.analysis.intent == "place_recommendation"
    assert market.analysis.category == "shop"
    assert market.analysis.requires_retrieval is True
    assert market.selected_source == "catalogue"
    assert market.allow_google is False
    assert "Chillva Market" in _prompt([seen[1]])
    assert "Nai Harn Beach" not in _prompt([seen[1]])
    assert "мягко выясняй" not in _prompt([seen[1]])
    assert market.recommendations == []
    assert "Nai Harn Beach" not in market.text
    assert "аренд" not in market.text.lower()

    assert exchange.analysis.intent == "service_recommendation"
    assert exchange.analysis.category == "exchange"
    assert exchange.analysis.requires_retrieval is True
    assert exchange.selected_source == "knowledge_base"
    assert exchange.allow_google is False
    assert seen[2]["kwargs"].get("allow_place_search") is False
    assert "Super Rich Exchange" in _prompt([seen[2]])
    assert "Nai Harn Beach" not in _prompt([seen[2]])
    assert "Chillva Market" not in _prompt([seen[2]])
    assert "мягко выясняй" not in _prompt([seen[2]])
    assert "Не пиши ЗАЯВКА_ГОТОВА." in _prompt([seen[2]])
    assert exchange.recommendations == []
    assert "Nai Harn Beach" not in exchange.text
    assert str(records["beach"].id) not in {item.place_id for item in exchange.recommendations}


@requires_db
@pytest.mark.asyncio
async def test_real_estate_then_restaurants_drops_the_housing_workflow(store):
    from rag.mike_service import MikeService

    records = await _seed_tourism(store)
    model, seen = _empty_model("Могу подсказать ресторан.")
    service = MikeService(store)
    history = []

    housing = await _ask(service, "Хочу снять виллу на Раваи", history, model)
    restaurant = await _ask(service, "Посоветуй ресторан на Раваи", history, model)

    assert housing.analysis.intent == "real_estate"
    assert housing.analysis.requires_retrieval is False
    assert "мягко выясняй" in _prompt([seen[0]])
    assert housing.recommendations == []

    assert restaurant.analysis.intent == "place_recommendation"
    assert restaurant.analysis.category == "restaurant"
    assert restaurant.analysis.area == "Rawai"
    assert restaurant.selected_source == "catalogue"
    assert restaurant.allow_google is False
    assert "Rawai Kitchen" in _prompt([seen[1]])
    assert "мягко выясняй" not in _prompt([seen[1]])
    assert "Не пиши ЗАЯВКА_ГОТОВА." in _prompt([seen[1]])
    assert restaurant.recommendations == []
    assert str(records["restaurant"].id) not in {item.entity_id for item in restaurant.recommendations}


@requires_db
@pytest.mark.asyncio
async def test_real_estate_then_currency_exchange_uses_the_exchange_partner(store):
    from rag.mike_service import MikeService

    await _seed_tourism(store)
    model, seen = _empty_model("Обмен есть у партнёра.")
    service = MikeService(store)
    history = []

    await _ask(service, "Хочу купить квартиру", history, model)
    exchange = await _ask(service, "Где поменять валюту?", history, model)

    assert exchange.analysis.intent == "service_recommendation"
    assert exchange.analysis.category == "exchange"
    assert exchange.selected_source == "knowledge_base"
    assert exchange.allow_google is False
    assert "Super Rich Exchange" in _prompt([seen[1]])
    assert "мягко выясняй" not in _prompt([seen[1]])
    assert exchange.recommendations == []
    assert "Nai Harn Beach" not in exchange.text


@requires_db
@pytest.mark.asyncio
async def test_restaurants_then_beaches_switches_category(store):
    from rag.mike_service import MikeService

    await _seed_tourism(store)
    model, seen = _empty_model()
    service = MikeService(store)
    history = []

    restaurant = await _ask(service, "Посоветуй ресторан", history, model)
    beach = await _ask(service, "А какой пляж лучше?", history, model)

    assert restaurant.analysis.category == "restaurant"
    assert "Rawai Kitchen" in _prompt([seen[0]])
    assert beach.analysis.intent == "place_recommendation"
    assert beach.analysis.category == "beach"
    assert beach.selected_source == "catalogue"
    assert "Nai Harn Beach" in _prompt([seen[1]])
    assert "Rawai Kitchen" not in _prompt([seen[1]])
    assert beach.recommendations == []


@requires_db
@pytest.mark.asyncio
async def test_ambiguous_follow_up_keeps_the_previous_restaurant_request(store):
    from rag.mike_service import MikeService

    await _seed_tourism(store)
    model, seen = _empty_model()
    service = MikeService(store)
    history = []

    await _ask(service, "Посоветуй ресторан на Раваи", history, model)
    follow = await _ask(service, "а поближе?", history, model)

    assert follow.analysis.follow_up is True
    assert follow.analysis.intent == "place_recommendation"
    assert follow.analysis.category == "restaurant"
    assert follow.analysis.area == "Rawai"
    assert follow.analysis.requires_retrieval is True
    assert follow.selected_source == "catalogue"
    assert "Rawai Kitchen" in _prompt([seen[1]])
    assert "Nai Harn Beach" not in _prompt([seen[1]])
    assert follow.allow_google is False


@requires_db
@pytest.mark.asyncio
async def test_housing_follow_up_keeps_the_lead_workflow(store):
    from rag.mike_service import MikeService

    seen = []

    async def model(messages, **kwargs):
        seen.append(list(messages))
        return "Отлично, передаю менеджеру! ЗАЯВКА_ГОТОВА"

    result = await MikeService(store).answer(
        text="Через месяц",
        history=[{"role": "user", "content": "Купить"}],
        model=model,
        places_configured=False,
    )

    assert result.analysis.intent == "real_estate"
    assert result.analysis.follow_up is True
    assert result.lead_ready is True
    assert "мягко выясняй" in seen[0][0]["content"]
    assert result.recommendations == []


@requires_db
@pytest.mark.asyncio
async def test_empty_llm_recommendations_do_not_append_catalogue_places(store):
    from rag.mike_service import MikeService

    records = await _seed_tourism(store)

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Могу рассказать про обмен.",
                "recommendations": [],
            }
        )

    result = await MikeService(store).answer(
        text="Где обменять деньги?",
        history=[{"role": "user", "content": "Какие пляжи стоит посмотреть?"}],
        model=model,
        places_configured=True,
    )

    assert result.analysis.category == "exchange"
    assert result.recommendations == []
    assert "Nai Harn Beach" not in result.text
    assert str(records["beach"].id) not in result.text


@requires_db
@pytest.mark.asyncio
async def test_unrelated_retrieved_candidate_is_not_recommended(store):
    from rag.mike_service import MikeService

    records = await _seed_tourism(store)

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Вот вариант.",
                "recommendations": [
                    {
                        "source": "catalogue",
                        "entity_type": "place",
                        "entity_id": str(records["beach"].id),
                    },
                    {
                        "source": "knowledge_base",
                        "entity_type": "partner",
                        "entity_id": str(records["exchange"].id),
                    },
                ],
            }
        )

    result = await MikeService(store).answer(
        text="Где обменять деньги?",
        history=[
            {"role": "user", "content": "Какие пляжи стоит посмотреть?"},
            {"role": "assistant", "content": "Есть пляжи."},
        ],
        model=model,
        places_configured=True,
    )

    names = {item.name for item in result.recommendations}
    assert result.analysis.category == "exchange"
    assert "Nai Harn Beach" not in names
    assert "Super Rich Exchange" in names
    assert "Nai Harn Beach" not in result.text
    assert "https://example.com/exchange" in result.text


def test_unrelated_candidate_membership_is_not_enough_for_a_recommendation():
    from rag.grounding import validate_recommendations
    from rag.models import Candidate, QueryAnalysis

    beach_id = uuid4()
    exchange_id = uuid4()
    beach = Candidate(
        source="catalogue",
        entity_type="place",
        entity_id=beach_id,
        name="Nai Harn Beach",
        searchable_text="Nai Harn Beach beach пляж",
        category="beach",
        place_id=beach_id,
    )
    exchange = Candidate(
        source="knowledge_base",
        entity_type="partner",
        entity_id=exchange_id,
        name="Super Rich Exchange",
        searchable_text="Super Rich Exchange money_exchange обмен валюты",
        category="money_exchange",
        partner_id=exchange_id,
    )
    analysis = QueryAnalysis(
        intent="service_recommendation",
        category="exchange",
        requires_retrieval=True,
        raw_query="Где обменять деньги?",
    )

    accepted, invalid = validate_recommendations(
        [
            {"entity_type": "place", "entity_id": str(beach_id)},
            {"entity_type": "partner", "entity_id": str(exchange_id)},
        ],
        [beach, exchange],
        analysis,
    )

    assert [item.name for item in accepted] == ["Super Rich Exchange"]
    assert invalid == 1
