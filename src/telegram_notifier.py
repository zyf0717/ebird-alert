"""Render and send Telegram sighting notifications."""

from .alert_formatting import render_message_chunks
from .delivery_http import edit_telegram_message, post_message


def render(species):
    return [
        (
            {"text": chunk.text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}},
            chunk.slots,
        )
        for chunk in render_message_chunks(species)
    ]


def send_message(bot_token, chat_id, payload):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    return post_message(url, {"chat_id": chat_id, **payload})


def edit_message(bot_token, chat_id, message_id, _previous, payload):
    url = f"https://api.telegram.org/bot{bot_token}/editMessageText"
    edit_telegram_message(url, message_id, {
        "chat_id": chat_id,
        "message_id": int(message_id),
        **payload,
    })
