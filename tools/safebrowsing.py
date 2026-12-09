"""Google Safe Browsing v4 lookups for the citizen link check. Passive: it asks Google about URLs, it never visits them.

- No API key -> `checked=False` (not an error; the caller says the check was not run).
- Network or API errors -> `checked=False` with `error` set. Never raises.
- The key travels only in the query string of the request. Error text carries the exception type or the
  HTTP status, never the URL, so the key cannot leak into logs or responses.
"""

from __future__ import annotations

import asyncio
import logging

import httpx
from pydantic import BaseModel, Field

from agents.core import get_settings

log = logging.getLogger("kavach.safebrowsing")

ENDPOINT = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
THREAT_TYPES: tuple[str, ...] = (
    "MALWARE",
    "SOCIAL_ENGINEERING",
    "UNWANTED_SOFTWARE",
    "POTENTIALLY_HARMFUL_APPLICATION",
)
BATCH_SIZE = 500  # entries per request, well under the API limit
ATTEMPTS = 3
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_CLIENT = {"clientId": "kavach", "clientVersion": "0.1.0"}


class SafeBrowsingResult(BaseModel):
    checked: bool = False
    threats: dict[str, list[str]] = Field(default_factory=dict)  # url -> threat types
    error: str | None = None


def _batches(urls: list[str]) -> list[list[str]]:
    return [urls[i : i + BATCH_SIZE] for i in range(0, len(urls), BATCH_SIZE)]


def _body(batch: list[str]) -> dict:
    return {
        "client": _CLIENT,
        "threatInfo": {
            "threatTypes": list(THREAT_TYPES),
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": u} for u in batch],
        },
    }


async def _post(client: httpx.AsyncClient, key: str, batch: list[str]) -> tuple[dict | None, str | None]:
    """One batch with retries. Returns (json, error). The error text never contains the key."""
    last = "unknown error"
    for attempt in range(ATTEMPTS):
        try:
            resp = await client.post(ENDPOINT, params={"key": key}, json=_body(batch))
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        else:
            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    return None, "invalid JSON from Safe Browsing"
                return (data if isinstance(data, dict) else {}), None
            last = f"HTTP {resp.status_code}"
            if resp.status_code not in RETRY_STATUSES:
                return None, last
        if attempt < ATTEMPTS - 1:
            await asyncio.sleep(1.0 * (2**attempt))
    return None, last


async def check_urls(urls: list[str]) -> SafeBrowsingResult:
    """Ask Safe Browsing about each URL. Only `threatMatches` for the four threat types are requested."""
    settings = get_settings()
    key = settings.google_safe_browsing_api_key
    unique = list(dict.fromkeys(u.strip() for u in urls if u and u.strip()))
    if not key:
        return SafeBrowsingResult(checked=False)
    if not unique:
        return SafeBrowsingResult(checked=True)

    threats: dict[str, list[str]] = {}
    try:
        async with httpx.AsyncClient(timeout=settings.http_timeout_s) as client:
            for batch in _batches(unique):
                data, error = await _post(client, key, batch)
                if error is not None or data is None:
                    log.warning("safe browsing lookup failed (%s)", error)
                    return SafeBrowsingResult(checked=False, error=error or "lookup failed")
                for match in data.get("matches", []) or []:
                    url = str((match.get("threat") or {}).get("url", ""))
                    kind = str(match.get("threatType", "UNKNOWN"))
                    if url:
                        kinds = threats.setdefault(url, [])
                        if kind not in kinds:
                            kinds.append(kind)
    except Exception as exc:  # noqa: BLE001 - the check must never raise; keep the type only
        log.warning("safe browsing lookup crashed (%s)", type(exc).__name__)
        return SafeBrowsingResult(checked=False, error=type(exc).__name__)
    return SafeBrowsingResult(checked=True, threats=threats)
