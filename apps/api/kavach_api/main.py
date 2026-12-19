"""FastAPI app. Every endpoint in CONTRACT.md, under /api.

Build with `create_app(AppDeps(...))` (tests) or run with
`uvicorn apps.api.kavach_api.main:create_app --factory` (or `main:app`, which is built lazily).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import secrets
import uuid
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from agents.core import LLM, Settings, get_settings
from agents.core.events import Event, Sink
from tools import dns as dns_tools

from .auth import LOGIN_DETAIL_BLOCKED, MEDIA_TTL_S, SESSION_TTL_S, Auth, AuthMiddleware, ticket_from_uri
from .campaigns import build_campaigns
from .check import RATE_WINDOW_S, CheckError, RateLimiter, check_link
from .orchestrator import (
    create_scan_row,
    load_browser_pool,
    make_context,
    normalize_target,
    run_hunt,
    run_root_cause,
    run_scan,
    run_twins,
)
from .registry import Registry, default_registry
from .rootcauses import build_rootcauses
from .scheduler import recheck_watchlist
from .sinks import Broadcaster, ReplayRecorder, StoreSink
from .stats import regions, timeseries
from .stix import to_stix
from .store import PgStore, Store, open_store
from .usage import usage_report

log = logging.getLogger("kavach.api")

DEV_ORIGIN = "http://localhost:3000"
# Files that the browser must never render from this origin: they are sent as plain text.
_ACTIVE_SUFFIXES = frozenset({".html", ".htm", ".xhtml", ".svg", ".xml"})
_SANDBOX_HEADERS = {"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"}
_REPORT_MEDIA = {
    "html": "text/html; charset=utf-8",
    "pdf": "application/pdf",
    "zip": "application/zip",
}
_MODEL_KEY_FIELDS = {
    "groq": "groq_api_key",
    "gemini": "gemini_api_key",
    "openrouter": "openrouter_api_key",
    "paid_model": "paid_model_api_key",
    "serpapi": "serpapi_api_key",
    "brave": "brave_api_key",
    "sarvam": "sarvam_api_key",
    "safe_browsing": "google_safe_browsing_api_key",
}


@dataclass
class AppDeps:
    """Injection points. Defaults build everything from settings and the environment."""

    settings: Settings | None = None
    store: Store | None = None
    registry: Registry | None = None
    llm: LLM | None = None
    browser_pool: Any = "auto"  # "auto" loads tools.browser.BrowserPool; None disables live desktops
    scheduler: bool | None = None  # None -> env KAVACH_SCHEDULER == "1"


class ScanIn(BaseModel):
    target: str = Field(min_length=1, max_length=2048)


class HuntIn(BaseModel):
    seeds: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=20)
    max_queries: int = Field(default=8, ge=1, le=200)


class CheckIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class LoginIn(BaseModel):
    key: str = Field(max_length=512)


class ReportedIn(BaseModel):
    reported: bool
    date: dt.date | None = None  # YYYY-MM-DD; today (UTC) when reported is true and this is null
    note: str | None = Field(default=None, max_length=2000)


class TwinsIn(BaseModel):
    domain: str = Field(min_length=1, max_length=253)


class RootCauseIn(BaseModel):
    domain: str = Field(min_length=1, max_length=253)


class BackfillIn(BaseModel):
    domains: list[str] = Field(default_factory=list, max_length=200)
    redo: bool = False  # also re-trace sites that already have a root cause


class SweepIn(BaseModel):
    domains: list[Annotated[str, Field(min_length=1, max_length=253)]] = Field(default_factory=list, max_length=200)
    limit: int = Field(default=40, ge=1, le=500)


class GuardIn(BaseModel):
    text: str = Field(max_length=20000)


DNS_TIMEOUT_S = 8.0  # longest a DNS ownership check may take
MEMORY_RESULTS_MAX = 50


def _memory_dict(m: Any) -> dict[str, Any]:
    """A Memory dataclass (agents.core.memory) as JSON-ready data."""
    from dataclasses import asdict, is_dataclass

    return asdict(m) if is_dataclass(m) and not isinstance(m, type) else dict(m)


def _plain_domain(raw: str) -> str:
    """A bare domain name, lower-cased and stripped. Anything else (URLs, paths, ports) is a 400."""
    cleaned = (raw or "").strip().lower()
    try:
        _, host = normalize_target(cleaned)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if host != cleaned:
        raise HTTPException(status_code=400, detail="give a plain domain name, such as example.gov.in")
    return host


def _ownership_body(domain: str, token: str, verified: bool) -> dict[str, Any]:
    return {
        "domain": domain,
        "verified": verified,
        "record_name": f"_kavach-verify.{domain}",
        "record_value": f"kavach-verify={token}",
        "token": token,
    }


def _valid_uuid(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError):
        return None


def _verdict_of(scan: dict[str, Any]) -> dict[str, Any] | None:
    if scan.get("level") is None:
        return None
    return {
        "target": scan.get("domain"),
        "risk_score": scan.get("risk_score"),
        "level": scan.get("level"),
        "headline": scan.get("headline"),
    }


def _evidence_url(file_path: str | None, base: Path) -> str | None:
    if not file_path:
        return None
    try:
        rel = Path(file_path).resolve().relative_to(base)
    except (ValueError, OSError):
        return None
    return "/api/evidence/" + rel.as_posix()


def _decorate_findings(findings: list[dict[str, Any]], base: Path) -> list[dict[str, Any]]:
    for f in findings:
        for ev in f.get("evidence", []):
            ev["url"] = _evidence_url(ev.get("file_path"), base)
    return findings


def _spawn(app: FastAPI, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
    """Run a job in the background. The task is kept in app.state.tasks so it is not garbage-collected."""
    task = asyncio.create_task(coro)
    app.state.tasks.add(task)
    task.add_done_callback(app.state.tasks.discard)
    return task


async def _background(app: FastAPI, scan_id: str, job: Coroutine[Any, Any, Any]) -> None:
    try:
        await job
    except Exception:  # noqa: BLE001 - run_scan handles its own failures; this is the last safety net
        log.exception("background job for scan %s crashed", scan_id)
    finally:
        app.state.broadcaster.finish(scan_id)
        app.state.recorder.close(scan_id)


async def _queue_full_scans(app: FastAPI, targets: list[str]) -> None:
    """Full scans (Librarian, Locksmith, report) of the new sites a hunt confirmed, one after another
    so they do not crowd the three desktops. Each target is the page Chameleon confirmed on that site,
    so the scan re-checks the hacked page; Librarian and Locksmith still cover the whole domain."""

    async def run_all() -> None:
        st = app.state
        for target in targets:
            try:
                _, host = normalize_target(target)
            except ValueError:
                log.warning("skipping follow-up scan of %r: not a valid target", target)
                continue
            scan_id = await create_scan_row(st.store, target=target, domain=host, kind="scan")
            st.broadcaster.open(scan_id)
            await _background(app, scan_id, run_scan(
                target, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
            ))

    _spawn(app, run_all())


def _scheduler_enabled(deps: AppDeps) -> bool:
    if deps.scheduler is not None:
        return deps.scheduler
    return os.environ.get("KAVACH_SCHEDULER") == "1"


def create_app(deps: AppDeps | None = None) -> FastAPI:
    deps = deps or AppDeps()
    build_settings = deps.settings if deps.settings is not None else get_settings()
    origins = sorted(
        {o.strip() for o in build_settings.api_cors_origins.split(",") if o.strip()} | {DEV_ORIGIN}
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        s = build_settings
        store = deps.store if deps.store is not None else await open_store(s)
        pool = load_browser_pool(s) if deps.browser_pool == "auto" else deps.browser_pool
        broadcaster = Broadcaster()
        recorder = ReplayRecorder(s.replay_dir)
        ctx = make_context(s, deps.llm, pool)
        registry = deps.registry if deps.registry is not None else default_registry
        sinks: list[Sink] = [broadcaster, recorder, StoreSink(store)]

        app.state.settings = s
        app.state.store = store
        app.state.pool = pool
        app.state.broadcaster = broadcaster
        app.state.recorder = recorder
        app.state.ctx = ctx
        app.state.registry = registry
        app.state.sinks = sinks
        app.state.check_limiter = RateLimiter()
        app.state.tasks = set()
        scheduler_on = _scheduler_enabled(deps)
        app.state.scheduler_on = scheduler_on
        if scheduler_on:
            every = float(os.environ.get("KAVACH_RECHECK_S", "21600"))
            _spawn(app, recheck_watchlist(store, every, ctx=ctx, sinks=sinks, registry=registry))
        try:
            yield
        finally:
            for task in list(app.state.tasks):
                task.cancel()
            await asyncio.gather(*app.state.tasks, return_exceptions=True)
            recorder.close_all()
            await store.close()

    auth = Auth(build_settings.kavach_access_key, build_settings.kavach_secret)
    app = FastAPI(title="Kavach API", version="0.1.0", lifespan=lifespan)
    # Auth is added before CORS so CORS is the outermost layer and its headers also appear on 401s.
    app.add_middleware(AuthMiddleware, auth=auth)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get("/api/auth/status")
    async def auth_status() -> dict[str, bool]:
        return {"auth_required": auth.enabled}

    @app.post("/api/auth/login")
    async def login(body: LoginIn, request: Request) -> dict[str, str]:
        client = request.client.host if request.client else "unknown"
        if auth.enabled:
            if auth.login_limiter.blocked(client):
                raise HTTPException(status_code=429, detail=LOGIN_DETAIL_BLOCKED,
                                    headers={"Retry-After": "60"})
            if not auth.key_matches(body.key):
                auth.login_limiter.record_failure(client)
                raise HTTPException(status_code=401, detail="wrong access key")
        token, expires_at = auth.issue("session", SESSION_TTL_S)
        media_ticket, media_expires_at = auth.issue("media", MEDIA_TTL_S)
        return {"token": token, "expires_at": expires_at,
                "media_ticket": media_ticket, "media_expires_at": media_expires_at}

    @app.get("/api/auth/media-ticket")
    async def media_ticket() -> dict[str, str]:
        ticket, expires_at = auth.issue("media", MEDIA_TTL_S)
        return {"ticket": ticket, "expires_at": expires_at}

    @app.get("/api/auth/verify")
    async def auth_verify(request: Request, t: str | None = None) -> dict[str, bool]:
        """For Caddy forward_auth: the ticket comes from `t`, or from the query of X-Forwarded-Uri."""
        if not auth.enabled:
            return {"ok": True}
        ticket = t or ticket_from_uri(request.headers.get("x-forwarded-uri", ""))
        if not auth.valid_media(ticket):
            raise HTTPException(status_code=401, detail="login required")
        return {"ok": True}

    @app.post("/api/scans")
    async def start_scan(body: ScanIn) -> dict[str, str]:
        target = body.target.strip()
        try:
            _, domain = normalize_target(target)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        st = app.state
        scan_id = await create_scan_row(st.store, target=target, domain=domain, kind="scan")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_scan(
            target, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
        )))
        return {"scan_id": scan_id}

    @app.get("/api/scans")
    async def list_scans(limit: int = 100) -> list[dict[str, Any]]:
        return await app.state.store.list_scans(limit=max(1, min(limit, 500)))

    @app.get("/api/scans/{scan_id}")
    async def get_scan(scan_id: str) -> dict[str, Any]:
        sid = _valid_uuid(scan_id)
        scan = await app.state.store.get_scan(sid) if sid else None
        if scan is None:
            raise HTTPException(status_code=404, detail="scan not found")
        findings = await app.state.store.get_findings(sid)
        return {
            "scan": scan,
            "findings": _decorate_findings(findings, app.state.settings.evidence_dir.resolve()),
            "verdict": _verdict_of(scan),
        }

    @app.get("/api/scans/{scan_id}/events")
    async def scan_events(scan_id: str) -> list[dict[str, Any]]:
        sid = _valid_uuid(scan_id)
        if sid is None or await app.state.store.get_scan(sid) is None:
            raise HTTPException(status_code=404, detail="scan not found")
        return await app.state.store.get_events(sid)

    @app.websocket("/api/ws/scans/{scan_id}")
    async def scan_socket(ws: WebSocket, scan_id: str) -> None:
        await ws.accept()
        if not auth.ws_allowed(ws.query_params.get("t", "")):
            await ws.close(code=1008, reason="login required")
            return
        sid = _valid_uuid(scan_id)
        st = app.state
        if sid is None or (await st.store.get_scan(sid)) is None:
            await ws.close(code=1008, reason="scan not found")
            return
        if not st.broadcaster.known(sid):
            # Not live in this process (finished long ago, or a restart): replay from the store.
            for ev in await st.store.get_events(sid):
                await ws.send_text(Event.model_validate(ev).model_dump_json())
            await ws.close()
            return
        queue, backlog, finished = st.broadcaster.subscribe(sid)
        try:
            for ev in backlog:  # backlog first ...
                await ws.send_text(ev.model_dump_json())
            if not finished:  # ... then live events until the scan is finished and drained
                while True:
                    try:
                        ev = await asyncio.wait_for(queue.get(), timeout=0.5)
                    except TimeoutError:
                        if st.broadcaster.is_done(sid) and queue.empty():
                            break
                        continue
                    await ws.send_text(ev.model_dump_json())
        except (WebSocketDisconnect, RuntimeError, OSError):
            return  # the client went away
        finally:
            st.broadcaster.unsubscribe(sid, queue)
        await _safe_close(ws)

    @app.post("/api/hunts")
    async def start_hunt(body: HuntIn) -> dict[str, str]:
        seeds = [s.strip() for s in body.seeds if s.strip()]
        st = app.state
        label = "hunt: " + (", ".join(seeds) if seeds else "default seeds")
        scan_id = await create_scan_row(st.store, target=label, domain="hunt", kind="hunt")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_hunt(
            seeds, store=st.store, sinks=st.sinks, ctx=st.ctx,
            max_queries=body.max_queries, scan_id=scan_id, registry=st.registry,
            follow_up=lambda hosts: _queue_full_scans(app, hosts),
        )))
        return {"scan_id": scan_id}

    @app.get("/api/watchlist")
    async def watchlist() -> list[dict[str, Any]]:
        return await app.state.store.list_watchlist()

    @app.post("/api/watchlist/{domain}/reported")
    async def watchlist_reported(domain: str, body: ReportedIn) -> dict[str, Any]:
        host = _plain_domain(domain)
        row = await app.state.store.mark_reported(host, body.reported, body.date, body.note)
        if row is None:
            raise HTTPException(status_code=404, detail="domain is not on the watchlist")
        return row

    @app.post("/api/watchlist/{domain}/recheck")
    async def watchlist_recheck(domain: str) -> dict[str, str]:
        host = _plain_domain(domain)
        st = app.state
        if await st.store.get_watch(host) is None:
            raise HTTPException(status_code=404, detail="domain is not on the watchlist")
        scan_id = await create_scan_row(st.store, target=host, domain=host, kind="scan")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_scan(
            host, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
        )))
        return {"scan_id": scan_id}

    @app.get("/api/domains/{domain}/ownership")
    async def domain_ownership(domain: str) -> dict[str, Any]:
        host = _plain_domain(domain)
        st = app.state.store
        own = await st.get_ownership(host)
        token = own["ownership_token"] if own else None
        if not token:
            token = secrets.token_urlsafe(18)
            await st.set_ownership_token(host, token)
        return _ownership_body(host, token, bool(own and own["verified_owner"]))

    @app.post("/api/domains/{domain}/ownership/verify")
    async def domain_ownership_verify(domain: str) -> dict[str, Any]:
        host = _plain_domain(domain)
        st = app.state.store
        own = await st.get_ownership(host)
        if own is None or not own["ownership_token"]:
            raise HTTPException(status_code=400, detail="no ownership token yet; call GET ownership first")
        record_name = f"_kavach-verify.{host}"
        expected = f"kavach-verify={own['ownership_token']}"
        try:
            info = await asyncio.wait_for(dns_tools.resolve(record_name), timeout=DNS_TIMEOUT_S)
        except TimeoutError:
            return {"domain": host, "verified": False, "found": [],
                    "detail": "The DNS lookup timed out. Try again in a minute."}
        except Exception:  # noqa: BLE001 - a failed lookup is "not verified", never a server error
            log.warning("ownership DNS lookup failed for a domain")
            return {"domain": host, "verified": False, "found": [],
                    "detail": "The DNS lookup failed. Try again later."}
        found = list(info.txt)
        if info.error:
            return {"domain": host, "verified": False, "found": found,
                    "detail": "The DNS lookup failed. Try again later."}
        if expected in found:
            await st.set_verified_owner(host)
            return {"domain": host, "verified": True, "found": found,
                    "detail": f"Verified. The TXT record at {record_name} matches."}
        return {"domain": host, "verified": False, "found": found,
                "detail": f"No matching TXT record at {record_name} yet. Add it, wait for DNS to update, "
                          "then check again."}

    @app.post("/api/twins")
    async def start_twins(body: TwinsIn) -> dict[str, str]:
        host = _plain_domain(body.domain)
        st = app.state
        scan_id = await create_scan_row(st.store, target=host, domain=host, kind="twins")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_twins(
            host, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
        )))
        return {"scan_id": scan_id}

    @app.post("/api/rootcause")
    async def start_root_cause(body: RootCauseIn) -> dict[str, str]:
        """Pathfinder on one site's stored evidence: how it was most likely hacked and why it stayed hacked."""
        host = _plain_domain(body.domain).removeprefix("www.")
        st = app.state
        scan_id = await create_scan_row(st.store, target=host, domain=host, kind="rootcause")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_root_cause(
            host, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
        )))
        return {"scan_id": scan_id}

    @app.post("/api/rootcause/backfill")
    async def backfill_root_causes(body: BackfillIn) -> dict[str, Any]:
        """Trace every confirmed-hacked site from stored evidence, one after another. No searches, no browsers."""
        st = app.state
        if body.domains:
            hosts = [_plain_domain(d).removeprefix("www.") for d in body.domains]
        else:
            red = [str(w.get("domain")) for w in await st.store.list_watchlist() if w.get("still_compromised")]
            red += [str(r["domain"]) for r in await st.store.scan_rows() if r.get("level") == "red"]
            hosts = [h.lower().removeprefix("www.") for h in red if h and "." in h]
        hosts = list(dict.fromkeys(hosts))
        if not body.redo:
            done = {str((r.get("data") or {}).get("site")) for r in await st.store.root_causes(1000)}
            hosts = [h for h in hosts if h not in done]

        async def run_all() -> None:
            for host in hosts:
                scan_id = await create_scan_row(st.store, target=host, domain=host, kind="rootcause")
                st.broadcaster.open(scan_id)
                await _background(app, scan_id, run_root_cause(
                    host, store=st.store, sinks=st.sinks, ctx=st.ctx, scan_id=scan_id, registry=st.registry,
                ))

        if hosts:
            _spawn(app, run_all())
        return {"queued": len(hosts), "domains": hosts}

    @app.get("/api/rootcauses")
    async def root_causes() -> dict[str, Any]:
        """The systemic view: compromise types, likely ways in, why sites stay hacked, and what links them."""
        return build_rootcauses(await app.state.store.root_causes(1000))

    @app.get("/api/campaigns")
    async def campaigns() -> dict[str, Any]:
        return build_campaigns(await app.state.store.confirmed_findings())

    @app.post("/api/sweeps")
    async def start_sweep(body: SweepIn) -> dict[str, str]:
        # Imported here so the API still starts in a build where the sweep runner is missing.
        from .orchestrator import run_sweep

        hosts = list(dict.fromkeys(_plain_domain(d) for d in body.domains))
        target = f"sweep: {len(hosts)} domains" if hosts else "sweep: known official domains"
        st = app.state
        scan_id = await create_scan_row(st.store, target=target, domain="sweep", kind="sweep")
        st.broadcaster.open(scan_id)
        _spawn(app, _background(app, scan_id, run_sweep(
            hosts, store=st.store, sinks=st.sinks, ctx=st.ctx, limit=body.limit, scan_id=scan_id,
            registry=st.registry, follow_up=lambda found: _queue_full_scans(app, found),
        )))
        return {"scan_id": scan_id}

    @app.get("/api/stats")
    async def stats() -> dict[str, Any]:
        return await app.state.store.stats()

    @app.get("/api/stats/timeseries")
    async def stats_timeseries(days: int = 90) -> list[dict[str, Any]]:
        rows = await app.state.store.scan_rows()
        return timeseries(rows, days=max(1, min(days, 365)))

    @app.get("/api/stats/regions")
    async def stats_regions() -> list[dict[str, Any]]:
        st = app.state.store
        rows = await st.scan_rows()
        meta = {str(d.get("domain")): d for d in await st.list_domains()}
        return regions(rows, meta)

    @app.get("/api/lookalikes")
    async def lookalikes(limit: int = 200) -> list[dict[str, Any]]:
        return await app.state.store.list_lookalikes(limit=max(1, min(limit, 500)))

    @app.post("/api/check")
    async def citizen_check(body: CheckIn, request: Request) -> dict[str, Any]:
        client = request.client.host if request.client else "unknown"
        if not app.state.check_limiter.allow(client):
            raise HTTPException(
                status_code=429,
                detail="Too many checks from this connection. Wait a minute and try again.",
                headers={"Retry-After": str(int(RATE_WINDOW_S))},
            )
        try:
            return await check_link(body.url, store=app.state.store, settings=app.state.settings)
        except CheckError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/api/desktops")
    async def desktops() -> list[dict[str, Any]]:
        st = app.state
        if st.pool is not None:
            return [{**d, "agent": None} for d in st.pool.describe()]
        novnc = st.settings.novnc
        return [
            {"id": f"desktop{i + 1}", "novnc_url": novnc[i] if i < len(novnc) else None,
             "busy": False, "agent": None}
            for i in range(len(st.settings.ws_endpoints))
        ]

    @app.get("/api/evidence/{path:path}")
    async def evidence(path: str) -> FileResponse:
        base = app.state.settings.evidence_dir.resolve()
        try:
            target = (base / path).resolve()
        except (OSError, ValueError) as e:
            raise HTTPException(status_code=404, detail="not found") from e
        if not target.is_relative_to(base) or not target.is_file():
            raise HTTPException(status_code=404, detail="not found")
        headers = {"X-Content-Type-Options": "nosniff"}
        if target.suffix.lower() in _ACTIVE_SUFFIXES:
            return FileResponse(target, media_type="text/plain; charset=utf-8", headers=headers)
        return FileResponse(target, headers=headers)

    @app.get("/api/reports/{report}")
    async def report(report: str) -> FileResponse:
        stem, _, ext = report.rpartition(".")
        sid = _valid_uuid(stem)
        if sid is None or ext not in _REPORT_MEDIA:
            raise HTTPException(status_code=404, detail="not found")
        folder = (app.state.settings.data_dir / "reports" / sid).resolve()
        files = sorted(folder.glob(f"*.{ext}")) if folder.is_dir() else []
        if not files:
            raise HTTPException(status_code=404, detail="report not ready")
        if ext == "zip":  # evidence pack (report, screenshots, findings, draft CERT-In email)
            return FileResponse(files[0], media_type=_REPORT_MEDIA[ext], filename=files[0].name,
                                headers={"X-Content-Type-Options": "nosniff"})
        return FileResponse(files[0], media_type=_REPORT_MEDIA[ext], headers=_SANDBOX_HEADERS)

    @app.get("/api/stix/{scan_id}")
    async def stix_bundle(scan_id: str) -> JSONResponse:
        sid = _valid_uuid(scan_id)
        scan = await app.state.store.get_scan(sid) if sid else None
        if scan is None:
            raise HTTPException(status_code=404, detail="scan not found")
        findings = await app.state.store.get_findings(sid)
        return JSONResponse(to_stix(scan, findings), media_type="application/stix+json;version=2.1")

    @app.get("/api/usage")
    async def get_usage() -> dict[str, Any]:
        """Free-tier limits and usage. Not in PUBLIC_ROUTES, so the auth middleware requires a session."""
        st = app.state
        return await usage_report(st.settings, store=st.store)

    @app.get("/api/scans/{scan_id}/cost")
    async def scan_cost(scan_id: str) -> dict[str, Any]:
        """Model calls, tokens and list-price cost of one scan, from the usage ledger."""
        sid = _valid_uuid(scan_id)
        if sid is None or await app.state.store.get_scan(sid) is None:
            raise HTTPException(status_code=404, detail="scan not found")
        from tools.usage import scan_cost as ledger_scan_cost

        s: Settings = app.state.settings
        return ledger_scan_cost(sid, data_dir=s.data_dir, usd_inr_rate=s.usd_inr_rate)

    @app.post("/api/guard/redact")
    async def guard_redact(body: GuardIn) -> dict[str, Any]:
        """Shows what the privacy guard masks before text reaches a model. The mapping is never returned."""
        from agents.core.pii import redact

        r = redact(body.text)
        return {"text": r.text, "counts": r.counts, "total": sum(r.counts.values())}

    @app.get("/api/memory")
    async def memory_search(q: str | None = None, k: int = 10) -> dict[str, Any]:
        from .orchestrator import get_memory

        memory = await get_memory(app.state.ctx)
        k = max(1, min(k, MEMORY_RESULTS_MAX))
        query = (q or "").strip()[:500]
        try:
            found = await memory.search(query, k) if query else await memory.recent(MEMORY_RESULTS_MAX)
        except Exception:  # noqa: BLE001 - the memory page must not take the API down
            log.exception("memory search failed")
            raise HTTPException(status_code=503, detail="memory is not available right now") from None
        return {"results": [_memory_dict(m) for m in found]}

    @app.get("/api/memory/stats")
    async def memory_stats() -> dict[str, Any]:
        from .orchestrator import get_memory

        memory = await get_memory(app.state.ctx)
        try:
            return dict(await memory.stats())
        except Exception:  # noqa: BLE001
            log.exception("memory stats failed")
            raise HTTPException(status_code=503, detail="memory is not available right now") from None

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        st = app.state
        s: Settings = st.settings
        db_ok = await st.store.ping()
        reachable = False
        if st.pool is not None:
            try:
                reachable = bool(await st.pool.available())
            except Exception:  # noqa: BLE001
                reachable = False
        keys: dict[str, bool] = {name: bool(getattr(s, field)) for name, field in _MODEL_KEY_FIELDS.items()}
        keys["langfuse"] = bool(s.langfuse_public_key and s.langfuse_secret_key)
        keys["telegram"] = bool(s.telegram_bot_token and s.telegram_chat_id)
        return {
            "status": "ok",
            "store": "postgres" if isinstance(st.store, PgStore) else "memory",
            "db": db_ok,
            "desktops": {"configured": len(s.ws_endpoints), "reachable": reachable},
            "model_keys": keys,
            "agents": st.registry.available(),
            "scheduler": st.scheduler_on,
        }

    return app


async def _safe_close(ws: WebSocket) -> bool:
    try:
        await ws.close()
        return True
    except (RuntimeError, OSError, WebSocketDisconnect):
        return False


def __getattr__(name: str) -> Any:
    """Lets `uvicorn apps.api.kavach_api.main:app` work without building the app at import time."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
