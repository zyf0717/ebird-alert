# #!/usr/bin/env python3
# """
# Telegram Notification Module
# Sends eBird alert messages to a Telegram chat.
# """

# import logging
# import os
# from typing import Dict, List

# import requests

# logger = logging.getLogger(__name__)


# def format_alert_message(alert: Dict) -> str:
#     """Format a single alert into a Telegram message."""
#     message = f"🐦 *{alert['comName']}* _{alert['sciName']}_\n"
#     message += f"📍 {alert['locName']}\n"
#     message += f"📅 {alert['obsDt']}\n"

#     if alert.get("howMany"):
#         message += f"🔢 Count: {alert['howMany']}\n"

#     # Add eBird link if available
#     if alert.get("subId"):
#         message += f"🔗 [View on eBird](https://ebird.org/checklist/{alert['subId']})"

#     return message


# def send_alerts(alerts: List[Dict]) -> bool:
#     """
#     Send alerts to Telegram chat.

#     Args:
#         alerts: List of alert dictionaries

#     Returns:
#         True if all messages sent successfully, False otherwise
#     """
#     bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
#     chat_id = os.getenv("TELEGRAM_CHAT_ID")

#     if not bot_token or not chat_id:
#         logger.error("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not found in environment")
#         return False

#     url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

#     success_count = 0
#     for alert in alerts:
#         message = format_alert_message(alert)

#         payload = {
#             "chat_id": chat_id,
#             "text": message,
#             "parse_mode": "Markdown",
#             "disable_web_page_preview": True,
#         }

#         try:
#             response = requests.post(url, json=payload, timeout=10)
#             response.raise_for_status()
#             success_count += 1
#             logger.debug(f"Sent alert for {alert['comName']}")
#         except requests.exceptions.RequestException as e:
#             logger.error(f"Failed to send alert for {alert['comName']}: {e}")

#     logger.info(f"Sent {success_count}/{len(alerts)} alerts to Telegram")
#     return success_count == len(alerts)
