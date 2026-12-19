"""Dwell time for Pathfinder: how long a spam section has been visible, from PUBLIC archives only.

Sources (all passive, all third-party public data, never the victim site beyond what we were given):
- Wayback Machine CDX API: the oldest archived 200 capture of a known spam page or spam section.
- Certificate transparency: the earliest certificate issued for a spam subdomain (via tools.crtsh).
- Google result dates: "published" dates Librarian already saw on indexed spam pages.

The earliest date found is a lower bound on how long the spam has been up ("days hidden").
Every lookup fails soft: problems go into Timeline.errors, nothing is raised."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

import tools.crtsh as crtsh
from tools._util import cache_file, cache_read, cache_write, get_retrying, host_of, registrable_host
from tools.models import CertName

log = logging.getLogger("kavach.forensics.timeline")

CDX_URL = "https://web.archive.org/cdx/search/cdx"
WAYBACK_TIMEOUT_S = 20.0
WAYBACK_RETRIES = 1
CACHE_MAX_AGE_S = 3 * 86400
MAX_PREFIXES = 3
MAX_EXACT_URLS = 2
DEFAULT_BUDGET_S = 30.0
_DATE_FORMATS = ("%Y-%m-%d", "%b %d, %Y", "%d %b %Y", "%B %d, %Y", "%d %B %Y")


class Sighting(BaseModel):
    source: Literal["wayback", "cert_log", "google_index"]
    url_or_name: str
    first_seen: str  # ISO date YYYY-MM-DD
    detail: str = ""


class Timeline(BaseModel):
    host: str
    first_seen: str | None = None
    days_hidden: int | None = None
    sightings: list[Sighting] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _norm_host(value: str) -> str:
    """Lower-case host without a leading "www."; empty when there is none."""
    host = host_of(value)
    return host[4:] if host.startswith("www.") else host


def _parse_date(value: object) -> date | None:
    """A date from a date/datetime object or a string in one of the formats Librarian and crt.sh use."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10]) if len(text) >= 10 else None  # "2026-03-14T10:00:00"
    except ValueError:
        return None


def _wayback_date(timestamp: str) -> date | None:
    """Date from a 14-digit Wayback timestamp (YYYYMMDDhhmmss); only the first 8 digits matter."""
    digits = timestamp[:8]
    if len(digits) != 8 or not digits.isdigit():
        return None
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    except ValueError:
        return None


def spam_path_prefixes(urls: list[str], limit: int = 3) -> list[str]:
    """Most common first path segments of known spam URLs, as "host/segment/" prefixes.

    Only segments seen on 2+ distinct URLs count. Most frequent first, ties by first appearance.
    """
    counts: dict[str, int] = {}
    first_index: dict[str, int] = {}
    for raw in dict.fromkeys(urls):  # identical URLs count once
        value = (raw or "").strip()
        if not value:
            continue
        parts = urlsplit(value if "://" in value else "http://" + value)
        host = _norm_host(value)
        segments = [seg for seg in parts.path.split("/") if seg]
        if not host or not segments:
            continue
        key = f"{host}/{segments[0]}/"
        counts[key] = counts.get(key, 0) + 1
        first_index.setdefault(key, len(first_index))
    frequent = [key for key, count in counts.items() if count >= 2]
    frequent.sort(key=lambda key: (-counts[key], first_index[key]))
    return frequent[: max(0, limit)]


async def wayback_first(target: str) -> tuple[Sighting | None, str | None]:
    """Oldest archived 200 capture of target (a URL, or a prefix when it ends with "/").

    Returns (sighting, error). A target with no capture gives (None, None). Never raises.
    """
    path = cache_file("wayback", hashlib.sha256(target.encode("utf-8")).hexdigest()[:32])
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, dict) and "sighting" in cached:
        raw = cached["sighting"]
        return (Sighting.model_validate(raw) if isinstance(raw, dict) else None), None
    params = {
        "url": target,
        "matchType": "prefix" if target.endswith("/") else "exact",
        "output": "json",
        "fl": "timestamp,original,statuscode",
        "filter": "statuscode:200",
        "limit": "1",  # oldest first
    }
    resp, error = await get_retrying(
        CDX_URL, params=params, timeout=WAYBACK_TIMEOUT_S, retries=WAYBACK_RETRIES
    )
    if error or resp is None:
        return None, f"Wayback CDX {error or 'no response'}"
    try:
        rows = resp.json() if resp.text.strip() else []
    except ValueError:
        return None, "Wayback CDX returned non-JSON"
    if not isinstance(rows, list):
        return None, "Wayback CDX returned an unexpected shape"
    captures = [row for row in rows[1:] if isinstance(row, list) and len(row) >= 2]  # rows[0] is the header
    if not captures:
        cache_write(path, {"sighting": None})
        return None, None
    timestamp, original = str(captures[0][0]), str(captures[0][1])
    first = _wayback_date(timestamp)
    if first is None:
        return None, f"Wayback CDX timestamp unparseable: {timestamp!r}"
    sighting = Sighting(
        source="wayback",
        url_or_name=original,
        first_seen=first.isoformat(),
        detail=f"first archived {original}",
    )
    cache_write(path, {"sighting": sighting.model_dump()})
    return sighting, None


