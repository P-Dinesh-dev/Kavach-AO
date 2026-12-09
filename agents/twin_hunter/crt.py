"""Brand-wide certificate-log lookup (crt.sh `%brand%` query). Passive: public CT logs only.

`tools.crtsh.cert_names` only answers domain queries (`%.domain`), so this small helper asks for
every certificate whose name contains the brand. Network errors are returned, never raised.
"""

from __future__ import annotations

import asyncio
import json

import httpx

CRT_TIMEOUT_S = 60.0
CRT_RETRIES = 2
CRT_BACKOFF_S = 1.0  # doubled per retry
_HEADERS = {"User-Agent": "Kavach-research/0.1 (public certificate-log lookup)", "Accept": "application/json"}


def crt_url(brand: str) -> str:
    """crt.sh query for every certificate whose name contains the brand."""
    return f"https://crt.sh/?q=%25{brand}%25&output=json"


def parse_crt_json(payload: str) -> list[str]:
    """Unique host names from crt.sh JSON (`common_name` and newline-separated `name_value`)."""
    rows = json.loads(payload) if payload.strip() else []
    names: list[str] = []
    seen: set[str] = set()
    for row in rows:
        values = [row.get("common_name") or "", *str(row.get("name_value") or "").split("\n")]
        for value in values:
            name = value.strip().lower()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


async def brand_cert_names(brand: str, *, client: httpx.AsyncClient | None = None) -> tuple[list[str], str | None]:
    """Return (host names, error). `error` is set when crt.sh could not be read: that is NOT clean."""
    url = crt_url(brand)
    own_client = client is None
    http = client or httpx.AsyncClient(timeout=CRT_TIMEOUT_S, headers=_HEADERS)
    last_error = "unknown error"
    try:
        for attempt in range(CRT_RETRIES + 1):
            try:
                resp = await http.get(url)
                if resp.status_code == 200:
                    return parse_crt_json(resp.text), None
                last_error = f"HTTP {resp.status_code}"
            except (httpx.HTTPError, ValueError) as e:  # timeouts, DNS, bad JSON
                last_error = f"{type(e).__name__}: {str(e)[:120]}"
            if attempt < CRT_RETRIES:
                await asyncio.sleep(CRT_BACKOFF_S * 2**attempt)
        return [], f"crt.sh unreachable after {CRT_RETRIES + 1} tries ({last_error})"
    finally:
        if own_client:
            await http.aclose()
