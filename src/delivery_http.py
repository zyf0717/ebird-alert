"""Make delivery requests, returning only safe error information."""

import logging
import math

import requests


class DeliveryError(Exception):
    def __init__(self, reason, *, permanent=False, retry_after=None):
        super().__init__(reason)
        self.permanent = permanent
        self.retry_after = retry_after


def _seconds(*values):
    for value in values:
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
    return None


def _request_data(request, url, payload=None, *, discord=False, params=None, unchanged_id=None):
    # urllib3 debug logging includes the request path, which contains the token.
    logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
    try:
        response = request(
            url, params=params, json=payload, timeout=10, allow_redirects=False
        )
    except requests.Timeout:
        raise DeliveryError("request timed out") from None
    except requests.RequestException:
        raise DeliveryError("request failed") from None

    try:
        data = response.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}

    status = response.status_code
    # Telegram reports API errors in its response envelope.
    status = data.get("error_code", status) if status == 200 and not discord else status
    if status == 429:
        parameters = data.get("parameters")
        if discord:
            delay = data.get("retry_after")
        else:
            delay = parameters.get("retry_after") if isinstance(parameters, dict) else None
        raise DeliveryError(
            "HTTP 429", retry_after=_seconds(response.headers.get("Retry-After"), delay)
        )
    if not isinstance(status, int):
        raise DeliveryError("invalid API response")
    description = data.get("description")
    if (
        status == 400 and unchanged_id is not None and isinstance(description, str)
        and description.lower().startswith("bad request: message is not modified")
    ):
        return {"ok": True, "result": {"message_id": unchanged_id}}
    if not 200 <= status < 300:
        raise DeliveryError(f"HTTP {status}", permanent=status < 500 and status != 408)
    return data


def _confirmed_id(data, discord):
    result = data if discord else (data.get("result") if data.get("ok") is True else None)
    id_field = "id" if discord else "message_id"
    message_id = str(result.get(id_field)) if isinstance(result, dict) else ""
    if not message_id.isascii() or not message_id.isdecimal():
        raise DeliveryError("response lacked a confirmed message ID")
    return message_id


def post_message(url, payload, *, discord=False):
    params = {"wait": "true"} if discord else None
    data = _request_data(requests.post, url, payload, discord=discord, params=params)
    return _confirmed_id(data, discord)


def edit_discord_message(url, message_id, previous, payload):
    target = f"{url}/messages/{message_id}"
    message = _request_data(requests.get, target, discord=True)
    if message.get("id") != message_id or not isinstance(message.get("content"), str):
        raise DeliveryError("response lacked the expected message content")
    if message["content"] == payload["content"]:
        return
    if message["content"] != previous["content"]:
        raise DeliveryError("message content changed outside the app", permanent=True)
    changed = _request_data(requests.patch, target, payload, discord=True)
    if _confirmed_id(changed, True) != message_id or changed.get("content") != payload["content"]:
        raise DeliveryError("response did not confirm the expected edit")


def edit_telegram_message(url, message_id, payload):
    data = _request_data(requests.post, url, payload, unchanged_id=message_id)
    if _confirmed_id(data, False) != message_id:
        raise DeliveryError("response did not confirm the expected edit")


def retry_at(error, previous_attempts, now):
    if error.permanent:
        return None
    delay = error.retry_after
    if delay is None:
        delay = min(60 * 2 ** min(previous_attempts, 6), 3600)
    return now + delay
