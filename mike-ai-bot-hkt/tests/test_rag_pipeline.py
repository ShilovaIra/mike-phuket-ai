from __future__ import annotations

import json

import pytest

from tests.conftest import requires_db


async def _category(store, slug: str):
    return next(item for item in await store.list_place_categories() if item.slug == slug)


@requires_db
@pytest.mark.asyncio
async def test_visible_knowledge_base_hides_place_of_unlisted_partner(store):
    partner = await store.create_partner(
        name="Hidden Divers",
        type="excursions",
        referral_url="https://example.com/hidden",
        blurb="",
        is_active=False,
    )
    category = await _category(store, "shop")
    place = await store.create_place(
        name="Reef Divers Pier",
        category_id=category.id,
        google_place_id=None,
        latitude=7.76,
        longitude=98.30,
        partner_id=partner.id,
        maps_url="https://maps.example/reef",
        is_active=True,
    )
    await store.add_knowledge_base_place(place.id)

    visible_places = {item.id for item in await store.list_visible_places()}
    kb = [entry for entry in await store.list_knowledge_base() if entry.is_visible]

    assert place.id not in visible_places
    assert all(entry.place_id != place.id for entry in kb)


@requires_db
@pytest.mark.asyncio
async def test_diving_partner_is_retrieved_without_google(store):
    from rag.mike_service import MikeService

    partner = await store.create_partner(
        name="Reef Divers",
        type="excursions",
        referral_url="https://example.com/reef",
        blurb="Дайвинг у кораллов",
        is_active=True,
    )
    await store.add_knowledge_base_partner(partner.id)
    seen = {}

    async def model(messages, **kwargs):
        seen["messages"] = messages
        seen["kwargs"] = kwargs
        return json.dumps(
            {
                "answer": "Можно пойти с Reef Divers.",
                "recommendations": [
                    {
                        "source": "knowledge_base",
                        "entity_type": "partner",
                        "entity_id": str(partner.id),
                        "reason": "Дайвинг",
                    }
                ],
                "lead_ready": False,
            }
        )

    result = await MikeService(store).answer(
        text="Где можно заняться дайвингом?",
        history=[],
        model=model,
        places_configured=True,
    )

    assert result.selected_source == "knowledge_base"
    assert result.allow_google is False
    assert seen["kwargs"].get("allow_place_search") is False
    assert "Reef Divers" in seen["messages"][0]["content"]
    assert result.recommendations[0].referral_url == "https://example.com/reef"
    assert "https://example.com/reef" in result.text


@requires_db
@pytest.mark.asyncio
async def test_catalogue_restaurant_is_used_when_knowledge_base_has_no_match(store):
    from rag.mike_service import MikeService

    category = await _category(store, "restaurant")
    place = await store.create_place(
        name="Rawai Seafood",
        category_id=category.id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Ресторан морепродуктов на Раваи",
        maps_url="https://maps.example/rawai-seafood",
        is_active=True,
    )

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Попробуйте Rawai Seafood.",
                "recommendations": [
                    {
                        "source": "catalogue",
                        "entity_type": "place",
                        "entity_id": str(place.id),
                    }
                ],
            }
        )

    result = await MikeService(store).answer(
        text="Посоветуй ресторан на Раваи.",
        history=[],
        model=model,
        places_configured=True,
    )

    assert result.selected_source == "catalogue"
    assert result.allow_google is False
    assert str(place.id) in {item.place_id for item in result.recommendations}


@requires_db
@pytest.mark.asyncio
async def test_google_is_allowed_only_when_internal_search_is_insufficient(store):
    from rag.mike_service import MikeService

    async def model(messages, **kwargs):
        assert kwargs.get("allow_place_search") is True
        return "Ищу специализированный магазин."

    result = await MikeService(store).answer(
        text="Где найти специализированный магазин для серфинга?",
        history=[],
        model=model,
        places_configured=True,
    )

    assert result.selected_source in {"none", "google_places"}
    assert result.allow_google is True
    assert all(item.entity_type != "place" or item.source == "google_places" for item in result.recommendations)


@requires_db
@pytest.mark.asyncio
async def test_patong_advertiser_is_not_chosen_for_rawai_request(store):
    from rag.mike_service import MikeService

    advertiser = await store.create_advertiser(
        name="Patong Grill",
        blurb="Рекламодатель, стейк-хаус в Патонге",
        is_active=True,
        sort_order=1,
    )
    await store.add_knowledge_base_advertiser(advertiser.id)
    category = await _category(store, "restaurant")
    rawai = await store.create_place(
        name="Rawai Kitchen",
        category_id=category.id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Ресторан на Раваи",
        maps_url="https://maps.example/rawai-kitchen",
        is_active=True,
    )

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Попробуйте Rawai Kitchen.",
                "recommendations": [
                    {
                        "source": "knowledge_base",
                        "entity_type": "advertiser",
                        "entity_id": str(advertiser.id),
                    },
                    {
                        "source": "catalogue",
                        "entity_type": "place",
                        "entity_id": str(rawai.id),
                    },
                ],
            }
        )

    result = await MikeService(store).answer(
        text="Посоветуй ресторан на Раваи.",
        history=[],
        model=model,
        places_configured=True,
    )

    names = {item.name for item in result.recommendations}
    assert "Patong Grill" not in names
    assert "Rawai Kitchen" in names
    assert str(rawai.id) in {item.place_id for item in result.recommendations}
    assert "Patong Grill" not in result.text


