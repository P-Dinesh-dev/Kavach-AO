"""Which official sites the sweeper reads next.

Priority: hosts in the Hunter frontier file, then the store's own domains, then the Common Crawl index
for the official suffixes. A cursor in cache/sweeper/state.json walks the list, so repeated sweeps reach
new sites. A site swept in the last 7 days is skipped.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import tools.commoncrawl as commoncrawl
from tools._util import host_of

if TYPE_CHECKING:
    from agents.core import Settings

log = logging.getLogger("kavach.sweeper")

OFFICIAL_SUFFIXES: tuple[str, ...] = (".gov.in", ".nic.in", ".ac.in", ".edu.in", ".res.in")
CC_SUFFIX_PATTERNS: tuple[str, ...] = ("*.gov.in", "*.nic.in", "*.ac.in", "*.edu.in", "*.res.in")
RECENT = timedelta(days=7)
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


@dataclass
class SweepState:
    cursor: int = 0  # position in the full candidate list where the next pick starts
    last_swept: dict[str, str] = field(default_factory=dict)  # host -> ISO time of the last sweep attempt


def clean_host(value: str) -> str:
    """Bare lower-case host from a URL or a domain ("https://www.X.gov.in/a" -> "x.gov.in")."""
    return host_of(value or "").removeprefix("www.")


def is_sweep_host(host: str) -> bool:
    """A real site under an official suffix. The bare suffix itself ("gov.in") is not a site."""
    return bool(host) and host.endswith(OFFICIAL_SUFFIXES) and _HOST_RE.match(host) is not None


def official_hosts(values: list[str]) -> tuple[list[str], int]:
    """(distinct official hosts in order, count of entries rejected as not official)."""
    hosts: list[str] = []
    rejected = 0
    for value in values:
        host = clean_host(value)
        if not is_sweep_host(host):
            rejected += 1
        elif host not in hosts:
            hosts.append(host)
    return hosts, rejected


def state_path(settings: Settings) -> Path:
    return settings.cache_dir / "sweeper" / "state.json"


def load_state(settings: Settings) -> SweepState:
    try:
        data = json.loads(state_path(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return SweepState()
    if not isinstance(data, dict):
        return SweepState()
    cursor = data.get("cursor", 0)
    raw = data.get("last_swept", {})
    last = {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(raw, dict) else {}
    return SweepState(cursor=cursor if isinstance(cursor, int) and cursor >= 0 else 0, last_swept=last)


def save_state(settings: Settings, state: SweepState) -> None:
    path = state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"cursor": state.cursor, "last_swept": dict(sorted(state.last_swept.items()))}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def frontier_hosts(settings: Settings) -> tuple[list[str], set[str]]:
    """(hosts from the Hunter frontier, newest knowledge first; the set of known_hosts).

    known_hosts are sites the Hunter already reported. seen_hosts are official hosts its queries returned.
    """
    path = settings.cache_dir / "hunter" / "frontier.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], set()
    if not isinstance(data, dict):
        return [], set()
    known = [clean_host(h) for h in data.get("known_hosts", []) if isinstance(h, str)]
    seen = [clean_host(h) for h in data.get("seen_hosts", []) if isinstance(h, str)]
    ordered = [h for h in dict.fromkeys([*sorted(set(known)), *seen]) if h]
    return ordered, {h for h in known if h}


def recent_hosts(state: SweepState, now: datetime) -> set[str]:
    out: set[str] = set()
    for host, stamp in state.last_swept.items():
        try:
            when = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        if now - when < RECENT:
            out.add(host)
    return out


def candidate_list(
    settings: Settings, store_domains: list[str] | None, cc_hosts: list[str] | None
) -> list[str]:
    """Every official candidate in priority order, without repeats. Recent sites are not removed here."""
    frontier, _ = frontier_hosts(settings)
    raw = [*frontier, *(store_domains or []), *(cc_hosts or [])]
    out: list[str] = []
    for value in raw:
        host = clean_host(value)
        if is_sweep_host(host) and host not in out:
            out.append(host)
    return out


def available_hosts(
    settings: Settings, store_domains: list[str] | None = None, now: datetime | None = None
) -> list[str]:
    """Candidates that were not swept in the last 7 days, in priority order."""
    now = now or datetime.now(UTC)
    recent = recent_hosts(load_state(settings), now)
    return [h for h in candidate_list(settings, store_domains, None) if h not in recent]


def pick_domains(
    settings: Settings,
    limit: int,
    store_domains: list[str] | None = None,
    cc_hosts: list[str] | None = None,
    now: datetime | None = None,
) -> list[str]:
    """Up to `limit` sites to sweep now. Walks the full candidate list from the saved cursor and skips
    hosts swept in the last 7 days. Saves the new cursor. `cc_hosts` is the Common Crawl list, which
    the caller fetches with `archive_hosts()` only when the other sources run short."""
    if limit <= 0:
        return []
    now = now or datetime.now(UTC)
    state = load_state(settings)
    full = candidate_list(settings, store_domains, cc_hosts)
    if not full:
        return []
    recent = recent_hosts(state, now)
    n = len(full)
    pos = state.cursor % n
    picked: list[str] = []
    for _ in range(n):
        if len(picked) >= limit:
            break
        host = full[pos]
        pos = (pos + 1) % n
        if host not in recent:
            picked.append(host)
    state.cursor = pos
    save_state(settings, state)
    return picked


def mark_swept(settings: Settings, hosts: list[str], now: datetime | None = None) -> None:
    """Record that these sites were swept now. Entries older than 7 days are dropped."""
    now = now or datetime.now(UTC)
    state = load_state(settings)
    for host in hosts:
        state.last_swept[host] = now.isoformat()
    fresh = recent_hosts(state, now)
    state.last_swept = {h: s for h, s in state.last_swept.items() if h in fresh}
    save_state(settings, state)


async def archive_hosts() -> list[str]:
    """Distinct official hosts from the Common Crawl index, one small query per official suffix."""
    found: list[str] = []
    for pattern in CC_SUFFIX_PATTERNS:
        for host in await commoncrawl.cc_hosts(pattern):
            if host not in found:
                found.append(host)
    return found
