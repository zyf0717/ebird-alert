#!/usr/bin/env python3
"""
Delete random alerts from the database for testing.
"""

import sqlite3
import sys


def delete_random_alerts(db_path="data/ebird_alerts.db", count=2):
    """Delete latest alerts from the database."""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Get latest alerts
        cursor.execute(
            """
            SELECT subId, speciesCode, comName, locName, obsDt
            FROM alerts
            ORDER BY lastUpdated DESC
            LIMIT ?
            """,
            (count,)
        )
        
        alerts_to_delete = cursor.fetchall()
        
        if not alerts_to_delete:
            print("No alerts found in database")
            conn.close()
            return
        
        print(f"Deleting {len(alerts_to_delete)} alerts:")
        for alert in alerts_to_delete:
            subId, speciesCode, comName, locName, obsDt = alert
            print(f"  - {comName} at {locName} ({obsDt})")
            
            cursor.execute(
                "DELETE FROM alerts WHERE subId = ? AND speciesCode = ?",
                (subId, speciesCode)
            )
        
        conn.commit()
        print(f"\n✅ Successfully deleted {len(alerts_to_delete)} alerts")
        
        # Show remaining count
        cursor.execute("SELECT COUNT(*) FROM alerts")
        remaining = cursor.fetchone()[0]
        print(f"Remaining alerts in database: {remaining}")
        
        conn.close()
        
    except sqlite3.Error as e:
        print(f"❌ Database error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    count = 2
    if len(sys.argv) > 1:
        try:
            count = int(sys.argv[1])
        except ValueError:
            print("Usage: python delete_random_alerts.py [count]")
            sys.exit(1)
    
    delete_random_alerts(count=count)
