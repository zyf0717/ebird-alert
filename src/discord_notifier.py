"""Render and send Discord sighting notifications through one incoming webhook."""

import re

from .alert_formatting import render_chunks
from .delivery_http import post_message

_WEBHOOK = re.compile(
    r"https://discord\.com/api/(?:v[0-9]+/)?webhooks/([0-9]+)/[A-Za-z0-9_-]+"
)


def webhook_id(url):
    match = _WEBHOOK.fullmatch(url)
    return match[1] if match else None


def render_payloads(prepared):
    return [
        {"content": content, "allowed_mentions": {"parse": []}, "flags": 4}
        for content in render_chunks(prepared["species"], prepared["durations"], "Discord")
    ]


def send_message(url, payload):
    return post_message(url, payload, discord=True)
