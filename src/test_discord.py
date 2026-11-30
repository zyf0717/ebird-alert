"""Post a synthetic message using the test webhook in a dedicated dotenv file."""

import argparse
import sys
from pathlib import Path

from dotenv import dotenv_values

from .delivery_http import DeliveryError
from .discord_notifier import send_message, webhook_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("env_file", type=Path, help="dotenv file for a Discord test channel")
    args = parser.parse_args(argv)
    config = dotenv_values(args.env_file, interpolate=False)
    url = (config.get("DISCORD_WEBHOOK_URL") or "").strip()
    if webhook_id(url) is None:
        print("Set DISCORD_WEBHOOK_URL in the test dotenv file", file=sys.stderr)
        return 1
    try:
        message_id = send_message(url, {
            "content": "**eBird Alerts delivery test**\nThis is a synthetic message.",
            "allowed_mentions": {"parse": []},
            "flags": 4,
        })
    except DeliveryError as error:
        print(f"Discord delivery failed: {error}", file=sys.stderr)
        return 1
    print(f"Discord confirmed message {message_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
