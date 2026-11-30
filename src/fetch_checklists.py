"""Fetch observations, media counts, and effort from the eBird checklist API."""

import asyncio
import logging
import re

import aiohttp

logger = logging.getLogger(__name__)
CHECKLIST_BASE_URL = "https://ebird.org/checklist/"
CHECKLIST_ID = re.compile(r"S[0-9]{1,32}")
CHECKLIST_API = "https://api.ebird.org/v2/product/checklist/view"
_BATCH_TIMEOUT = 20


async def fetch_checklists_async(
    sub_ids: list[str], api_key: str, timeout: int = 10,
) -> dict[str, dict]:
    """Retrieve each checklist once and omit unavailable responses."""
    checklists = {}
    active = asyncio.Semaphore(8)
    async with aiohttp.ClientSession(
        headers={"X-eBirdApiToken": api_key},
        timeout=aiohttp.ClientTimeout(total=timeout),
    ) as session:

        async def fetch(sub_id):
            async with active:
                try:
                    async with session.get(
                        f"{CHECKLIST_API}/{sub_id}", allow_redirects=False,
                    ) as response:
                        if response.status != 200:
                            logger.warning("Checklist %s returned HTTP %s", sub_id, response.status)
                            return
                        checklist = await response.json()
                        if isinstance(checklist, dict):
                            checklists[sub_id] = checklist
                            return
                        logger.warning("Checklist %s returned an unexpected payload", sub_id)
                except (aiohttp.ClientError, TimeoutError, ValueError) as error:
                    logger.warning("Checklist %s lookup failed (%s)", sub_id, type(error).__name__)
        try:
            async with asyncio.timeout(_BATCH_TIMEOUT):
                await asyncio.gather(*(fetch(sub_id) for sub_id in sub_ids))
        except TimeoutError:
            logger.warning("Checklist enrichment reached its batch timeout")
    return checklists
