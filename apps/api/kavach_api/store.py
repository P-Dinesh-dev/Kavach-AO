"""Persistence. The orchestrator and the API talk only to the `Store` protocol.

- `MemoryStore`: tests, and the API when no database is configured or reachable.
- `PgStore`: Supabase Postgres through asyncpg. The backend connects through the session pooler,
  so `statement_cache_size=0`. Events are buffered and flushed in batches (every 0.5 s or at 50
  events) so the database never slows an agent down.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import Counter
from collections.abc import Iterable
from contextlib import suppress
from datetime import UTC, date, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

from agents.core.events import Event
from agents.core.finding import Finding
from agents.core.settings import Settings

log = logging.getLogger("kavach.store")

LEVELS = ("red", "amber", "green", "unknown")
# Findings that mean "this site is compromised" (kept in step with orchestrator.CONFIRMED_KINDS).
CONFIRMED_KINDS = ("cloaking", "injected_spam", "redirect_hijack")
_CONFIRMED_FIELDS = ("id", "scan_id", "agent", "kind", "severity", "summary", "url", "data", "created_at")
# Each watchlist row carries the owner flag and the level, risk and headline of the site's latest finished
# full scan. A site confirmed only by a hunt has no full scan yet: it shows as red while still compromised.
_WATCH_SELECT = (
    "select w.*, coalesce(d.verified_owner, false) as verified_owner, "
    "coalesce(s.level, case when w.still_compromised then 'red' end) as level, "
    "s.risk_score, s.headline, s.id as scan_id, s.started as last_scan "
    "from watchlist w left join domains d on d.domain = w.domain "
    "left join lateral (select id, started, level, risk_score, headline from scans "
    "where scans.domain = w.domain and scans.kind = 'scan' and scans.level is not null "
    "order by scans.started desc limit 1) s on true"
)
FLUSH_INTERVAL_S = 0.5
FLUSH_BATCH = 50
MAX_BUFFERED_EVENTS = 10_000
_SUFFIXES = ("gov.in", "nic.in", "ac.in", "edu.in", "res.in")
_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
_FILE_EXT = (".html", ".htm", ".pdf")

_INSERT_EVENT = (
    "insert into scan_events (id, scan_id, agent, type, message, data, ts) "
    "values ($1, $2::uuid, $3, $4, $5, $6::jsonb, $7) on conflict (id) do nothing"
)


# --- pure helpers ------------------------------------------------------------------------------


def suffix_of(domain: str | None) -> str | None:
    """'satta.gov.in' -> 'gov.in', 'example.com' -> 'com'. Used for stats; never returns a name."""
    if not domain:
        return None
    d = domain.strip(".").lower()
    for s in _SUFFIXES:
        if d == s or d.endswith("." + s):
            return s
    parts = d.split(".")
    return parts[-1] if len(parts) > 1 else None


def jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def clean_event(ev: Event) -> Event:
    """Make event data JSON-safe so every sink (WebSocket, replay, DB) can serialise it."""
    return ev.model_copy(update={"data": jsonable(ev.data)})


def classify_evidence(item: str) -> dict[str, Any]:
    text = item.strip()
    low = text.lower()
    if low.endswith(_IMAGE_EXT):
        kind, path, content = "screenshot", text, None
    elif low.endswith(_FILE_EXT):
        kind, path, content = "html", text, None  # report files written by the translator
    elif "->" in text or "→" in text:
        kind, path, content = "redirect_chain", None, text
    elif low.startswith(("http://", "https://")):
        kind, path, content = "url", None, text
    else:
        kind, path, content = "search_result", None, text
    return {"type": kind, "file_path": path, "content": content}


def evidence_rows(f: Finding) -> list[dict[str, Any]]:
    """Evidence rows for one finding: its evidence strings plus any redirect chain in `data`."""
    rows = [classify_evidence(item) for item in f.evidence if item and item.strip()]
    chain = f.data.get("redirect_chain")
    if isinstance(chain, list) and chain:
        hops = [str(h.get("url", h)) if isinstance(h, dict) else str(h) for h in chain]
        rows.append({"type": "redirect_chain", "file_path": None, "content": " -> ".join(hops)})
    return rows


def aggregate_stats(rows: Iterable[tuple[str | None, str | None]], watchlist_count: int) -> dict[str, Any]:
    """Counts only: by level and by suffix. No domain names leave this function."""
    levels: Counter[str] = Counter()
    suffixes: Counter[str] = Counter()
    total = 0
    for domain, level in rows:
        total += 1
        levels[level if level in LEVELS else "unknown"] += 1
        suffixes[suffix_of(domain) or "unknown"] += 1
    return {
        "total_scans": total,
        "by_level": {lvl: levels.get(lvl, 0) for lvl in LEVELS},
        "by_suffix": dict(sorted(suffixes.items(), key=lambda kv: (-kv[1], kv[0]))),
        "watchlist_count": watchlist_count,
    }


def _event_params(ev: Event) -> tuple[Any, ...]:
    return (ev.id, ev.scan_id, ev.agent, ev.type, ev.message, json.dumps(ev.data), ev.ts)


_AUDIT_FIELDS = ("username", "role", "action", "target", "ip", "status")


def _audit_row(row_id: int, entry: dict[str, Any]) -> dict[str, Any]:
    """One audit_log row in the shape list_audit returns."""
    detail = entry.get("detail")
    return {
        "id": row_id,
        "ts": entry.get("ts") or datetime.now(UTC),
        **{k: entry.get(k) for k in _AUDIT_FIELDS},
        "detail": dict(detail) if isinstance(detail, dict) else {},
    }


def _record(rec: Any) -> dict[str, Any]:
    out = dict(rec)
    for key, value in list(out.items()):
        if isinstance(value, uuid.UUID):
            out[key] = str(value)
    if isinstance(out.get("data"), str):
        out["data"] = json.loads(out["data"])
    return out


# --- protocol ----------------------------------------------------------------------------------


class Store(Protocol):
    async def create_scan(self, *, scan_id: str, domain: str, target: str, kind: str) -> None: ...

    async def finish_scan(
        self, scan_id: str, *, risk_score: int | None, level: str | None, headline: str, status: str = "done"
    ) -> None: ...

    async def add_event(self, ev: Event) -> None: ...

    async def add_findings(self, scan_id: str, findings: list[Finding]) -> list[int]: ...

    async def get_scan(self, scan_id: str) -> dict[str, Any] | None: ...

    async def list_scans(self, limit: int = 100) -> list[dict[str, Any]]: ...

    async def get_events(self, scan_id: str) -> list[dict[str, Any]]: ...

    async def get_findings(self, scan_id: str) -> list[dict[str, Any]]: ...

    async def upsert_watchlist(
        self, domain: str, *, still_compromised: bool, last_scan_id: str | None = None, notes: str | None = None
    ) -> None: ...

    async def get_watch(self, domain: str) -> dict[str, Any] | None: ...

    async def list_watchlist(self) -> list[dict[str, Any]]: ...

    async def mark_reported(
        self, domain: str, reported: bool, date: date | None, note: str | None
    ) -> dict[str, Any] | None: ...

    async def stats(self) -> dict[str, Any]: ...

    async def upsert_domain(
        self, domain: str, *, organisation: str | None = None, state: str | None = None, sector: str | None = None
    ) -> None: ...

    async def get_ownership(self, domain: str) -> dict[str, Any] | None: ...

    async def set_ownership_token(self, domain: str, token: str) -> None: ...

    async def set_verified_owner(self, domain: str) -> None: ...

    async def scan_rows(self) -> list[dict[str, Any]]: ...

    async def list_domains(self, limit: int = 5000) -> list[dict[str, Any]]: ...

    async def upsert_lookalike(
        self, domain: str, *, resembles: str, similarity: float | None = None,
        verdict: str | None = None, data: dict[str, Any] | None = None,
    ) -> None: ...

    async def list_lookalikes(self, limit: int = 200) -> list[dict[str, Any]]: ...

    async def confirmed_findings(self, limit: int = 2000) -> list[dict[str, Any]]: ...

    async def domain_history(self, domain: str, limit: int = 20) -> list[dict[str, Any]]: ...

    async def root_causes(self, limit: int = 500) -> list[dict[str, Any]]: ...

    async def domain_findings(self, domain: str, limit: int = 400) -> list[dict[str, Any]]: ...

    async def create_user(self, username: str, password_hash: str, role: str) -> bool:
        """False when the username already exists (nothing is overwritten)."""
        ...

    async def get_user(self, username: str) -> dict[str, Any] | None:
        """Includes password_hash. Internal use only: never put this in an API response."""
        ...

    async def list_users(self) -> list[dict[str, Any]]:
        """username, role, disabled, created_at. No hash."""
        ...

    async def set_user_disabled(self, username: str, disabled: bool) -> bool:
        """False when there is no such user."""
        ...

    async def add_audit(self, entry: dict[str, Any]) -> None: ...

    async def list_audit(self, limit: int = 200) -> list[dict[str, Any]]:
        """Newest first."""
        ...

    async def ping(self) -> bool: ...

    async def close(self) -> None: ...


# --- in-memory ---------------------------------------------------------------------------------


class MemoryStore:
    """Same behaviour as PgStore, kept in process memory."""

    def __init__(self) -> None:
        self._scans: dict[str, dict[str, Any]] = {}
        self._events: dict[str, list[Event]] = {}
        self._findings: dict[str, list[dict[str, Any]]] = {}
        self._watch: dict[str, dict[str, Any]] = {}
        self._domains: dict[str, dict[str, Any]] = {}
        self._lookalikes: dict[str, dict[str, Any]] = {}
        self._users: dict[str, dict[str, Any]] = {}
        self._audit: list[dict[str, Any]] = []
        self._seq = 0

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    async def create_scan(self, *, scan_id: str, domain: str, target: str, kind: str) -> None:
        self._scans[scan_id] = {
            "id": scan_id,
            "domain": domain,
            "target": target,
            "kind": kind,
            "started": datetime.now(UTC),
            "finished": None,
            "risk_score": None,
            "level": None,
            "headline": None,
            "status": "running",
        }

    async def finish_scan(
        self, scan_id: str, *, risk_score: int | None, level: str | None, headline: str, status: str = "done"
    ) -> None:
        row = self._scans.get(scan_id)
        if row is None:
            return
        row.update(
            finished=datetime.now(UTC), risk_score=risk_score, level=level, headline=headline, status=status
        )

    async def add_event(self, ev: Event) -> None:
        self._events.setdefault(ev.scan_id, []).append(clean_event(ev))

    async def add_findings(self, scan_id: str, findings: list[Finding]) -> list[int]:
        ids: list[int] = []
        now = datetime.now(UTC)
        for f in findings:
            fid = self._next_id()
            evidence = [
                {"id": self._next_id(), "type": r["type"], "file_path": r["file_path"],
                 "content": r["content"], "captured_at": now}
                for r in evidence_rows(f)
            ]
            self._findings.setdefault(scan_id, []).append({
                "id": fid,
                "scan_id": scan_id,
                "agent": f.agent,
                "kind": f.kind,
                "severity": f.severity,
                "summary": f.summary,
                "url": f.url,
                "data": jsonable(f.data),
                "created_at": f.created_at,
                "evidence": evidence,
            })
            ids.append(fid)
        return ids

    async def get_scan(self, scan_id: str) -> dict[str, Any] | None:
        row = self._scans.get(scan_id)
        return dict(row) if row else None

    async def list_scans(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = sorted(self._scans.values(), key=lambda r: r["started"], reverse=True)
        return [dict(r) for r in rows[:limit]]

    async def get_events(self, scan_id: str) -> list[dict[str, Any]]:
        return [ev.model_dump(mode="json") for ev in self._events.get(scan_id, [])]

    async def get_findings(self, scan_id: str) -> list[dict[str, Any]]:
        return [dict(r, evidence=list(r["evidence"])) for r in self._findings.get(scan_id, [])]

    async def upsert_watchlist(
        self, domain: str, *, still_compromised: bool, last_scan_id: str | None = None, notes: str | None = None
    ) -> None:
        now = datetime.now(UTC)
        row = self._watch.get(domain)
        if row is None:
            row = {
                "id": self._next_id(),
                "domain": domain,
                "first_confirmed": now,
                "last_checked": now,
                "still_compromised": still_compromised,
                "reported_to_certin": None,
                "last_scan_id": last_scan_id,
                "notes": notes,
            }
            self._watch[domain] = row
            return
        row.update(still_compromised=still_compromised, last_checked=now)
        if last_scan_id is not None:
            row["last_scan_id"] = last_scan_id
        if notes is not None:
            row["notes"] = notes

    def _watch_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """A copy of a watchlist row, with the owner flag from the domains row (false when there is none)."""
        domain_row = self._domains.get(row["domain"]) or {}
        scans = [s for s in self._scans.values()
                 if s["domain"] == row["domain"] and s["kind"] == "scan" and s["level"] is not None]
        latest = max(scans, key=lambda s: s["started"]) if scans else {}
        level = latest.get("level") or ("red" if row["still_compromised"] else None)
        return dict(row, verified_owner=bool(domain_row.get("verified_owner", False)), level=level,
                    risk_score=latest.get("risk_score"), headline=latest.get("headline"),
                    scan_id=latest.get("id"), last_scan=latest.get("started"))

    async def get_watch(self, domain: str) -> dict[str, Any] | None:
        row = self._watch.get(domain)
        return self._watch_row(row) if row else None

    async def list_watchlist(self) -> list[dict[str, Any]]:
        rows = sorted(self._watch.values(), key=lambda r: r["last_checked"], reverse=True)
        return [self._watch_row(r) for r in rows]

    async def mark_reported(
        self, domain: str, reported: bool, date: date | None, note: str | None
    ) -> dict[str, Any] | None:
        row = self._watch.get(domain)
        if row is None:
            return None
        row["reported_to_certin"] = (date or datetime.now(UTC).date()) if reported else None
        if note is not None:
            row["notes"] = note
        return self._watch_row(row)

    async def stats(self) -> dict[str, Any]:
        rows = [(r["domain"], r["level"]) for r in self._scans.values() if r["kind"] == "scan"]
        return aggregate_stats(rows, len(self._watch))

    async def upsert_domain(
        self, domain: str, *, organisation: str | None = None, state: str | None = None, sector: str | None = None
    ) -> None:
        row = self._domain_row(domain)
        row.update({k: v for k, v in {"organisation": organisation, "state": state, "sector": sector}.items()
                    if v is not None})

    def _domain_row(self, domain: str) -> dict[str, Any]:
        return self._domains.setdefault(domain, {
            "domain": domain, "suffix": suffix_of(domain), "verified_owner": False, "ownership_token": None,
        })

    async def get_ownership(self, domain: str) -> dict[str, Any] | None:
        row = self._domains.get(domain)
        if row is None:
            return None
        return {"domain": domain, "verified_owner": bool(row.get("verified_owner", False)),
                "ownership_token": row.get("ownership_token")}

    async def set_ownership_token(self, domain: str, token: str) -> None:
        self._domain_row(domain)["ownership_token"] = token

    async def set_verified_owner(self, domain: str) -> None:
        self._domain_row(domain)["verified_owner"] = True

    async def scan_rows(self) -> list[dict[str, Any]]:
        return [
            {"domain": r["domain"], "level": r["level"], "started": r["started"]}
            for r in self._scans.values() if r["kind"] == "scan"
        ]

    async def list_domains(self, limit: int = 5000) -> list[dict[str, Any]]:
        return [dict(r) for r in list(self._domains.values())[:limit]]

    async def upsert_lookalike(
        self, domain: str, *, resembles: str, similarity: float | None = None,
        verdict: str | None = None, data: dict[str, Any] | None = None,
    ) -> None:
        row = self._lookalikes.get(domain)
        if row is None:
            row = {"id": self._next_id(), "domain": domain, "resembles": resembles, "first_seen": datetime.now(UTC),
                   "age_days": None, "similarity": None, "verdict": None, "data": {}}
            self._lookalikes[domain] = row
        row.update(resembles=resembles)
        if similarity is not None:
            row["similarity"] = similarity
        if verdict is not None:
            row["verdict"] = verdict
        if data is not None:
            row["data"] = jsonable(data)

    async def list_lookalikes(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = sorted(self._lookalikes.values(), key=lambda r: r["first_seen"], reverse=True)
        return [dict(r) for r in rows[:limit]]

    async def confirmed_findings(self, limit: int = 2000) -> list[dict[str, Any]]:
        rows = [
            {k: f[k] for k in _CONFIRMED_FIELDS}
            for findings in self._findings.values()
            for f in findings
            if f["kind"] in CONFIRMED_KINDS
        ]
        rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        return rows[:limit]

    async def domain_history(self, domain: str, limit: int = 20) -> list[dict[str, Any]]:
        """Finished full scans of this domain, oldest first: [{level, started}] (re-infection check)."""
        rows = [
            {"level": r["level"], "started": r["started"]}
            for r in self._scans.values()
            if r["kind"] == "scan" and r["domain"] == domain and r.get("status") == "done"
        ]
        rows.sort(key=lambda r: r["started"] or datetime.min.replace(tzinfo=UTC))
        return rows[-limit:]

    async def root_causes(self, limit: int = 500) -> list[dict[str, Any]]:
        """Pathfinder results, newest first: [{id, scan_id, url, summary, data, created_at}]."""
        rows = [
            {"id": f["id"], "scan_id": sid, "url": f.get("url"), "summary": f["summary"], "data": f["data"],
             "created_at": f["created_at"]}
            for sid, findings in self._findings.items()
            for f in findings
            if f["kind"] == "root_cause"
        ]
        rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        return rows[:limit]

    async def domain_findings(self, domain: str, limit: int = 400) -> list[dict[str, Any]]:
        """Every finding about this domain or its subdomains, from full scans and hunts alike, newest first."""
        d = domain.lower().removeprefix("www.")
        rows: list[dict[str, Any]] = []
        for sid, findings in self._findings.items():
            scan_domain = str((self._scans.get(sid) or {}).get("domain") or "").lower().removeprefix("www.")
            for f in findings:
                host = (urlsplit(f.get("url") or "").hostname or str(f.get("url") or "")).lower()
                if scan_domain == d or host == d or host.endswith("." + d):
                    rows.append({k: f.get(k) for k in _CONFIRMED_FIELDS})
        rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        return rows[:limit]

    async def create_user(self, username: str, password_hash: str, role: str) -> bool:
        if username in self._users:
            return False
        self._users[username] = {
            "username": username, "password_hash": password_hash, "role": role,
            "disabled": False, "created_at": datetime.now(UTC),
        }
        return True

    async def get_user(self, username: str) -> dict[str, Any] | None:
        row = self._users.get(username)
        return dict(row) if row else None

    async def list_users(self) -> list[dict[str, Any]]:
        rows = sorted(self._users.values(), key=lambda r: (r["created_at"], r["username"]))
        return [{k: r[k] for k in ("username", "role", "disabled", "created_at")} for r in rows]

    async def set_user_disabled(self, username: str, disabled: bool) -> bool:
        row = self._users.get(username)
        if row is None:
            return False
        row["disabled"] = disabled
        return True

    async def add_audit(self, entry: dict[str, Any]) -> None:
        self._audit.append(_audit_row(self._next_id(), entry))

    async def list_audit(self, limit: int = 200) -> list[dict[str, Any]]:
        return [dict(r) for r in reversed(self._audit[-limit:])] if limit > 0 else []

    async def ping(self) -> bool:
        return False  # no database behind this store

    async def close(self) -> None:
        return None


# --- Postgres ----------------------------------------------------------------------------------


class PgStore:
    """Supabase Postgres via asyncpg. Build with `PgStore.connect(dsn)`."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool
        self._buf: list[Event] = []
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    @classmethod
    async def connect(cls, dsn: str) -> PgStore:
        import asyncpg

        pool = await asyncpg.create_pool(
            dsn, min_size=1, max_size=5, statement_cache_size=0, timeout=10, command_timeout=30
        )
        store = cls(pool)
        if not await store.ping():
            await pool.close()
            raise ConnectionError("database ping failed")
        store.start()
        return store

    def start(self) -> None:
        """Start the background flusher (idempotent)."""
        if self._task is None:
            self._task = asyncio.create_task(self._flusher(), name="kavach-event-flusher")

    async def _flusher(self) -> None:
        while True:
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=FLUSH_INTERVAL_S)
            self._wake.clear()
            try:
                await self.flush()
            except Exception as e:  # noqa: BLE001 - the flusher must survive DB hiccups
                log.warning("event flush failed (%s); will retry", type(e).__name__)

    async def flush(self) -> None:
        async with self._lock:
            if not self._buf:
                return
            batch, self._buf = self._buf, []
        rows = [_event_params(ev) for ev in batch]
        try:
            await self._pool.executemany(_INSERT_EVENT, rows)
        except Exception:  # noqa: BLE001 - one bad row (e.g. unknown scan) must not block the rest
            for row in rows:
                try:
                    await self._pool.execute(_INSERT_EVENT, *row)
                except Exception as e:  # noqa: BLE001
                    log.warning("dropped one event (%s)", type(e).__name__)

    async def create_scan(self, *, scan_id: str, domain: str, target: str, kind: str) -> None:
        await self._pool.execute(
            "insert into scans (id, domain, target, kind) values ($1::uuid, $2, $3, $4)",
            scan_id, domain, target, kind,
        )

    async def finish_scan(
        self, scan_id: str, *, risk_score: int | None, level: str | None, headline: str, status: str = "done"
    ) -> None:
        await self.flush()
        await self._pool.execute(
            "update scans set finished = now(), risk_score = $2, level = $3, headline = $4, status = $5 "
            "where id = $1::uuid",
            scan_id, risk_score, level, headline, status,
        )

    async def add_event(self, ev: Event) -> None:
        self._buf.append(clean_event(ev))
        if len(self._buf) > MAX_BUFFERED_EVENTS:
            del self._buf[: len(self._buf) - MAX_BUFFERED_EVENTS]
            log.warning("event buffer full; dropped the oldest events")
        if len(self._buf) >= FLUSH_BATCH:
            self._wake.set()

    async def add_findings(self, scan_id: str, findings: list[Finding]) -> list[int]:
        ids: list[int] = []
        async with self._pool.acquire() as conn, conn.transaction():
            for f in findings:
                fid = await conn.fetchval(
                    "insert into findings (scan_id, agent, kind, severity, summary, url, data) "
                    "values ($1::uuid, $2, $3, $4, $5, $6, $7::jsonb) returning id",
                    scan_id, f.agent, f.kind, f.severity, f.summary, f.url, json.dumps(jsonable(f.data)),
                )
                ids.append(int(fid))
                for r in evidence_rows(f):
                    await conn.execute(
                        "insert into evidence (finding_id, scan_id, type, file_path, content) "
                        "values ($1, $2::uuid, $3, $4, $5)",
                        fid, scan_id, r["type"], r["file_path"], r["content"],
                    )
        return ids

    async def get_scan(self, scan_id: str) -> dict[str, Any] | None:
        rec = await self._pool.fetchrow("select * from scans where id = $1::uuid", scan_id)
        return _record(rec) if rec else None

    async def list_scans(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self._pool.fetch("select * from scans order by started desc limit $1", limit)
        return [_record(r) for r in rows]

    async def get_events(self, scan_id: str) -> list[dict[str, Any]]:
        await self.flush()
        rows = await self._pool.fetch(
            "select id, scan_id, agent, type, message, data, ts from scan_events "
            "where scan_id = $1::uuid order by ts, id",
            scan_id,
        )
        return [_record(r) for r in rows]

    async def get_findings(self, scan_id: str) -> list[dict[str, Any]]:
        findings = await self._pool.fetch(
            "select * from findings where scan_id = $1::uuid order by id", scan_id
        )
        evidence = await self._pool.fetch(
            "select * from evidence where scan_id = $1::uuid order by id", scan_id
        )
        by_finding: dict[int, list[dict[str, Any]]] = {}
        for ev in evidence:
            by_finding.setdefault(ev["finding_id"], []).append(_record(ev))
        out = []
        for f in findings:
            row = _record(f)
            row["evidence"] = by_finding.get(f["id"], [])
            out.append(row)
        return out

    async def upsert_watchlist(
        self, domain: str, *, still_compromised: bool, last_scan_id: str | None = None, notes: str | None = None
    ) -> None:
        await self._pool.execute(
            "insert into watchlist (domain, still_compromised, last_checked, last_scan_id, notes) "
            "values ($1, $2, now(), $3::uuid, $4) "
            "on conflict (domain) do update set still_compromised = excluded.still_compromised, "
            "last_checked = now(), last_scan_id = coalesce(excluded.last_scan_id, watchlist.last_scan_id), "
            "notes = coalesce(excluded.notes, watchlist.notes)",
            domain, still_compromised, last_scan_id, notes,
        )

    async def get_watch(self, domain: str) -> dict[str, Any] | None:
        rec = await self._pool.fetchrow(_WATCH_SELECT + " where w.domain = $1", domain)
        return _record(rec) if rec else None

    async def list_watchlist(self) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(_WATCH_SELECT + " order by w.last_checked desc")
        return [_record(r) for r in rows]

    async def mark_reported(
        self, domain: str, reported: bool, date: date | None, note: str | None
    ) -> dict[str, Any] | None:
        when = (date or datetime.now(UTC).date()) if reported else None
        rec = await self._pool.fetchrow(
            "update watchlist set reported_to_certin = $2, notes = coalesce($3, notes) "
            "where domain = $1 returning domain",
            domain, when, note,
        )
        if rec is None:
            return None
        return await self.get_watch(domain)

    async def stats(self) -> dict[str, Any]:
        rows = await self._pool.fetch("select domain, level from scans where kind = 'scan'")
        wl = await self._pool.fetchval("select count(*) from watchlist")
        return aggregate_stats(((r["domain"], r["level"]) for r in rows), int(wl))

    async def upsert_domain(
        self, domain: str, *, organisation: str | None = None, state: str | None = None, sector: str | None = None
    ) -> None:
        await self._pool.execute(
            "insert into domains (domain, suffix, organisation, state, sector) values ($1, $2, $3, $4, $5) "
            "on conflict (domain) do update set suffix = excluded.suffix, "
            "organisation = coalesce(excluded.organisation, domains.organisation), "
            "state = coalesce(excluded.state, domains.state), "
            "sector = coalesce(excluded.sector, domains.sector)",
            domain, suffix_of(domain), organisation, state, sector,
        )

    async def get_ownership(self, domain: str) -> dict[str, Any] | None:
        rec = await self._pool.fetchrow(
            "select domain, verified_owner, ownership_token from domains where domain = $1", domain
        )
        return _record(rec) if rec else None

    async def set_ownership_token(self, domain: str, token: str) -> None:
        await self._pool.execute(
            "insert into domains (domain, suffix, ownership_token) values ($1, $2, $3) "
            "on conflict (domain) do update set ownership_token = excluded.ownership_token",
            domain, suffix_of(domain), token,
        )

    async def set_verified_owner(self, domain: str) -> None:
        await self._pool.execute(
            "insert into domains (domain, suffix, verified_owner) values ($1, $2, true) "
            "on conflict (domain) do update set verified_owner = true",
            domain, suffix_of(domain),
        )

    async def scan_rows(self) -> list[dict[str, Any]]:
        rows = await self._pool.fetch("select domain, level, started from scans where kind = 'scan'")
        return [_record(r) for r in rows]

    async def list_domains(self, limit: int = 5000) -> list[dict[str, Any]]:
        rows = await self._pool.fetch("select domain, state, sector from domains order by domain limit $1", limit)
        return [_record(r) for r in rows]

    async def upsert_lookalike(
        self, domain: str, *, resembles: str, similarity: float | None = None,
        verdict: str | None = None, data: dict[str, Any] | None = None,
    ) -> None:
        await self._pool.execute(
            "insert into lookalikes (domain, resembles, similarity, verdict, data) "
            "values ($1, $2, $3, $4, $5::jsonb) on conflict (domain) do update set "
            "resembles = excluded.resembles, similarity = coalesce(excluded.similarity, lookalikes.similarity), "
            "verdict = coalesce(excluded.verdict, lookalikes.verdict), "
            "data = case when excluded.data = '{}'::jsonb then lookalikes.data else excluded.data end",
            domain, resembles, similarity, verdict, json.dumps(jsonable(data or {})),
        )

    async def list_lookalikes(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = await self._pool.fetch("select * from lookalikes order by first_seen desc limit $1", limit)
        return [_record(r) for r in rows]

    async def confirmed_findings(self, limit: int = 2000) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            f"select {', '.join(_CONFIRMED_FIELDS)} from findings where kind = any($1::text[]) "
            "order by created_at desc, id desc limit $2",
            list(CONFIRMED_KINDS), limit,
        )
        return [_record(r) for r in rows]

    async def domain_history(self, domain: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            "select level, started from scans where kind = 'scan' and domain = $1 and status = 'done' "
            "order by started desc limit $2",
            domain, limit,
        )
        return [_record(r) for r in reversed(rows)]

    async def root_causes(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            "select id, scan_id, url, summary, data, created_at from findings where kind = 'root_cause' "
            "order by created_at desc, id desc limit $1",
            limit,
        )
        return [_record(r) for r in rows]

    async def domain_findings(self, domain: str, limit: int = 400) -> list[dict[str, Any]]:
        d = domain.lower().removeprefix("www.")
        rows = await self._pool.fetch(
            f"select {', '.join('f.' + c for c in _CONFIRMED_FIELDS)} from findings f join scans s on s.id = f.scan_id "
            "where lower(s.domain) in ($1, 'www.' || $1) "
            "or lower(split_part(split_part(split_part(f.url, '://', 2), '/', 1), ':', 1)) = $1 "
            "or lower(split_part(split_part(split_part(f.url, '://', 2), '/', 1), ':', 1)) like '%.' || $1 "
            "order by f.created_at desc, f.id desc limit $2",
            d, limit,
        )
        return [_record(r) for r in rows]

    async def create_user(self, username: str, password_hash: str, role: str) -> bool:
        rec = await self._pool.fetchrow(
            "insert into users (username, password_hash, role) values ($1, $2, $3) "
            "on conflict (username) do nothing returning username",
            username, password_hash, role,
        )
        return rec is not None

    async def get_user(self, username: str) -> dict[str, Any] | None:
        rec = await self._pool.fetchrow(
            "select username, password_hash, role, disabled, created_at from users where username = $1", username
        )
        return _record(rec) if rec else None

    async def list_users(self) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            "select username, role, disabled, created_at from users order by created_at, username"
        )
        return [_record(r) for r in rows]

    async def set_user_disabled(self, username: str, disabled: bool) -> bool:
        rec = await self._pool.fetchrow(
            "update users set disabled = $2 where username = $1 returning username", username, disabled
        )
        return rec is not None

    async def add_audit(self, entry: dict[str, Any]) -> None:
        await self._pool.execute(
            "insert into audit_log (ts, username, role, action, target, ip, status, detail) "
            "values ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)",
            entry.get("ts") or datetime.now(UTC), entry.get("username"), entry.get("role"), entry.get("action"),
            entry.get("target"), entry.get("ip"), entry.get("status"),
            json.dumps(jsonable(entry.get("detail") or {})),
        )

    async def list_audit(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            "select id, ts, username, role, action, target, ip, status, detail from audit_log "
            "order by id desc limit $1",
            limit,
        )
        return [_record(r) for r in rows]

    async def ping(self) -> bool:
        try:
            return await self._pool.fetchval("select 1") == 1
        except Exception:  # noqa: BLE001
            return False

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        try:
            await self.flush()
        except Exception as e:  # noqa: BLE001
            log.warning("final event flush failed (%s)", type(e).__name__)
        await self._pool.close()


async def open_store(settings: Settings) -> Store:
    """PgStore when DATABASE_URL is set and reachable; otherwise MemoryStore (with a warning)."""
    if settings.database_url:
        try:
            return await PgStore.connect(settings.database_url)
        except Exception as e:  # noqa: BLE001
            log.warning("Postgres unavailable (%s); using the in-memory store", type(e).__name__)
    else:
        log.warning("DATABASE_URL is not set; using the in-memory store (data is lost on restart)")
    return MemoryStore()
