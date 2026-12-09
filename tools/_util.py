"""Shared helpers for the tools package: host parsing, disk cache, retrying GET."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from agents.core import get_settings

log = logging.getLogger("kavach.tools")

RETRY_BACKOFF_S = 2.0
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})

# Second-level labels that sit under a country code in India: "wb.gov.in", "ndmc.gov.in", "x.ac.in".
_SECOND_LEVEL = frozenset({"gov", "nic", "ac", "edu", "res", "org", "co", "net", "firm", "gen", "ind"})
_IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def host_of(value: str) -> str:
    """Lower-case hostname from a URL or a bare domain. Empty string when there is none."""
    v = (value or "").strip()
    if not v:
        return ""
    if "://" not in v:
        v = "http://" + v
    try:
        return (urlsplit(v).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def registrable_host(value: str) -> str:
    """Approximate registrable domain (eTLD+1). "health.wb.gov.in" -> "wb.gov.in", "www.nic.in" -> "nic.in"."""
    host = host_of(value)
    if host.startswith("www."):
        host = host[4:]
    if not host or _IPV4.match(host):
        return host
    parts = host.split(".")
    if len(parts) >= 3 and parts[-1] == "in" and parts[-2] in _SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def cache_file(tool: str, key: str) -> Path:
    """Path of a JSON cache entry under settings.cache_dir/<tool>/<key>.json."""
    folder = get_settings().cache_dir / tool
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{key}.json"


def cache_read(path: Path, max_age_s: float) -> Any | None:
    """Return cached JSON if the file is younger than max_age_s, else None."""
    try:
        if time.time() - path.stat().st_mtime > max_age_s:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cache_write(path: Path, obj: Any) -> None:
    """Atomically write JSON. Cache failures are logged, never raised."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("cache write failed for %s: %s", path, exc)


async def get_retrying(
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: float,  # noqa: ASYNC109
    retries: int = 2,
    follow: bool = True,
) -> tuple[httpx.Response | None, str | None]:
    """GET with retries on timeouts, connection errors and retryable statuses.

    Returns (response, error). Never raises for network problems. A non-retryable
    4xx/5xx response is returned together with an error string.
    """
    last_error = "unknown error"
    for attempt in range(retries + 1):
        retry = False
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=follow) as client:
                resp = await client.get(url, params=params)
            if resp.status_code in RETRY_STATUSES and attempt < retries:
                last_error = f"HTTP {resp.status_code}"
                retry = True
            elif resp.status_code >= 400:
                return resp, f"HTTP {resp.status_code}"
            else:
                return resp, None
        except httpx.TimeoutException:
            last_error = "timeout"
            retry = True
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            retry = True
        if retry and attempt < retries:
            await asyncio.sleep(RETRY_BACKOFF_S * (2**attempt))
    return None, last_error
