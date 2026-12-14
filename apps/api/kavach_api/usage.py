"""Free-tier and usage report for GET /api/usage (owner only, behind the access key when it is on).

Limits come from config/free_tiers.json. Used counts come from the local call ledger (tools/usage.py) and,
where a provider offers one, from a live account check. Live checks are cached for 5 minutes, time out after
8 seconds, and never put a key in their error text: a failure is reported as a status code or exception name.
Only key fingerprints (first 8 hex chars of sha256) are shown, so a rotation is visible without exposing keys.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from agents.core.settings import ROOT, Settings
from tools import usage as ledger

LIVE_TTL_S = 300.0
LIVE_TIMEOUT_S = 8.0
CATALOG_PATH = ROOT / "config" / "free_tiers.json"
_UNITS = {"requests": "requests", "tokens": "tokens", "searches": "searches", "credit_usd": "USD", "storage_mb": "MB"}
_WINDOWS = {"day": "today", "month": "this_month"}
_live_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def clear_live_cache() -> None:
    _live_cache.clear()


def _env_value(settings: Settings, name: str) -> str:
    """Settings field first (it reads .env itself), then the process environment. Never logged."""
    value = getattr(settings, name.lower(), None)
    if isinstance(value, str) and value:
        return value
    return os.environ.get(name, "")


def _fingerprint(value: str) -> str | None:
    if not value:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def _next_reset(period: str, now: datetime) -> str | None:
    if period == "day":
        nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "month":
        first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        nxt = (first + timedelta(days=32)).replace(day=1)
    else:
        return None
    return nxt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _describe(exc: BaseException) -> str:
    """Error text without the URL or key. httpx messages embed the request URL, so they are not used."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, TimeoutError | httpx.TimeoutException):
        return "timed out"
    return f"request failed ({type(exc).__name__})"


async def _live_serpapi(key: str) -> dict[str, Any]:
    # account.json does not consume a search. The key travels in the query string, as SerpAPI requires.
    async with httpx.AsyncClient(timeout=LIVE_TIMEOUT_S) as client:
        resp = await client.get("https://serpapi.com/account.json", params={"api_key": key})
    resp.raise_for_status()
    data = resp.json()
    return {
        "plan_searches_left": data.get("plan_searches_left"),
        "searches_per_month": data.get("searches_per_month"),
        "this_month_usage": data.get("this_month_usage"),
    }


async def _live_openrouter(key: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=LIVE_TIMEOUT_S) as client:
        resp = await client.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
    resp.raise_for_status()
    data = (resp.json() or {}).get("data") or {}
    return {
        "usage": data.get("usage"),
        "limit": data.get("limit"),
        "is_free_tier": data.get("is_free_tier"),
        "rate_limit": data.get("rate_limit"),
    }


async def _live_supabase(store: Any) -> dict[str, Any] | None:
    """Database size through the store's own asyncpg pool. None (skipped) when the store is in memory."""
    pool = getattr(store, "_pool", None)
    if pool is None or not hasattr(pool, "fetchval"):
        return None
    size = await pool.fetchval("select pg_database_size(current_database())")
    return {"database_mb": round(int(size) / (1024 * 1024), 1)}


