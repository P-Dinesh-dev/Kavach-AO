"""Public dashboard aggregates. Counts only: nothing here returns a domain name."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from .geo import guess_sector, guess_state

LEVELS = ("red", "amber", "green", "unknown")


def _level(value: Any) -> str:
    return value if value in LEVELS else "unknown"


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.astimezone(UTC).date() if value.tzinfo else value.replace(tzinfo=UTC).date()
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).astimezone(UTC).date()
        except ValueError:
            return None
    return None


def timeseries(rows: Iterable[Mapping[str, Any]], days: int, today: date | None = None) -> list[dict[str, Any]]:
    """Scans per day by level, oldest first, one entry for every day in the window (zeros included).

    `rows` are scan rows with `started` and `level`. Only `kind == "scan"` rows should be passed in.
    """
    end = today or datetime.now(UTC).date()
    start = end - timedelta(days=days - 1)
    buckets: dict[date, dict[str, int]] = {
        start + timedelta(days=i): dict.fromkeys(LEVELS, 0) for i in range(days)
    }
    for row in rows:
        day = _day(row.get("started"))
        if day in buckets:
            buckets[day][_level(row.get("level"))] += 1
    return [
        {"date": day.isoformat(), **counts}
        for day, counts in sorted(buckets.items())
    ]


MIN_GROUP = 3  # smallest group size published on the public dashboard


def regions(
    rows: Iterable[Mapping[str, Any]],
    domain_meta: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Per state and sector: how many distinct domains were scanned, and how many of them were ever red.

    `rows` are scan rows (`domain`, `level`). `domain_meta` maps a domain to its stored `state`/`sector`
    (from the domains table); missing values fall back to `geo` guesses. Output has no domain names.
    """
    meta = domain_meta or {}
    scanned: dict[str, dict[str, bool]] = defaultdict(dict)  # domain -> {"red": bool}
    for row in rows:
        domain = str(row.get("domain") or "")
        if not domain:
            continue
        scanned[domain]["red"] = scanned[domain].get("red", False) or _level(row.get("level")) == "red"
    groups: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"scanned": 0, "compromised": 0})
    for domain, flags in scanned.items():
        info = meta.get(domain) or {}
        state = info.get("state") or guess_state(domain) or "unknown"
        sector = info.get("sector") or guess_sector(domain)
        group = groups[(state, sector)]
        group["scanned"] += 1
        group["compromised"] += 1 if flags.get("red") else 0
    # Privacy: a group with fewer than MIN_GROUP domains could identify a site, so small groups are
    # pooled into one "withheld" row per sector (and that row too is dropped if it is still small).
    pooled: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"scanned": 0, "compromised": 0})
    for (state, sector), g in groups.items():
        key = (state, sector) if g["scanned"] >= MIN_GROUP else ("withheld", sector)
        pooled[key]["scanned"] += g["scanned"]
        pooled[key]["compromised"] += g["compromised"]
    out = [
        {"state": state, "sector": sector, "scanned": g["scanned"], "compromised": g["compromised"]}
        for (state, sector), g in pooled.items()
        if g["scanned"] >= MIN_GROUP
    ]
    out.sort(key=lambda r: (-cast(int, r["scanned"]), str(r["state"]), str(r["sector"])))
    return out
