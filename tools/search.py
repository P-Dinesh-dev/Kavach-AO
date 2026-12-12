"""Search sources: SerpAPI (Google, India) and Brave.

SerpAPI results are cached on disk for 7 days. A calendar-month counter refuses live
SerpAPI calls once SERPAPI_MONTHLY_CAP is reached, because the free plan is 250/month
across the whole project.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from agents.core import get_settings
from tools import usage as _usage
from tools._util import cache_file, cache_read, cache_write, get_retrying, host_of
from tools.models import SearchResult

log = logging.getLogger("kavach.tools.search")


def _log_call(provider: str, resp, error: str | None) -> None:
    """Usage ledger entry for one real (non-cached) request. Logging must never break a search."""
    try:
        _usage.record(provider, kind="search", ok=error is None and resp is not None,
                      headers=dict(resp.headers) if resp is not None else None)
    except Exception:  # noqa: BLE001
        pass

SERPAPI_URL = "https://serpapi.com/search.json"
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
CACHE_MAX_AGE_S = 7 * 86400
SERPAPI_MONTHLY_CAP = 230  # plan allows 250; keep a margin for manual checks

_ITEM_EXTRA_KEYS = ("rating", "reviews", "price", "date", "displayed_link", "extensions", "source")


def _cache_key(query: str, page: int, num: int, tbs: str | None = None) -> str:
    """Cache key. `tbs` only changes the key when set, so default lookups keep their old keys."""
    raw = f"{query}|{page}|{num}" + (f"|tbs={tbs}" if tbs else "")
    return hashlib.sha1(raw.encode()).hexdigest()


def _usage_path() -> Path:
    return cache_file("serpapi", "usage")


def _quota_take() -> bool:
    """Count one live SerpAPI call. Returns False (and does not count) when the monthly cap is reached."""
    month = datetime.now(UTC).strftime("%Y-%m")
    path = _usage_path()
    usage = cache_read(path, max_age_s=10**9) or {}
    if not isinstance(usage, dict) or usage.get("month") != month:
        usage = {"month": month, "calls": 0}
    if usage["calls"] >= SERPAPI_MONTHLY_CAP:
        return False
    usage["calls"] += 1
    cache_write(path, usage)
    return True


def _rich_line(item: dict) -> str:
    """Flatten SerpAPI rich-snippet pieces into one line, e.g. "Free · Android · Game"."""
    parts: list[str] = []
    rich = item.get("rich_snippet") or {}
    for block_name in ("top", "bottom"):
        block = rich.get(block_name) or {}
        detected = block.get("detected_extensions") or {}
        parts.extend(str(v) for v in detected.values() if isinstance(v, str | int | float))
        parts.extend(str(e) for e in (block.get("extensions") or []))
    parts.extend(str(e) for e in (item.get("extensions") or []) if isinstance(e, str))
    unique: list[str] = []
    for part in parts:
        if part and part not in unique:
            unique.append(part)
    return " · ".join(unique)


def _serp_item(query: str, item: dict, rank: int) -> SearchResult:
    extra: dict = {}
    if item.get("rich_snippet"):
        extra["rich_snippet"] = item["rich_snippet"]
    line = _rich_line(item)
    if line:
        extra["rich_line"] = line
    for key in _ITEM_EXTRA_KEYS:
        if item.get(key) is not None:
            extra[key] = item[key]
    return SearchResult(
        query=query,
        title=str(item.get("title") or ""),
        url=str(item["link"]),
        snippet=str(item.get("snippet") or ""),
        rank=int(item.get("position") or rank),
        source="serpapi",
        extra=extra,
    )


async def serp_search(query: str, num: int = 10, *, page: int = 0, tbs: str | None = None) -> list[SearchResult]:
    """Google results via SerpAPI for India (gl=in). [] without a key, on failure, or past the monthly cap.

    `page` is a zero-based results page (start = page * num). `tbs` is a Google time filter such as
    "qdr:m" (last month); it is sent only when set.
    """
    settings = get_settings()
    if not settings.serpapi_api_key:
        log.info("SerpAPI key not set; skipping Google search")
        return []
    num = min(max(num, 1), 100)
    path = cache_file("serpapi", _cache_key(query, page, num, tbs))
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        return [SearchResult(**row) for row in cached]
    if not _quota_take():
        log.warning("SerpAPI monthly cap (%d) reached; skipping live search", SERPAPI_MONTHLY_CAP)
        return []
    params = {
        "engine": "google",
        "q": query,
        "gl": "in",
        "hl": "en",
        "num": num,
        "start": page * num,
        "api_key": settings.serpapi_api_key,
    }
    if tbs:
        params["tbs"] = tbs
    resp, error = await get_retrying(SERPAPI_URL, params=params, timeout=settings.http_timeout_s)
    _log_call("serpapi", resp, error)
    if error or resp is None:
        log.warning("SerpAPI search failed: %s", error)
        return []
    try:
        data = resp.json()
    except ValueError:
        log.warning("SerpAPI returned non-JSON")
        return []
    if not isinstance(data, dict):
        return []
    organic = data.get("organic_results") or []
    if data.get("error") and not organic:
        log.info("SerpAPI reported: %s", data.get("error"))
        return []
    results = [
        _serp_item(query, item, rank)
        for rank, item in enumerate(organic, start=1)
        if isinstance(item, dict) and item.get("link")
    ]
    cache_write(path, [r.model_dump() for r in results])
    return results


async def brave_search(query: str, num: int = 10) -> list[SearchResult]:
    """Brave web results (India). [] unless BRAVE_API_KEY is set."""
    settings = get_settings()
    if not settings.brave_api_key:
        return []
    count = min(max(num, 1), 20)
    path = cache_file("brave", _cache_key(query, 0, count))
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        return [SearchResult(**row) for row in cached]
    headers = {"X-Subscription-Token": settings.brave_api_key, "Accept": "application/json"}
    params = {"q": query, "count": count, "country": "in", "search_lang": "en"}
    resp, error = await get_retrying(BRAVE_URL, params=params, headers=headers, timeout=settings.http_timeout_s)
    _log_call("brave", resp, error)
    if error or resp is None:
        log.warning("Brave search failed: %s", error)
        return []
    try:
        items = ((resp.json() or {}).get("web") or {}).get("results") or []
    except (ValueError, AttributeError):
        return []
    results: list[SearchResult] = []
    for rank, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not item.get("url"):
            continue
        extra = {"age": item["age"]} if item.get("age") else {}
        results.append(
            SearchResult(
                query=query,
                title=str(item.get("title") or ""),
                url=str(item["url"]),
                snippet=str(item.get("description") or ""),
                rank=rank,
                source="brave",
                extra=extra,
            )
        )
    cache_write(path, [r.model_dump() for r in results])
    return results


def _dedupe_key(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}"


async def search(query: str, num: int = 10, *, page: int = 0, tbs: str | None = None) -> list[SearchResult]:
    """Every configured source, merged and de-duplicated by URL (SerpAPI results first).

    `page` and `tbs` apply to SerpAPI only; Brave is called exactly as before.
    """
    serp_opts: dict = {"page": page}
    if tbs:
        serp_opts["tbs"] = tbs
    serp, brave = await asyncio.gather(serp_search(query, num, **serp_opts), brave_search(query, num))
    seen: set[str] = set()
    merged: list[SearchResult] = []
    for result in [*serp, *brave]:
        key = _dedupe_key(result.url)
        if key in seen:
            continue
        seen.add(key)
        merged.append(result)
    return merged


async def site_search(domain: str, terms: list[str], num: int = 20) -> list[SearchResult]:
    """Search one domain for any of the terms: site:domain ("t1" OR t2 ...)."""
    host = host_of(domain) or domain.strip().lower()
    clauses = []
    for term in terms:
        clean = term.replace('"', "").strip()
        if not clean:
            continue
        clauses.append(f'"{clean}"' if " " in clean else clean)
    if not clauses:
        return []
    query = f"site:{host} ({' OR '.join(clauses)})"
    return await search(query, num)