async def _cached_live(cache_key: str, fetch: Callable[[], Awaitable[dict[str, Any] | None]]) -> dict[str, Any] | None:
    now = time.monotonic()
    hit = _live_cache.get(cache_key)
    if hit is not None and now - hit[0] < LIVE_TTL_S:
        return hit[1]
    try:
        result: dict[str, Any] | None = await asyncio.wait_for(fetch(), LIVE_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 - every failure becomes a status line, never a 500
        result = {"error": _describe(exc)}
    _live_cache[cache_key] = (now, result)
    return result


def _used(
    limit: dict[str, Any],
    *,
    ledger_on: bool,
    provider_stats: dict[str, Any] | None,
    live: dict[str, Any] | None,
) -> int | float | None:
    live_field = limit.get("live_field")
    if live_field and live and live.get(live_field) is not None:
        return live[live_field]
    if not ledger_on or limit["metric"] not in ("requests", "searches", "tokens"):
        return None
    window = _WINDOWS.get(limit["period"])
    if window is None:
        return None
    if provider_stats is None:
        bucket: dict[str, int] | None = None
    else:
        model = limit.get("per_model")
        if model:
            bucket = (provider_stats.get("models") or {}).get(model, {}).get(window)
        else:
            bucket = provider_stats.get(window)
    if bucket is None:
        return 0  # ledger is on for this service and has no calls in the window
    if limit["metric"] == "tokens":
        return bucket["tokens_in"] + bucket["tokens_out"]
    return bucket["requests"]


def _limit_row(
    limit: dict[str, Any], *, ledger_on: bool, provider_stats: dict[str, Any] | None,
    live: dict[str, Any] | None, now: datetime,
) -> dict[str, Any]:
    used = _used(limit, ledger_on=ledger_on, provider_stats=provider_stats, live=live)
    cap = limit["limit"]
    percent = round(used / cap * 100, 1) if used is not None and cap else None
    return {
        "label": limit["label"],
        "used": used,
        "limit": cap,
        "unit": limit.get("unit") or _UNITS.get(limit["metric"], limit["metric"]),
        "period": limit["period"],
        "percent": percent,
        "reset_at": _next_reset(limit["period"], now),
    }


def _status(configured: bool, limits: list[dict[str, Any]]) -> str:
    if not configured:
        return "not_configured"
    percents = [row["percent"] for row in limits if row["percent"] is not None]
    if not percents:
        return "unknown"
    top = max(percents)
    if top >= 100:
        return "exhausted"
    if top >= 80:
        return "warn"
    return "ok"


def _live_check(service_id: str, settings: Settings, store: Any, key: str) -> Awaitable[dict[str, Any] | None] | None:
    """The live check for a service, or None when the provider has none. Keyed to the key fingerprint."""
    if service_id == "serpapi" and key:
        return _cached_live(f"serpapi:{_fingerprint(key)}", lambda: _live_serpapi(key))
    if service_id == "openrouter" and key:
        return _cached_live(f"openrouter:{_fingerprint(key)}", lambda: _live_openrouter(key))
    if service_id == "supabase" and getattr(store, "_pool", None) is not None:
        return _cached_live("supabase:db", lambda: _live_supabase(store))
    return None


async def usage_report(settings: Settings, *, store: Any = None, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Shape: {generated_at, note, providers: [{id, name, category, configured, key_fingerprint, limits,
    live, status, rotate_hint, docs_url, console_url}]}. No key value appears anywhere in the result."""
    cat = catalog if catalog is not None else load_catalog()
    now = datetime.now(UTC)
    full = ledger.summary(days=31, data_dir=settings.data_dir)
    history = full["providers"]

    prepared: list[tuple[dict[str, Any], str | None, bool, Awaitable[dict[str, Any] | None] | None]] = []
    for svc in cat["services"]:
        env_names: list[str] = svc.get("env_vars", [])
        values = [_env_value(settings, name) for name in env_names]
        configured = bool(values) and all(values)
        key = values[0] if values else ""
        live_call = _live_check(svc["id"], settings, store, key) if configured else None
        prepared.append((svc, _fingerprint(key) if configured else None, configured, live_call))

    live_results = await asyncio.gather(*(call if call is not None else _none() for _, _, _, call in prepared))

    providers: list[dict[str, Any]] = []
    for (svc, fingerprint, configured, _live_call), live in zip(prepared, live_results, strict=True):
        ledger_on = bool(svc.get("ledger"))
        stats = history.get(svc["id"]) if ledger_on else None
        limits = [
            _limit_row(lim, ledger_on=ledger_on, provider_stats=stats, live=live, now=now)
            for lim in svc.get("limits", [])
        ]
        providers.append({
            "id": svc["id"],
            "name": svc["name"],
            "category": svc["category"],
            "configured": configured,
            "key_fingerprint": fingerprint,
            "limits": limits,
            "live": live,
            "status": _status(configured, limits),
            "rotate_hint": svc.get("rotate_hint", ""),
            "docs_url": svc.get("docs_url", ""),
            "console_url": svc.get("console_url", ""),
        })

    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": cat.get("note", ""),
        "providers": providers,
        "costs": _costs(full, settings),
    }


def _costs(full: dict[str, Any], settings: Settings) -> dict[str, Any]:
    """List-price cost of the last 31 days of model calls (from each provider's daily history), in USD and INR,
    plus how many personal details the privacy guard masked."""
    rate = float(getattr(settings, "usd_inr_rate", 85.0) or 85.0)
    by_provider = []
    total_usd = 0.0
    masked = 0
    for name, stats in (full.get("providers") or {}).items():
        days = [d for d in stats.get("daily") or [] if isinstance(d, dict)]
        usd = sum(float(d.get("cost_usd") or 0.0) for d in days)
        requests = sum(int(d.get("requests") or 0) for d in days)
        masked += sum(int(d.get("pii_redactions") or 0) for d in days)
        total_usd += usd
        if requests:
            by_provider.append({"provider": name, "cost_usd": round(usd, 6), "requests": requests})
    by_provider.sort(key=lambda r: (-r["cost_usd"], -r["requests"], r["provider"]))
    return {
        "days": int(full.get("days") or 31),
        "cost_usd": round(total_usd, 6),
        "cost_inr": round(total_usd * rate, 2),
        "pii_redactions": masked,
        "by_provider": by_provider,
        "usd_inr_rate": rate,
        "note": "List prices: what the same calls would cost on paid plans. Free tiers bill nothing.",
    }


async def _none() -> None:
    return None
