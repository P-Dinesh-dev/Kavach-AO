"""Kavach citizen bot on the raw Telegram Bot API (long polling over httpx; no extra package).

Commands: /start, /check <url>. Any message containing an http(s) link gets the same check.
Run with `scripts/py -m apps.telegram_bot`. With no TELEGRAM_BOT_TOKEN in settings, it prints a note and exits 0.

Privacy: the bot never logs message text. It logs only the host of a link, the verdict, and error type names.
Errors are logged by type name, because httpx messages include the request URL, which holds the bot token.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from agents.core import Settings, get_settings
from apps.api.kavach_api.check import CheckError, RateLimiter, check_link
from apps.api.kavach_api.store import Store, open_store

log = logging.getLogger("kavach.telegram_bot")

API = "https://api.telegram.org"
POLL_TIMEOUT_S = 25
RETRY_DELAY_S = 5.0
MAX_REPLY = 4000
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)

START_TEXT = (
    "Kavach checks Indian government, NIC, college and university websites for signs of hacking "
    "(gambling or spam pages) and for fake look-alike copies.\n\n"
    "Send /check followed by a link, or just paste a link. For example:\n"
    "/check https://incometax.gov.in\n\n"
    "Kavach is passive. It reads public pages the way a search engine does. It never logs in, "
    "never tests for holes and never submits forms."
)
HELP_TEXT = "Send /check <link>, or paste a link. Try /start to learn what Kavach does."
WAIT_TEXT = "You have sent several checks in a minute. Please wait a little and try again."
NEED_LINK_TEXT = "Send /check followed by the link, for example: /check https://example.gov.in"

HEADLINES = {
    "compromised": "HACKED. This site shows signs of a hack.",
    "dangerous": "DANGEROUS. Do not open this link.",
    "lookalike": "FAKE COPY. This imitates an official site.",
    "official": "OFFICIAL. An Indian government or education domain. No problems found in a quick check.",
    "unknown": "UNKNOWN. We could not finish the check, so we cannot say it is safe.",
    "no_known_issues": "NO KNOWN ISSUES. A quick check found nothing wrong. That is not a guarantee.",
}


class TelegramError(RuntimeError):
    """The API answered but said no (ok=false)."""


class FatalTelegramError(RuntimeError):
    """The token is rejected. Retrying will not help."""


class BotApi:
    """Only the two calls the bot needs."""

    def __init__(self, token: str, client: httpx.AsyncClient) -> None:
        self._base = f"{API}/bot{token}"
        self._client = client

    async def _call(self, method: str, payload: dict[str, Any]) -> Any:
        resp = await self._client.post(f"{self._base}/{method}", json=payload)
        if resp.status_code in (401, 404):
            raise FatalTelegramError(f"token rejected by Telegram (HTTP {resp.status_code})")
        data = resp.json()
        if not data.get("ok"):
            raise TelegramError(str(data.get("description", "unknown error"))[:200])
        return data.get("result")

    async def get_updates(self, offset: int) -> list[dict[str, Any]]:
        result = await self._call(
            "getUpdates", {"offset": offset, "timeout": POLL_TIMEOUT_S, "allowed_updates": ["message"]}
        )
        return list(result or [])

    async def send_message(self, chat_id: int, text: str) -> None:
        await self._call(
            "sendMessage",
            {"chat_id": chat_id, "text": text[:MAX_REPLY], "disable_web_page_preview": True},
        )


def format_reply(result: dict[str, Any]) -> str:
    """Plain English, no markup (the bot sends without a parse mode)."""
    verdict = str(result.get("verdict", "unknown"))
    lines = [f"{result.get('host', 'This link')}", HEADLINES.get(verdict, HEADLINES["unknown"])]
    reasons = [str(r) for r in result.get("reasons", [])][:4]
    if reasons:
        lines.append("")
        lines.extend(f"- {r}" for r in reasons)
    lines.append("")
    lines.append("Kavach only reads public pages. Checks are not a guarantee; report real problems to CERT-In.")
    return "\n".join(lines)


async def do_check(
    target: str, chat_id: int, bot: BotApi, *, store: Store, settings: Settings, limiter: RateLimiter
) -> None:
    if not limiter.allow(str(chat_id)):
        await bot.send_message(chat_id, WAIT_TEXT)
        return
    try:
        result = await check_link(target, store=store, settings=settings)
    except CheckError as e:
        await bot.send_message(chat_id, str(e))
        return
    except Exception as e:  # noqa: BLE001 - reply anyway; keep only the type name
        log.warning("check failed (%s)", type(e).__name__)
        await bot.send_message(chat_id, "The check failed unexpectedly, so we cannot say it is safe. Try again later.")
        return
    log.info("check host=%s verdict=%s", result.get("host"), result.get("verdict"))
    await bot.send_message(chat_id, format_reply(result))


async def handle_update(
    update: dict[str, Any], bot: BotApi, *, store: Store, settings: Settings, limiter: RateLimiter
) -> None:
    """Handle one Telegram update. Silent for messages that are neither a command nor a link."""
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return
    text = str(message.get("text") or "").strip()
    chat_id = (message.get("chat") or {}).get("id")
    if not text or not isinstance(chat_id, int):
        return
    command, _, rest = text.partition(" ")
    command = command.split("@", 1)[0].lower()  # /check@KavachBot -> /check
    if command in ("/start", "/help"):
        await bot.send_message(chat_id, START_TEXT if command == "/start" else HELP_TEXT)
        return
    if command == "/check":
        target = rest.strip().split(maxsplit=1)[0] if rest.strip() else ""
        if not target:
            await bot.send_message(chat_id, NEED_LINK_TEXT)
            return
        await do_check(target, chat_id, bot, store=store, settings=settings, limiter=limiter)
        return
    links = URL_RE.findall(text)
    if links:
        await do_check(links[0].rstrip(".,)"), chat_id, bot, store=store, settings=settings, limiter=limiter)


async def run(settings: Settings | None = None) -> int:
    s = settings if settings is not None else get_settings()
    token = s.telegram_bot_token.strip()
    if not token:
        print("Kavach bot: TELEGRAM_BOT_TOKEN is not set, so the bot is not running. Add the token to .env to enable it.")
        return 0
    store = await open_store(s)
    limiter = RateLimiter(limit=10, window_s=60.0)
    offset = 0
    try:
        async with httpx.AsyncClient(timeout=POLL_TIMEOUT_S + 10) as client:
            bot = BotApi(token, client)
            print("Kavach bot: polling for messages. Press Ctrl+C to stop.")
            while True:
                try:
                    updates = await bot.get_updates(offset)
                except FatalTelegramError as e:
                    print(f"Kavach bot: {e}. Check TELEGRAM_BOT_TOKEN in .env.")
                    return 1
                except (httpx.HTTPError, TelegramError) as e:
                    log.warning("polling failed (%s); retrying", type(e).__name__)
                    await asyncio.sleep(RETRY_DELAY_S)
                    continue
                for update in updates:
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                    try:
                        await handle_update(update, bot, store=store, settings=s, limiter=limiter)
                    except (httpx.HTTPError, TelegramError, FatalTelegramError) as e:
                        log.warning("reply failed (%s)", type(e).__name__)
    finally:
        await store.close()
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        return asyncio.run(run())
    except KeyboardInterrupt:
        print("Kavach bot: stopped.")
        return 0
