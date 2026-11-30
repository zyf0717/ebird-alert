"""Submit delivery requests, returning only safe error information."""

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


def post_message(url, payload, *, discord=False):
    # urllib3 debug logging includes the request path, which contains the token.
    logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
    params = {"wait": "true"} if discord else None
    try:
        response = requests.post(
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
    if not 200 <= status < 300:
        raise DeliveryError(f"HTTP {status}", permanent=status < 500 and status != 408)

    result = data if discord else (data.get("result") if data.get("ok") is True else None)
    id_field = "id" if discord else "message_id"
    message_id = str(result.get(id_field)) if isinstance(result, dict) else ""
    if not message_id.isascii() or not message_id.isdecimal():
        raise DeliveryError("response lacked a confirmed message ID")
    return message_id
