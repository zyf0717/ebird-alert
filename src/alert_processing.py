"""Prepare one batch of sightings for all delivery destinations."""

import asyncio
import logging
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

import pandas as pd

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


def prepare_alerts(alerts: list[dict]) -> dict:
    """Consolidate sightings and gather durations for each distinct checklist."""
    species = consolidate_alerts(alerts)
    sub_ids = list(
        dict.fromkeys(
            obs["subId"]
            for alert in species
            for obs in alert["observations"]
            if CHECKLIST_ID.fullmatch(obs["subId"] or "")
        )
    )
    durations = asyncio.run(fetch_durations_async(sub_ids)) if sub_ids else {}
    return {"species": species, "durations": durations}
