"""Render and send Discord sighting notifications through one incoming webhook."""

import re

from .alert_formatting import CAMERA_EMOJI, render_message_chunks
from .delivery_http import edit_discord_message, post_message

_WEBHOOK = re.compile(
    r"https://discord\.com/api/(?:v[0-9]+/)?webhooks/([0-9]+)/[A-Za-z0-9_-]+"
)

_TOGGER_EMOJI = re.compile(r"<a?:togger:[0-9]{17,20}>")


def webhook_id(url):
    match = _WEBHOOK.fullmatch(url)
    return match[1] if match else None


def render(species, *, togger_emoji=""):
    togger_emoji = togger_emoji.strip()
    media_emoji = togger_emoji if _TOGGER_EMOJI.fullmatch(togger_emoji) else CAMERA_EMOJI
    chunks = render_message_chunks(species, discord=True, media_emoji=media_emoji)
    return [
        ({"content": chunk.text, "allowed_mentions": {"parse": []}, "flags": 4}, chunk.slots)
        for chunk in chunks
    ]


def send_message(url, payload):
    return post_message(url, payload, discord=True)


def edit_message(url, message_id, previous, payload):
    edit_discord_message(url, message_id, previous, payload)
