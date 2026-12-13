"""Common Crawl CDX index: archived URLs under a domain pattern, filtered to suspicious ones.

Archived pages can be months old, so every lead still needs a live re-check downstream.
"""

from __future__ import annotations

import json
import logging
from urllib.parse import urlsplit

from tools._util import cache_file, cache_read, cache_write, get_retrying, host_of
from tools.models import SearchResult
from tools.scoring import is_official, url_score

log = logging.getLogger("kavach.tools.commoncrawl")

COLLINFO_URL = "https://index.commoncrawl.org/collinfo.json"
TIMEOUT_S = 60.0
COLLINFO_MAX_AGE_S = 86400


async def _latest_index_api() -> str | None:
    path = cache_file("commoncrawl", "collinfo")
    cached = cache_read(path, COLLINFO_MAX_AGE_S)
    if isinstance(cached, dict) and cached.get("api"):
        return str(cached["api"])
    resp, error = await get_retrying(COLLINFO_URL, timeout=TIMEOUT_S)
    if error or resp is None:
        log.warning("Common Crawl collinfo failed: %s", error)
        return None
    try:
        collections = resp.json()
    except ValueError:
        return None
    if not isinstance(collections, list) or not collections or not isinstance(collections[0], dict):
        return None
    api = collections[0].get("cdx-api")
    if not api:
        return None
    cache_write(path, {"api": api, "id": collections[0].get("id")})
    return str(api)


async def cc_search(domain_pattern: str, limit: int = 200) -> list[SearchResult]:
    """Archived URLs matching the pattern (e.g. "*.gov.in/*") that score above 0 on url_score, highest first."""
    api = await _latest_index_api()
    if not api:
        return []
    resp, error = await get_retrying(
        api,
        params={"url": domain_pattern, "output": "json", "limit": limit},
        timeout=TIMEOUT_S,
        retries=1,
    )
    if error or resp is None:
        log.warning("Common Crawl query failed for %s: %s", domain_pattern, error)
        return []
    scored: list[tuple[int, SearchResult]] = []
    for line in resp.text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or not row.get("url"):
            continue
        url = str(row["url"])
        score = url_score(url)
        if score.score <= 0:
            continue
        path = urlsplit(url).path or "/"
        scored.append(
            (
                score.score,
                SearchResult(
                    query=domain_pattern,
                    title=path,
                    url=url,
                    snippet=f"archived {row.get('timestamp', '')} status {row.get('status', '')}",
                    source="commoncrawl",
                    extra={
                        "url_score": score.score,
                        "reasons": score.reasons,
                        "timestamp": row.get("timestamp"),
                        "status": row.get("status"),
                        "mime": row.get("mime"),
                    },
                ),
            )
        )
    scored.sort(key=lambda item: -item[0])
    return [result.model_copy(update={"rank": i}) for i, (_, result) in enumerate(scored, start=1)]


async def cc_hosts(suffix_pattern: str, limit: int = 300) -> list[str]:
    """Distinct official hosts in the latest index under a suffix pattern such as "*.ac.in".

    `limit` is the row cap of one index query, so this is a small sample, not a full list. Cached for a
    day. Returns [] on any network problem (a failed lookup is not cached).
    """
    suffix = suffix_pattern.strip().lstrip("*.").lower()
    if not suffix:
        return []
    path = cache_file("commoncrawl", f"hosts-{suffix}")
    cached = cache_read(path, COLLINFO_MAX_AGE_S)
    if isinstance(cached, list):
        return [h for h in cached if isinstance(h, str)]
    api = await _latest_index_api()
    if not api:
        return []
    resp, error = await get_retrying(
        api,
        params={"url": f"*.{suffix}/*", "output": "json", "limit": limit},
        timeout=TIMEOUT_S,
        retries=1,
    )
    if error or resp is None:
        log.warning("Common Crawl host lookup failed for %s: %s", suffix, error)
        return []
    hosts: list[str] = []
    for line in resp.text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or not row.get("url"):
            continue
        host = host_of(str(row["url"])).removeprefix("www.")
        if host.endswith(f".{suffix}") and is_official(host) and host not in hosts:
            hosts.append(host)
    cache_write(path, hosts)
    return hosts
