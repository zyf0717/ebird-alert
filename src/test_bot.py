#!/usr/bin/env python3
"""
Test script to send a message using the Telegram bot.
"""

import os
import sys

from dotenv import load_dotenv

if __package__:
    from .delivery_http import DeliveryError
    from .telegram_notifier import send_message
else:
    # Preserve the existing direct-script entry point.
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src.delivery_http import DeliveryError
    from src.telegram_notifier import send_message

# Load environment variables from .env file
load_dotenv()


def send_test_message(chat_id: str, message: str) -> bool:
    """
    Send a test message to a Telegram chat.

    Args:
        chat_id: The chat ID or channel username (e.g., '@channelname' or '-1001234567890')
        message: The message to send

    Returns:
        True if message sent successfully, False otherwise
    """
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        print("❌ Error: TELEGRAM_BOT_TOKEN not found in environment")
        return False

    try:
        message_id = send_message(bot_token, chat_id, {"text": message, "parse_mode": "Markdown"})
    except DeliveryError as error:
        print(f"Telegram delivery failed: {error}", file=sys.stderr)
        return False
    print(f"Telegram confirmed message {message_id}")
    return True


if __name__ == "__main__":
    chat_id = sys.argv[1] if len(sys.argv) > 1 else os.getenv("TELEGRAM_CHAT_ID")

    if not chat_id:
        print("❌ Error: TELEGRAM_CHAT_ID not found")
        print("\nUsage:")
        print("  1. Add TELEGRAM_CHAT_ID to your .env file, or")
        print("  2. Run: python test_bot.py <chat_id>")
        print("\nExample:")
        print("  python test_bot.py @mychannel")
        print("  python test_bot.py -1001234567890")
        sys.exit(1)

    # Send test message
    test_message = (
        "🧪 *Test Message*\n\nThis is a test message from the eBird Alert bot."
    )
    success = send_test_message(chat_id, test_message)

    sys.exit(0 if success else 1)
