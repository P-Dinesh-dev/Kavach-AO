"""Operator alerts. Telegram only, and only when both the bot token and the chat id are set;
otherwise `notify` is a no-op that returns False."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import httpx

from agents.core.settings import Settings, get_settings

log = logging.getLogger("kavach.alerts")
TELEGRAM_API = "https://api.telegram.org"


def format_message(verdict: Mapping[str, Any], scan: Mapping[str, Any]) -> str:
    domain = scan.get("domain") or "unknown site"
    level = verdict.get("level") or "unknown"
    risk = verdict.get("risk_score")
    risk_txt = f" (risk {risk}/100)" if risk is not None else ""
    lines = [
        f"Kavach alert: {domain} is {level}{risk_txt}",
        str(verdict.get("headline") or ""),
    ]
    if scan.get("id"):
        lines.append(f"Scan {scan['id']}")
    return "\n".join(line for line in lines if line)


async def notify(
    verdict: Mapping[str, Any], scan: Mapping[str, Any], *, settings: Settings | None = None
) -> bool:
    """Send one Telegram message. Returns True when it was sent. Never raises."""
    s = settings if settings is not None else get_settings()
    if not (s.telegram_bot_token and s.telegram_chat_id):
        return False
    url = f"{TELEGRAM_API}/bot{s.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                url,
                json={"chat_id": s.telegram_chat_id, "text": format_message(verdict, scan),
                      "disable_web_page_preview": True},
            )
            resp.raise_for_status()
    except Exception as e:  # noqa: BLE001 - alerting must never break a scan; the URL holds the token
        log.warning("telegram alert failed (%s)", type(e).__name__)
        return False
    return True
