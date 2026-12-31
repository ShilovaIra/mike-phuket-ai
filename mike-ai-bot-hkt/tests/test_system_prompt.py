"""Residential lead instructions stay available; scope limits are routed separately."""

from __future__ import annotations

from bot import MIKE_PROMPT, REAL_ESTATE_PROMPT, system_prompt


def test_tourism_prompt_does_not_run_the_housing_lead_script():
    assert "Помогай туристам с пляжами, ресторанами, рынками, обменом валюты" in MIKE_PROMPT
    assert "мягко выясняй" not in MIKE_PROMPT
    assert "Беру заявки только" not in MIKE_PROMPT


def test_housing_prompt_collects_a_residential_lead_only():
    assert "Заявку собирай только когда человек хочет снять или купить жильё" in REAL_ESTATE_PROMPT
    assert "вилла, квартира, дом, комната или просто жильё" in REAL_ESTATE_PROMPT
    assert "Срок проживания не важен." in REAL_ESTATE_PROMPT
    assert "Не спрашивай тип жилья." in REAL_ESTATE_PROMPT
    assert "Для комнаты не спрашивай число спален." in REAL_ESTATE_PROMPT
    assert "ЗАЯВКА_ГОТОВА пиши только для такой заявки." in REAL_ESTATE_PROMPT
    assert "Если человек хочет снять или купить жильё, мягко выясняй:" in REAL_ESTATE_PROMPT
    assert "Если человек интересуется недвижимостью" not in REAL_ESTATE_PROMPT


def test_scope_limits_are_not_broad_prompt_blocks():
    prompt = system_prompt()

    assert "Если чат начинается с отеля или работы" not in prompt
    assert "Если человек просит работу, вакансию, подработку или хочет устроиться" not in prompt
    assert "Той же одной фразой отвечай на отель, хостел, гестхаус, землю, магазин или офис." not in prompt
    assert "арендой или покупкой жилья" in prompt
    assert "транспортом и недвижимостью" not in prompt
