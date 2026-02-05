#!/usr/bin/env python3
"""
Telegram Notification Module
Sends eBird alert messages to a Telegram chat.
"""

import logging
import os
from collections import defaultdict
from typing import Dict, List

import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)


def consolidate_alerts(alerts: List[Dict]) -> List[Dict]:
    """
    Consolidate alerts by species only.

    Args:
        alerts: List of alert dictionaries

    Returns:
        List of consolidated alerts (one per species)
    """
    # Group by species
    grouped = defaultdict(list)

    for alert in alerts:
        key = alert["comName"]
        grouped[key].append(alert)

    # Create consolidated alerts
    consolidated = []
    for comName, group in grouped.items():
        # Use the first alert as the base
        base_alert = group[0].copy()

        # Collect unique locations and all observations
        locations = []
        observations = []
        for alert in group:
            if alert["locName"] not in locations:
                locations.append(alert["locName"])

            obs_info = {
                "obsDt": alert["obsDt"],
                "howMany": alert.get("howMany"),
                "subId": alert.get("subId"),
                "locName": alert["locName"],
                "hasRichMedia": alert.get("hasRichMedia"),
            }
            observations.append(obs_info)

        base_alert["locations"] = locations
        base_alert["observations"] = observations
        consolidated.append(base_alert)

    return consolidated


def format_consolidated_message(alerts: List[Dict]) -> str:
    """
    Format all alerts into a single consolidated message.

    Args:
        alerts: List of consolidated alert dictionaries

    Returns:
        Formatted message string
    """
    if not alerts:
        return ""

    message = f"🔔 *New eBird Alerts* ({len(alerts)} species)\n\n"

    for alert in alerts:
        message += f"🐦 *{alert['comName']}*\n"

        # Show locations
        locations = alert.get("locations", [alert["locName"]])
        if len(locations) == 1:
            message += f"📍 Location: {locations[0]}\n"
        else:
            message += f"📍 Locations: {', '.join(locations)}\n"

        # Show observation details
        observations = alert.get("observations", [])

        if len(observations) == 1:
            obs = observations[0]
            obs_line = ""
            if obs.get("subId"):
                obs_line += (
                    f"🔗 \\[[link](https://ebird.org/checklist/{obs['subId']})] "
                )
            obs_line += f"{obs['obsDt']}"
            if obs.get("howMany"):
                obs_line += f" ({obs['howMany']})"
            if obs.get("hasRichMedia"):
                obs_line += " 📷"
            message += obs_line + "\n"
        else:
            message += f"{len(observations)} observations\n"
            for obs in observations:
                obs_line = ""
                if obs.get("subId"):
                    obs_line += (
                        f"🔗 \\[[link](https://ebird.org/checklist/{obs['subId']})] "
                    )
                obs_line += f"{obs['obsDt']}"
                if obs.get("howMany"):
                    obs_line += f" ({obs['howMany']})"
                if obs.get("hasRichMedia"):
                    obs_line += " 📷"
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

    # Consolidate alerts by species and location
    consolidated_alerts = consolidate_alerts(alerts)
    logger.info(
        f"Consolidated {len(alerts)} alerts into {len(consolidated_alerts)} unique species combinations"
    )

    # Format into a single message
    message = format_consolidated_message(consolidated_alerts)

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }

    try:
        logger.info(
            f"Sending consolidated alert with {len(consolidated_alerts)} species"
        )
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()
        logger.info("Successfully sent consolidated alert to Telegram")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to send alert: {e}")
        if hasattr(e, "response") and e.response is not None:
            try:
                error_data = e.response.json()
                logger.error(f"Error details: {error_data.get('description')}")
            except:
                pass
        return False
