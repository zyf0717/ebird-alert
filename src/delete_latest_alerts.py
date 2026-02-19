#!/usr/bin/env python3
"""
Delete the most-recently inserted batch of alerts from the database.

Finds the latest `lastUpdated` timestamp and removes every row that carries it,
which corresponds to all records written in the last run.
"""

import sqlite3
import sys


def delete_latest_alerts(db_path="data/ebird_alerts.db"):
    """Delete all alerts sharing the most recent lastUpdated timestamp."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Find the most recent lastUpdated value
        cursor.execute("SELECT MAX(lastUpdated) FROM alerts")
        row = cursor.fetchone()
        latest_ts = row[0] if row else None

        if not latest_ts:
            print("No alerts found in database")
            conn.close()
            return

        # Preview what will be deleted
        cursor.execute(
            """
            SELECT subId, speciesCode, comName, locName, obsDt
            FROM alerts
            WHERE lastUpdated = ?
            ORDER BY comName
            """,
            (latest_ts,),
        )
        alerts_to_delete = cursor.fetchall()

        print(
            f"Deleting {len(alerts_to_delete)} alert(s) with lastUpdated = {latest_ts}:"
        )
        for subId, speciesCode, comName, locName, obsDt in alerts_to_delete:
            print(f"  - {comName} at {locName} ({obsDt})")

        cursor.execute("DELETE FROM alerts WHERE lastUpdated = ?", (latest_ts,))
        conn.commit()
        print(f"\n✅ Successfully deleted {len(alerts_to_delete)} alert(s)")

        cursor.execute("SELECT COUNT(*) FROM alerts")
        remaining = cursor.fetchone()[0]
        print(f"Remaining alerts in database: {remaining}")

        conn.close()

    except sqlite3.Error as e:
        print(f"❌ Database error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    delete_latest_alerts()
