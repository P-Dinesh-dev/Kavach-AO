"""Watchlist re-check (Phase 5, durable-lite).

`recheck_watchlist` runs inside the API process when the env var KAVACH_SCHEDULER=1 is set. It re-scans
every watchlist domain on a fixed interval, updates `still_compromised` and `last_checked`, and alerts
only when a site changes state. It is in-process, so a restart loses the timer (the next round starts
immediately). Temporal is the planned upgrade: durable timers, retries and history.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import Any

from agents.core import AgentContext
from agents.core.events import Sink
from agents.core.settings import Settings

from . import alerts
from .orchestrator import create_scan_row, run_scan
from .registry import Registry
from .store import Store

log = logging.getLogger("kavach.scheduler")
SIX_HOURS_S = 6 * 60 * 60


async def _recheck_one(
    store: Store,
    item: dict[str, Any],
    *,
    ctx: AgentContext,
    sinks: Iterable[Sink],
    registry: Registry | None,
    settings: Settings,
) -> None:
    domain = item["domain"]
    url = f"https://{domain}/"
    was = bool(item.get("still_compromised"))
    sid = await create_scan_row(store, target=url, domain=domain, kind="scan")
    await run_scan(url, store=store, sinks=list(sinks), ctx=ctx, scan_id=sid, registry=registry)
    scan = await store.get_scan(sid) or {}
    level = scan.get("level")
    if level == "red":
        return  # run_scan's finish step already kept the watchlist and alerted on a new red
    if level == "green":
        await store.upsert_watchlist(domain, still_compromised=False, last_scan_id=sid)
        if was:
            await alerts.notify(
                {"level": level, "risk_score": scan.get("risk_score"),
                 "headline": f"{domain} is no longer flagged as compromised"},
                {"id": sid, "domain": domain},
                settings=settings,
            )
        return
    # amber, unknown or retry: inconclusive, so leave the state alone and only record the check
    await store.upsert_watchlist(domain, still_compromised=was, last_scan_id=sid)


async def recheck_watchlist(
    store: Store,
    every_s: float = SIX_HOURS_S,
    *,
    ctx: AgentContext,
    sinks: Iterable[Sink] = (),
    registry: Registry | None = None,
    iterations: int | None = None,
    sleep: Any = asyncio.sleep,
) -> int:
    """Re-scan the watchlist every `every_s` seconds. Returns how many domains were checked.

    `iterations` bounds the loop (used by tests); None runs until cancelled.
    """
    sink_list = list(sinks)
    checked = 0
    rounds = 0
    while iterations is None or rounds < iterations:
        rounds += 1
        for item in await store.list_watchlist():
            try:
                await _recheck_one(
                    store, item, ctx=ctx, sinks=sink_list, registry=registry, settings=ctx.settings
                )
                checked += 1
            except Exception:  # noqa: BLE001 - one bad domain must not stop the round
                log.exception("watchlist re-check failed for one domain")
        if iterations is not None and rounds >= iterations:
            break
        await sleep(every_s)
    return checked
