"""List failed jobs and make one parked destination eligible for retry."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .delivery_store import (
    DB_PATH,
    delivery_database,
    next_chunk,
    pending_jobs,
    retry_failed_job,
    run_lock,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    retry = commands.add_parser("retry")
    retry.add_argument("batch", type=int)
    retry.add_argument("destination", choices=("telegram", "discord"))
    args = parser.parse_args(argv)

    if not args.db.is_file():
        print("No alert database found", file=sys.stderr)
        return 1
    try:
        with run_lock(args.db) as acquired:
            if not acquired:
                print("Another delivery run holds the database lock", file=sys.stderr)
                return 1
            with delivery_database(args.db) as db:
                if args.command == "retry":
                    if retry_failed_job(db, args.batch, args.destination):
                        print("Retry queued for the next cron run")
                        return 0
                    print(
                        "No parked job matches the requested batch and destination",
                        file=sys.stderr,
                    )
                    return 1
                for job in pending_jobs(db):
                    chunk = next_chunk(db, job["id"])
                    if chunk and chunk["error"]:
                        state = "parked" if chunk["retry_at"] is None else "retry scheduled"
                        print(f'{job["batch_id"]} {job["destination"]} {state} {chunk["error"]}')
    except (OSError, sqlite3.Error) as error:
        print(f"Unable to open delivery queue: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
