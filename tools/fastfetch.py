"""Batch fetch client for the Go fetcher (services/fetcher-go).

`fetch_batch` posts URLs to `settings.fastfetch_url` in chunks. When the URL is empty, the service is
unreachable, or it answers with an error, the remaining URLs go through `tools.http.fetch` with bounded
concurrency, so callers always get one FetchResult per URL, in input order.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from agents.core import get_settings
from tools import http as http_tool
from tools.models import FetchResult, Profile

log = logging.getLogger("kavach.tools.fastfetch")

BATCH_SIZE = 25  # URLs per POST; the Go service accepts up to 200
MAX_BODY = 3 * 1024 * 1024  # matches tools/http.py MAX_BODY_BYTES
FALLBACK_CONCURRENCY = 8


class _Unavailable(Exception):
    """The Go service could not serve a chunk. Callers fall back to the Python fetcher."""


async def fetch_batch(urls: list[str], profile: Profile = "googlebot") -> list[FetchResult]:
    """Fetch every URL as `profile`. Returns one FetchResult per input URL, in order."""
    if not urls:
        return []
    base = (get_settings().fastfetch_url or "").strip().rstrip("/")
    results: list[FetchResult] = []
    if base:
        for start in range(0, len(urls), BATCH_SIZE):
            chunk = urls[start : start + BATCH_SIZE]
            try:
                results.extend(await _remote(base, chunk, profile))
            except _Unavailable as exc:
                log.warning("fastfetch unavailable (%s); falling back to tools.http for %d URLs", exc, len(urls) - start)
                results.extend(await _fallback(urls[start:], profile))
                return results
        return results
    return await _fallback(urls, profile)


async def _remote(base: str, chunk: list[str], profile: Profile) -> list[FetchResult]:
    payload = {"urls": chunk, "profile": profile, "max_body": MAX_BODY}
    # Politeness throttling happens on the server, so a chunk can take about 2 s per URL on one host.
    timeout = httpx.Timeout(get_settings().http_timeout_s * 2 + 2.5 * len(chunk), connect=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{base}/fetch-batch", json=payload)
    except httpx.HTTPError as exc:
        raise _Unavailable(f"{type(exc).__name__}: {exc}") from exc
    if resp.status_code != 200:
        raise _Unavailable(f"HTTP {resp.status_code}")
    try:
        items = resp.json()["results"]
        results = [FetchResult.model_validate(item) for item in items]
    except (ValueError, KeyError, TypeError) as exc:
        raise _Unavailable(f"bad response: {exc}") from exc
    if len(results) != len(chunk):
        raise _Unavailable(f"expected {len(chunk)} results, got {len(results)}")
    return results


async def _fallback(urls: list[str], profile: Profile) -> list[FetchResult]:
    sem = asyncio.Semaphore(FALLBACK_CONCURRENCY)

    async def one(url: str) -> FetchResult:
        async with sem:
            return await http_tool.fetch(url, profile)

    return list(await asyncio.gather(*(one(u) for u in urls)))