def cert_sightings(names: list[CertName], spam_hosts: list[str]) -> list[Sighting]:
    """One sighting per certificate name that is a spam host, dated by its earliest certificate date."""
    spam = {_norm_host(host) for host in spam_hosts} - {""}
    found: list[Sighting] = []
    for cert in names:
        name = _norm_host(cert.name)
        if not name or name not in spam:
            continue
        dates = [d for d in (_parse_date(cert.first_seen), _parse_date(cert.not_before)) if d is not None]
        if not dates:
            continue
        found.append(
            Sighting(
                source="cert_log",
                url_or_name=name,
                first_seen=min(dates).isoformat(),
                detail=f"first certificate for {name}",
            )
        )
    return found


def index_sightings(pages: list[dict[str, object]]) -> list[Sighting]:
    """Sightings from indexed pages carrying a date under "date", "first_seen" or "published".

    Pages without a parsable date are skipped.
    """
    found: list[Sighting] = []
    for page in pages:
        when: date | None = None
        for key in ("date", "first_seen", "published"):
            when = _parse_date(page.get(key))
            if when is not None:
                break
        if when is None:
            continue
        found.append(
            Sighting(
                source="google_index",
                url_or_name=str(page.get("url") or ""),
                first_seen=when.isoformat(),
                detail="date shown in Google results",
            )
        )
    return found


async def history(
    host: str,
    spam_urls: list[str],
    spam_hosts: list[str],
    index_pages: list[dict[str, object]],
    *,
    today: date | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
) -> Timeline:
    """Earliest public evidence of the spam on `host`, and how many days it has been hidden. Never raises."""
    found: list[Sighting] = []
    errors: list[str] = []
    finished = 0

    targets = [f"https://{prefix}" for prefix in spam_path_prefixes(spam_urls)[:MAX_PREFIXES]]
    targets += list(dict.fromkeys(url for url in spam_urls if url and url.strip()))[:MAX_EXACT_URLS]

    async def wayback_lookup(target: str) -> None:
        nonlocal finished
        try:
            sighting, error = await wayback_first(target)
            if sighting is not None:
                found.append(sighting)
            if error:
                errors.append(f"{target}: {error}")
        except Exception as exc:  # never raise out of history()
            errors.append(f"{target}: {type(exc).__name__}: {exc}")
        finished += 1

    async def cert_lookup(registrable: str) -> None:
        nonlocal finished
        try:
            names, error = await crtsh.cert_names_checked(registrable)
            found.extend(cert_sightings(names, spam_hosts))
            if error:
                errors.append(f"certificate log for {registrable}: {error}")
        except Exception as exc:
            errors.append(f"certificate log for {registrable}: {type(exc).__name__}: {exc}")
        finished += 1

    registrable = registrable_host(host)
    spam_set = {_norm_host(h) for h in spam_hosts} - {""}
    jobs = [asyncio.ensure_future(wayback_lookup(target)) for target in targets]
    if registrable and any(h.endswith("." + registrable) for h in spam_set):
        jobs.append(asyncio.ensure_future(cert_lookup(registrable)))
    try:
        found.extend(index_sightings(index_pages))
        if jobs:
            await asyncio.wait_for(asyncio.gather(*jobs), timeout=budget_s)
    except TimeoutError:
        unfinished = len(jobs) - finished
        errors.append(f"budget cut after {budget_s:g}s: {unfinished} lookup(s) unfinished")
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
    except Exception as exc:  # never raise out of history()
        errors.append(f"history: {type(exc).__name__}: {exc}")

    found.sort(key=lambda s: (s.first_seen, s.source, s.url_or_name))
    if not found:
        return Timeline(host=host, errors=errors)
    first = found[0].first_seen
    today_ = today or date.today()
    days = max(0, (today_ - date.fromisoformat(first)).days)
    return Timeline(host=host, first_seen=first, days_hidden=days, sightings=found, errors=errors)
