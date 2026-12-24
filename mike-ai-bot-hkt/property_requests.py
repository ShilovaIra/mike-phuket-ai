"""Deliver structured mobile enquiries to Mike's configured property inbox."""
import os

import httpx


class DeliveryUnavailable(Exception):
    pass


async def deliver_property_request(pool, guest_id, body):
    text = "\n".join(filter(None, [
        "Недвижимость · Пхукет",
        "Цель: " + body.intent,
        body.details and "Пожелания: " + body.details,
        body.budget and "Бюджет: " + body.budget,
        "Контакт: " + body.contact,
        "Заявка: " + body.request_id,
    ]))
    async with pool.acquire() as conn, conn.transaction():
        inserted = await conn.fetchval(
            "INSERT INTO guest_property_receipts (guest_id, request_id) VALUES ($1, $2) "
            "ON CONFLICT DO NOTHING RETURNING TRUE", guest_id, body.request_id,
        )
        if not inserted:
            return
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat = os.getenv("PROPERTY_CHAT_ID", "").strip() or next(
            (v.strip() for v in os.getenv("ADMIN_CHAT_ID", "").split(",") if v.strip()), ""
        )
        if not token or not chat:
            raise DeliveryUnavailable
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": chat, "text": text},
                )
                if not response.is_success or response.json().get("ok") is not True:
                    raise DeliveryUnavailable
        except (httpx.HTTPError, ValueError):
            raise DeliveryUnavailable from None
