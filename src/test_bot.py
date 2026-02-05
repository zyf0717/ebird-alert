#!/usr/bin/env python3
"""
Test script to send a message using the Telegram bot.
"""

import os
import sys

import requests
from dotenv import load_dotenv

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

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "Markdown",
    }

    try:
        print(f"📤 Sending test message to {chat_id}...")
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()

        result = response.json()
        if result.get("ok"):
            print("✅ Message sent successfully!")
            print(f"Message ID: {result['result']['message_id']}")
            return True
        else:
            print(f"❌ Failed to send message: {result.get('description')}")
            return False

    except requests.exceptions.RequestException as e:
        print(f"❌ Error sending message: {e}")
        if hasattr(e, "response") and e.response is not None:
            try:
                error_data = e.response.json()
                print(f"Error details: {error_data.get('description')}")
            except:
                pass
        return False


if __name__ == "__main__":
    # Get chat_id from environment or command line
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if len(sys.argv) > 1:
        chat_id = sys.argv[1]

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