@requires_db
@pytest.mark.asyncio
async def test_inactive_advertiser_is_not_recommended_even_if_indexed(store):
    from rag.indexer import refresh_all
    from rag.mike_service import MikeService

    advertiser = await store.create_advertiser(
        name="Old Sponsor",
        blurb="Дайвинг",
        is_active=True,
        sort_order=1,
    )
    await store.add_knowledge_base_advertiser(advertiser.id)
    await refresh_all(store)
    await store.update_advertiser(
        advertiser.id,
        name="Old Sponsor",
        blurb="Дайвинг",
        is_active=False,
        sort_order=1,
    )

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Вот вариант",
                "recommendations": [
                    {
                        "source": "knowledge_base",
                        "entity_type": "advertiser",
                        "entity_id": str(advertiser.id),
                    }
                ],
            }
        )

    result = await MikeService(store).answer(
        text="Где дайвинг?",
        history=[],
        model=model,
        places_configured=False,
    )

    assert all(item.entity_id != str(advertiser.id) for item in result.recommendations)
    assert "Old Sponsor" not in result.text


@requires_db
@pytest.mark.asyncio
async def test_unknown_recommendation_ids_are_rejected(store):
    from rag.mike_service import MikeService

    partner = await store.create_partner(
        name="Reef Divers",
        type="excursions",
        referral_url="https://example.com/reef",
        blurb="Дайвинг у кораллов",
        is_active=True,
    )
    await store.add_knowledge_base_partner(partner.id)

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Смотрите варианты",
                "recommendations": [
                    {
                        "source": "knowledge_base",
                        "entity_type": "partner",
                        "entity_id": "00000000-0000-4000-8000-000000000099",
                    }
                ],
            }
        )

    result = await MikeService(store).answer(
        text="Где дайвинг?",
        history=[],
        model=model,
        places_configured=False,
    )

    assert result.invalid_ids >= 1
    assert all(item.entity_id != "00000000-0000-4000-8000-000000000099" for item in result.recommendations)


class FakeEmbedder:
    model = "test-embedding"
    dimensions = 3

    async def embed_query(self, text: str) -> list[float]:
        lowered = text.lower()
        if "дайвинг" in lowered or "diving" in lowered:
            return [1.0, 0.0, 0.0]
        return [0.0, 1.0, 0.0]

    async def embed_documents(self, texts):
        return [await self.embed_query(text) for text in texts]


@requires_db
@pytest.mark.asyncio
async def test_semantic_search_ranks_the_diving_partner(store):
    from rag.indexer import refresh_all
    from rag.models import SOURCE_KNOWLEDGE_BASE
    from rag.query_analyzer import analyze_query
    from rag.retriever import KnowledgeRetriever

    partner = await store.create_partner(
        name="Reef Divers",
        type="excursions",
        referral_url="https://example.com/reef",
        blurb="Дайвинг у кораллов",
        is_active=True,
    )
    other = await store.create_partner(
        name="Money Shop",
        type="money_exchange",
        referral_url="https://example.com/money",
        blurb="Обмен валюты",
        is_active=True,
    )
    await store.add_knowledge_base_partner(partner.id)
    await store.add_knowledge_base_partner(other.id)
    embedder = FakeEmbedder()
    await refresh_all(store, embedder)

    analysis = analyze_query("Где заняться diving?")
    result = await KnowledgeRetriever(store, embedder).search(
        "Где заняться diving?",
        analysis,
        source=SOURCE_KNOWLEDGE_BASE,
    )

    assert result.failed is False
    assert result.candidates
    assert result.candidates[0].name == "Reef Divers"


@requires_db
@pytest.mark.asyncio
async def test_general_question_does_not_require_retrieval(store):
    from rag.query_analyzer import analyze_query

    analysis = analyze_query("Какая сегодня погода?")
    assert analysis.requires_retrieval is False
    assert analysis.intent == "general_information"


@requires_db
@pytest.mark.asyncio
async def test_guest_chat_hides_an_active_place_when_its_partner_is_unlisted(store):
    from tests.test_guest_chat import guest_client, guest_headers

    partner = await store.create_partner(
        name="Hidden Divers",
        type="excursions",
        referral_url="https://example.com/hidden",
        blurb="",
        is_active=False,
    )
    category = await _category(store, "shop")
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

    async def model(messages, **kwargs):
        seen.append(list(messages))
        return "Ок"

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Где дайвинг?"},
        )

    assert sent.status_code == 200
    prompt = seen[0][0]["content"]
    assert "Reef Divers Pier" not in prompt
    assert "https://maps.example/reef" not in prompt
    assert str(place.id) not in sent.json()["places"]


@requires_db
@pytest.mark.asyncio
async def test_guest_llm_returns_catalogue_place_uuid(store):
    from tests.test_guest_chat import guest_client, guest_headers

    category = await _category(store, "restaurant")
    place = await store.create_place(
        name="Rawai Seafood",
        category_id=category.id,
        google_place_id=None,
        latitude=7.77,
        longitude=98.32,
        blurb="Ресторан морепродуктов на Раваи",
        maps_url="https://maps.example/rawai-seafood",
        is_active=True,
    )

    async def model(messages, **kwargs):
        return json.dumps(
            {
                "answer": "Попробуйте Rawai Seafood.",
                "recommendations": [
                    {
                        "source": "catalogue",
                        "entity_type": "place",
                        "entity_id": str(place.id),
                    }
                ],
            }
        )

    async with guest_client(store, model=model) as client:
        token = (await client.post("/api/guest/session")).json()["token"]
        sent = await client.post(
            "/api/guest/thread/llm",
            headers=guest_headers(token),
            json={"text": "Посоветуй ресторан на Раваи."},
        )
        thread = await client.get("/api/guest/thread", headers=guest_headers(token))

    assert sent.status_code == 200
    assert str(place.id) in sent.json()["places"]
    assistant = [item for item in thread.json()["messages"] if item["role"] == "assistant"]
    assert any(str(place.id) in (item.get("places") or []) for item in assistant)
