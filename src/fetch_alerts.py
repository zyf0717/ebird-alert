#!/usr/bin/env python3
"""
eBird Notable Sightings Alert System
Fetches notable bird sightings from eBird API and stores new records in SQLite database.
Designed to run as a cron job.
"""

import logging
import sqlite3
from datetime import datetime

import requests

logger = logging.getLogger(__name__)


def fetch_notable_sightings(api_key, region="SG", max_results=100):
    """Fetch notable bird sightings from eBird API."""
    url = f"https://api.ebird.org/v2/data/obs/{region}/recent/notable"
    headers = {"X-eBirdApiToken": api_key}
    params = {"maxResults": max_results, "detail": "full"}

    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to fetch sightings: {e}")
        return None


def store_alerts(sightings, db_path="data/ebird_alerts.db"):
    """Store notable sightings in SQLite database, returning newly inserted records."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Create table if not exists
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                subId TEXT,
                speciesCode TEXT,
                comName TEXT,
                sciName TEXT,
                locId TEXT,
                locName TEXT,
                obsDt TEXT,
                howMany INTEGER,
                lat REAL,
                lng REAL,
                obsValid INTEGER,
                obsReviewed INTEGER,
                locationPrivate INTEGER,
                subnational2Code TEXT,
                subnational2Name TEXT,
                subnational1Code TEXT,
                subnational1Name TEXT,
                countryCode TEXT,
                countryName TEXT,
                userDisplayName TEXT,
                obsId TEXT,
                checklistId TEXT,
                presenceNoted INTEGER,
                hasComments INTEGER,
                firstName TEXT,
                lastName TEXT,
                hasRichMedia INTEGER,
                lastUpdated TEXT,
                PRIMARY KEY (subId, speciesCode)
            )
        """
        )

        new_alerts = []

        # Insert sightings
        for sighting in sightings:
            cursor.execute(
                """
                INSERT OR IGNORE INTO alerts
                (subId, speciesCode, comName, sciName, locId, locName, obsDt,
                 howMany, lat, lng, obsValid, obsReviewed, locationPrivate,
                 subnational2Code, subnational2Name, subnational1Code, subnational1Name,
                 countryCode, countryName, userDisplayName, obsId, checklistId,
                 presenceNoted, hasComments, firstName, lastName, hasRichMedia, lastUpdated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sighting.get("subId"),
                    sighting.get("speciesCode"),
                    sighting.get("comName"),
                    sighting.get("sciName"),
                    sighting.get("locId"),
                    sighting.get("locName"),
                    sighting.get("obsDt"),
                    sighting.get("howMany"),
                    sighting.get("lat"),
                    sighting.get("lng"),
                    sighting.get("obsValid"),
                    sighting.get("obsReviewed"),
                    sighting.get("locationPrivate"),
                    sighting.get("subnational2Code"),
                    sighting.get("subnational2Name"),
                    sighting.get("subnational1Code"),
                    sighting.get("subnational1Name"),
                    sighting.get("countryCode"),
                    sighting.get("countryName"),
                    sighting.get("userDisplayName"),
                    sighting.get("obsId"),
                    sighting.get("checklistId"),
                    sighting.get("presenceNoted"),
                    sighting.get("hasComments"),
                    sighting.get("firstName"),
                    sighting.get("lastName"),
                    sighting.get("hasRichMedia"),
                    datetime.now().astimezone().replace(microsecond=0).isoformat(),
                ),
            )

            if cursor.rowcount > 0:
                new_alerts.append(sighting)

        conn.commit()
        conn.close()

        for alert in new_alerts:
            logger.info(
                f"New alert: {alert['comName']} | {alert['locName']} | {alert['userDisplayName']} | {alert['obsDt']}"
            )

        return new_alerts

    except sqlite3.Error as e:
        logger.error(f"Database error: {e}")
        return None
