"""Render and send Telegram sighting notifications."""

import logging
import os

from dotenv import load_dotenv

from .alert_formatting import render_chunks, render_message_chunks, telegram_parse_mode
from .alert_processing import prepare_alerts
from .delivery_http import DeliveryError, edit_telegram_message, post_message

logger = logging.getLogger(__name__)


def format_consolidated_message(alerts, durations=None):
    """Format consolidated sightings as Telegram text."""
    return "\n\n".join(render_chunks(alerts, durations or {}, telegram_parse_mode(alerts)))


def render_delivery(prepared, *, track_photos=True):
    mode = telegram_parse_mode(prepared["species"])
    chunks = render_message_chunks(
        prepared["species"], prepared["durations"], mode, track_photos=track_photos,
    )
    return [
        ({"text": chunk.text, "parse_mode": mode, "disable_web_page_preview": True}, chunk.slots)
        for chunk in chunks
    ]


def render_payloads(prepared):
    return [payload for payload, _ in render_delivery(prepared, track_photos=False)]


def send_message(bot_token, chat_id, payload):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    return post_message(url, {"chat_id": chat_id, **payload})


def edit_message(bot_token, chat_id, message_id, _previous, payload):
    url = f"https://api.telegram.org/bot{bot_token}/editMessageText"
    edit_telegram_message(url, message_id, {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "text": payload["text"],
        "parse_mode": payload["parse_mode"],
        "link_preview_options": {"is_disabled": payload["disable_web_page_preview"]},
    })


def send_alerts(alerts):
    """Send alerts directly for callers outside the cron delivery queue."""
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.error("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
        return False
    try:
        prepared = prepare_alerts(alerts, checklist_api_key=os.getenv("EBIRD_API_KEY"))
        for payload in render_payloads(prepared):
            send_message(token, chat_id, payload)
    except DeliveryError as error:
        logger.error("Telegram delivery failed: %s", error)
        return False
    return True
