#!/usr/bin/env python3
"""
Fetch the duration of an eBird checklist from its HTML page.

Accepts either a full checklist URL or a checklist ID/number (e.g. "S302079118"),
and returns the ISO 8601 duration string (e.g. "PT27M"), or None if not found.
"""

import asyncio
import logging
import re
from datetime import timedelta

import aiohttp
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

CHECKLIST_BASE_URL = "https://ebird.org/checklist/"
CHECKLIST_ID = re.compile(r"S[0-9]{1,32}")

_ISO_DURATION_RE = re.compile(
    r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?$",
    re.IGNORECASE,
)


def parse_iso_duration(iso_duration: str) -> timedelta | None:
    """Parse an ISO 8601 duration string (e.g. 'PT1H27M') into a timedelta."""
    m = _ISO_DURATION_RE.match(iso_duration.strip())
    if not m:
        return None
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    return timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _build_url(checklist: str) -> str:
    """Return a full checklist URL from a URL or checklist ID."""
    checklist = checklist.strip()
    if checklist.startswith("http"):
        return checklist
    # Strip a leading slash if present
    checklist_id = checklist.lstrip("/")
    return CHECKLIST_BASE_URL + checklist_id


def _extract_duration(html: str, url: str) -> str | None:
    """Extract ISO 8601 duration string from checklist HTML."""
    soup = BeautifulSoup(html, "html.parser")

    # Strategy 1 (most robust): semantic title attribute on the duration badge
    span = soup.find("span", title=lambda t: t and t.startswith("Duration:"))
    # Strategy 2: timer SVG icon, walk up to <time>
    if span is None:
        span = soup.find("svg", class_="Icon--timer")
    time_el = span.find_parent("time") if span else None
    # Strategy 3 (last resort): any <time> with an ISO duration datetime value
    if time_el is None:
        time_el = soup.find(
            "time", attrs={"datetime": lambda v: v and v.startswith("PT")}
        )

    if not time_el or not time_el.get("datetime"):
        logger.warning(f"Could not locate duration element in {url}")
        return None

    return time_el["datetime"]


def fetch_duration(checklist: str, timeout: int = 10) -> str | None:
    """
    Fetch the ISO 8601 duration of an eBird checklist (synchronous).

    Parameters
    ----------
    checklist : str
        A full checklist URL or checklist ID (e.g. "S302079118").
    timeout : int
        HTTP request timeout in seconds.

    Returns
    -------
    str | None
        ISO 8601 duration string (e.g. "PT27M"), or None if not found.
    """
    url = _build_url(checklist)
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to fetch checklist page {url}: {e}")
        return None
    return _extract_duration(response.text, url)


async def fetch_duration_async(checklist: str, timeout: int = 10) -> str | None:
    """
    Fetch the ISO 8601 duration of an eBird checklist (asynchronous).

    Parameters
    ----------
    checklist : str
        A full checklist URL or checklist ID (e.g. "S302079118").
    timeout : int
        HTTP request timeout in seconds.

    Returns
    -------
    str | None
        ISO 8601 duration string (e.g. "PT27M"), or None if not found.
    """
    url = _build_url(checklist)
    try:
        async with aiohttp.ClientSession(
            headers={"User-Agent": "Mozilla/5.0 (compatible; ebird-alert/1.0)"}
        ) as session:
            async with session.get(
                url, timeout=aiohttp.ClientTimeout(total=timeout)
            ) as response:
                response.raise_for_status()
                html = await response.text()
    except Exception as e:
        logger.error(f"Failed to fetch checklist page {url}: {e}")
        return None
    return _extract_duration(html, url)


async def fetch_durations_async(
    sub_ids: list[str], timeout: int = 10
) -> dict[str, str | None]:
    """
    Fetch ISO 8601 durations for multiple checklists concurrently.

    Returns a dict mapping sub_id -> ISO duration string (or None).
    """
    tasks = [fetch_duration_async(sub_id, timeout) for sub_id in sub_ids]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return {
        sub_id: (r if isinstance(r, str) else None)
        for sub_id, r in zip(sub_ids, results)
    }
