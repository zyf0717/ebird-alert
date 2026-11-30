"""Prepare one batch of sightings for all delivery destinations."""

import asyncio
import logging
import math
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

import pandas as pd

from .fetch_checklists import fetch_checklists_async
from .fetch_duration import CHECKLIST_ID, fetch_durations_async

logger = logging.getLogger(__name__)


# Load species rarity data
def load_rarity_data() -> Dict[str, float]:
    """
    Load species rarity data from CSV.

    Returns:
        Dictionary mapping species name to frequency (lower = rarer)
    """
    rarity_file = Path(__file__).parent.parent / "data" / "species_rarity.csv"

    if not rarity_file.exists():
        logger.warning("Rarity data file not found at %s", rarity_file)
        return {}

    try:
        df = pd.read_csv(rarity_file)
        rarity_dict = dict(zip(df["species"], df["frequency"]))
        logger.info("Loaded rarity data for %d species", len(rarity_dict))
        return rarity_dict
    except Exception as e:
        logger.error("Failed to load rarity data: %s", e)
        return {}


# Load rarity data once at module import
SPECIES_RARITY = load_rarity_data()


def consolidate_alerts(alerts: List[Dict]) -> List[Dict]:
    """
    Consolidate alerts by species only and sort by rarity.

    Args:
        alerts: List of alert dictionaries

    Returns:
        List of consolidated alerts (one per species), sorted by rarity (rarest first)
    """
    # Group by species
    grouped = defaultdict(list)

    for alert in alerts:
        key = alert["comName"]
        grouped[key].append(alert)

    # Create consolidated alerts
    consolidated = []
    for group in grouped.values():
        # Use the first alert as the base
        base_alert = group[0].copy()

        # Collect unique locations and all observations
        locations = []
        observations = []
        for alert in group:
            if alert.get("locName") not in locations:
                locations.append(alert.get("locName"))

            obs_info = {
                "locName": alert.get("locName"),
                "obsDt": alert.get("obsDt"),
                "howMany": alert.get("howMany"),
                "subId": alert.get("subId"),
                "speciesCode": alert.get("speciesCode"),
                "obsId": alert.get("obsId"),
                "hasRichMedia": alert.get("hasRichMedia"),
                "userDisplayName": alert.get("userDisplayName") or "Anonymous",
            }
            observations.append(obs_info)

        base_alert["locations"] = locations
        base_alert["observations"] = observations
        consolidated.append(base_alert)

    # Sort by rarity (lower frequency = rarer = appears first)
    # Species not in rarity data get 0 (appear first - likely vagrants/rarities)
    unknown_species = [
        a["comName"] for a in consolidated if a["comName"] not in SPECIES_RARITY
    ]
    if unknown_species:
        logger.info(
            "Species not in rarity data (will appear first): %s",
            ", ".join(unknown_species),
        )

    consolidated.sort(key=lambda x: SPECIES_RARITY.get(x["comName"], 0))

    return consolidated


def _checklist_duration(checklist):
    hours = checklist.get("durationHrs")
    if isinstance(hours, (int, float)) and math.isfinite(hours) and hours > 0:
        return f"PT{round(hours * 60)}M"
    return None


def checklist_observation(checklist, species_code, obs_id):
    records = checklist.get("obs")
    if not isinstance(records, list):
        return {}
    candidates = [
        item for item in records
        if isinstance(item, dict) and item.get("speciesCode") == species_code
    ]
    if obs_id:
        return next((item for item in candidates if item.get("obsId") == obs_id), {})
    return candidates[0] if len(candidates) == 1 else {}


def has_photo(observation):
    counts = observation.get("mediaCounts")
    count = counts.get("P") if isinstance(counts, dict) else None
    return type(count) is int and count > 0


async def _fetch_checklist_details(sub_ids, api_key):
    checklists = await fetch_checklists_async(sub_ids, api_key) if api_key else {}
    durations = {sub_id: _checklist_duration(data) for sub_id, data in checklists.items()}
    missing = [sub_id for sub_id in sub_ids if sub_id not in checklists]
    if missing:
        durations.update(await fetch_durations_async(missing))
    return checklists, durations


def prepare_alerts(alerts: list[dict], *, checklist_api_key: str | None = None) -> dict:
    """Consolidate sightings and enrich each distinct checklist."""
    species = consolidate_alerts(alerts)
    sub_ids = list(
        dict.fromkeys(
            obs["subId"]
            for alert in species
            for obs in alert["observations"]
            if CHECKLIST_ID.fullmatch(obs["subId"] or "")
        )
    )
    checklists, durations = (
        asyncio.run(_fetch_checklist_details(sub_ids, checklist_api_key)) if sub_ids else ({}, {})
    )
    for alert in species:
        for obs in alert["observations"]:
            match = checklist_observation(
                checklists.get(obs["subId"], {}), obs["speciesCode"], obs["obsId"]
            )
            obs["hasPhoto"] = has_photo(match)
            comment = match.get("comments")
            if isinstance(comment, str) and comment.strip():
                obs["comment"] = comment.strip()
    return {"species": species, "durations": durations}
