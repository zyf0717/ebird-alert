#!/usr/bin/env python3
"""
eBird Alert System Orchestrator
Coordinates fetching notable sightings and sending Telegram notifications.
Designed to run as a cron job.
"""

import logging
import os
import sys

from dotenv import load_dotenv

from .fetch_alerts import fetch_notable_sightings, store_alerts

# from .telegram_notifier import send_alerts

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("data/ebird_alerts.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


def main():
    """Main orchestration function."""
    load_dotenv()

    # Validate environment variables
    api_key = os.getenv("EBIRD_API_KEY")
    if not api_key:
        logger.error("EBIRD_API_KEY not found in environment variables")
        sys.exit(1)

    # Step 1: Fetch notable sightings from eBird API
    logger.info("Fetching notable sightings from eBird API")
    sightings = fetch_notable_sightings(api_key)
    if sightings is None:
        logger.error("Failed to fetch sightings")
        sys.exit(1)

    # Step 2: Store in database and get new alerts
    logger.info(f"Processing {len(sightings)} sightings")
    new_alerts = store_alerts(sightings, db_path="data/ebird_alerts.db")
    if new_alerts is None:
        logger.error("Failed to store alerts in database")
        sys.exit(1)

    # # Step 3: Send new alerts to Telegram
    # if new_alerts:
    #     logger.info(f"Found {len(new_alerts)} new alerts")
    #     success = send_alerts(new_alerts)
    #     if success:
    #         logger.info("Successfully sent alerts to Telegram")
    #     else:
    #         logger.error("Failed to send alerts to Telegram")
    #         sys.exit(1)
    # else:
    #     logger.info("No new alerts to send")


if __name__ == "__main__":
    main()
