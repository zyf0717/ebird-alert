#!/usr/bin/env python3
"""
Telegram Notification Module
Sends eBird alert messages to a Telegram chat.
"""

import asyncio
import logging
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd
import requests
from dotenv import load_dotenv

from .fetch_duration import fetch_durations_async, parse_iso_duration

# Load environment variables
load_dotenv()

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
    for _, group in grouped.items():
        # Use the first alert as the base
        base_alert = group[0].copy()

        # Collect unique locations and all observations
        locations = []
        observations = []
        for alert in group:
            if alert.get("locName") not in locations:
                locations.append(alert.get("locName"))

            obs_info = {
                "obsDt": alert.get("obsDt"),
                "howMany": alert.get("howMany"),
                "subId": alert.get("subId"),
                "hasRichMedia": alert.get("hasRichMedia"),
                "userDisplayName": alert.get("userDisplayName", "Anonymous"),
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


def format_consolidated_message(
    alerts: List[Dict], durations: Dict[str, str | None] | None = None
) -> str:
    """
    Format all alerts into a single consolidated message.

    Args:
        alerts: List of consolidated alert dictionaries
        durations: Pre-fetched mapping of subId -> ISO duration string (or None)

    Returns:
        Formatted message string
    """
    if not alerts:
        return ""

    message = ""

    for alert in alerts:
        # Aggregate counts across all observations for this species
        counts = [
            obs["howMany"]
            for obs in alert.get("observations", [])
            if obs.get("howMany") is not None
        ]
        if counts and max(counts) > 1:
            lo, hi = min(counts), max(counts)
            count_str = f" ({lo}\u2013{hi})" if lo != hi else f" ({lo})"
        else:
            count_str = ""

        message += f"🐦 *{alert['comName']}*{count_str}\n"

        # Show locations
        locations = alert["locations"]
        if len(locations) == 1:
            message += f"📍 {locations[0]}\n"
        else:
            message += f"📍 Locations: {', '.join(locations)}\n"

        # Show observation details
        observations = alert.get("observations", [])

        for obs in observations:
            obs_line = "📅 "
            sub_id = obs.get("subId")

            obs_dt_str = obs.get("obsDt", "")
            try:
                start_dt = datetime.strptime(obs_dt_str, "%Y-%m-%d %H:%M")
                start_fmt = start_dt.strftime("%b %-d | %H:%M")
            except (ValueError, TypeError):
                obs_line += obs_dt_str
                start_dt = None
                start_fmt = None

            if start_dt is not None:
                iso_dur = (durations or {}).get(sub_id) if sub_id else None
                td = parse_iso_duration(iso_dur) if iso_dur else None
                if td is not None:
                    end_fmt = (start_dt + td).strftime("%H:%M")
                    obs_line += f"{start_fmt}\u2013{end_fmt}"
                else:
                    obs_line += start_fmt

            if sub_id:
                obs_line += f" | [{obs.get('userDisplayName')}](https://ebird.org/checklist/{sub_id})"

            if obs.get("hasRichMedia"):
                obs_line += " | \U0001f4f7"
            message += obs_line + "\n"

        message += "\n"

    return message.strip()


def send_alerts(alerts: List[Dict]) -> bool:
    """
    Send consolidated alerts to Telegram chat in a single message.

    Args:
        alerts: List of alert dictionaries

    Returns:
        True if message sent successfully, False otherwise
    """
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not bot_token or not chat_id:
        logger.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not found in environment")
        return False

    if not alerts:
        logger.info("No alerts to send")
        return True

    # Consolidate alerts by species and sort by rarity
    consolidated_alerts = consolidate_alerts(alerts)
    logger.info(
        "Consolidated %d alerts into %d unique species (sorted by rarity)",
        len(alerts),
        len(consolidated_alerts),
    )

    # Collect all unique checklist IDs, then fetch durations concurrently
    sub_ids = list(
        {
            obs["subId"]
            for alert in consolidated_alerts
            for obs in alert.get("observations", [])
            if obs.get("subId")
        }
    )
    durations: Dict[str, str | None] = {}
    if sub_ids:
        try:
            durations = asyncio.run(fetch_durations_async(sub_ids))
        except Exception as e:
            logger.warning("Failed to fetch checklist durations: %s", e)

    # Format into a single message
    message = format_consolidated_message(consolidated_alerts, durations)

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }

    try:
        logger.info(
            "Sending consolidated alert with %d species", len(consolidated_alerts)
        )
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()
        logger.info("Successfully sent consolidated alert to Telegram")
        return True
    except requests.exceptions.RequestException as e:
        logger.error("Failed to send alert: %s", e)
        if hasattr(e, "response") and e.response is not None:
            try:
                error_data = e.response.json()
                logger.error("Error details: %s", error_data.get("description"))
            except Exception:
                pass
        return False
