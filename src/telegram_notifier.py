"""Render and send Telegram sighting notifications."""

import logging
import os

from dotenv import load_dotenv

from .alert_formatting import render_chunks, telegram_parse_mode
from .alert_processing import prepare_alerts
from .delivery_http import DeliveryError, post_message

logger = logging.getLogger(__name__)


def format_consolidated_message(alerts, durations=None):
    """Format consolidated sightings as Telegram text."""
    return "\n\n".join(render_chunks(alerts, durations or {}, telegram_parse_mode(alerts)))


def render_payloads(prepared):
    mode = telegram_parse_mode(prepared["species"])
    return [
        {"text": text, "parse_mode": mode, "disable_web_page_preview": True}
        for text in render_chunks(prepared["species"], prepared["durations"], mode)
    ]


def send_message(bot_token, chat_id, payload):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    return post_message(url, {"chat_id": chat_id, **payload})


def send_alerts(alerts):
    """Send alerts directly for callers outside the cron delivery queue."""
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.error("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
        return False
    try:
        for payload in render_payloads(prepare_alerts(alerts)):
            send_message(token, chat_id, payload)
    except DeliveryError as error:
        logger.error("Telegram delivery failed: %s", error)
        return False
    return True
