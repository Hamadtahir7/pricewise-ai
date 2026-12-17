"""Optional Resend API delivery; every alert is also stored in the local inbox."""
from __future__ import annotations

import logging
import httpx

logger = logging.getLogger(__name__)


async def send_price_drop_email(to: str, name: str, target: float, current: float, currency: str, config: dict) -> str:
    if not config.get("RESEND_API_KEY") or not config.get("EMAIL_FROM"):
        return "disabled"
    try:
        async with httpx.AsyncClient(timeout=config.get("HTTP_TIMEOUT", 10)) as client:
            response = await client.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {config['RESEND_API_KEY']}"},
                json={"from": config["EMAIL_FROM"], "to": [to], "subject": f"Price drop alert: {name}",
                      "text": f"{name} is now {currency} {current:.2f}, meeting your target of {currency} {target:.2f}. Open PriceWise to check the retailer offer."})
            response.raise_for_status()
        return "sent"
    except (httpx.HTTPError, ValueError):
        logger.warning("Email delivery failed; the notification remains in the application inbox.")
        return "failed"
