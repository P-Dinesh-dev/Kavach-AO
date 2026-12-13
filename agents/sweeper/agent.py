"""Sweeper: flags planted gambling pages from each official site's own robots.txt and sitemaps.

No search calls, so no SerpAPI quota. Only the site's robots.txt and sitemap files are requested. A page
URL that looks like gambling spam is listed as a lead and is never requested here. Chameleon re-checks
each lead live before anything is reported.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import tools.sitemap as sitemap
from agents.core import BaseAgent, Emitter, Finding
from agents.sweeper import domains as site_list
from tools.scoring import URL_SUSPICIOUS_MIN

log = logging.getLogger("kavach.sweeper")

SWEEP_CONCURRENCY = 6  # sites read at the same time
PER_SITE_S = 90.0  # hard cap for one site
BUDGET_MARGIN_S = 30.0  # kept free below the orchestrator's time limit
MAX_PER_HOST = 5  # findings kept per site


@dataclass
class _Outcome:
    host: str
    error: str | None = None
    findings: list[Finding] = field(default_factory=list)


class SweeperAgent(BaseAgent):
    name = "sweeper"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        host = site_list.clean_host(target)
        if not host:
            return []
        return await self.sweep([host], emit, limit=1)

    async def sweep(self, domains: list[str], emit: Emitter, limit: int = 40) -> list[Finding]:
        settings = self.settings
        limit = max(1, min(int(limit), 500))
        store = [d for d in (self.ctx.extra.get("store_domains") or []) if isinstance(d, str)]
        if domains:
            hosts, rejected = site_list.official_hosts(domains)
            if rejected:
                await emit.step(f"Skipped {rejected} entr{'y' if rejected == 1 else 'ies'} that are not official sites")
        else:
            fresh = site_list.available_hosts(settings, store)
            archive = [] if len(fresh) >= limit else await site_list.archive_hosts()
            hosts = site_list.pick_domains(settings, limit, store, cc_hosts=archive)
        hosts = hosts[:limit]
        if not hosts:
            await emit.step("Sitemaps: no official sites to read yet")
            return []

        known = site_list.frontier_hosts(settings)[1]
        await emit.step(f"Sitemaps: reading robots.txt and sitemaps of {len(hosts)} official site(s)")
        deadline = time.monotonic() + max(10.0, float(settings.agent_time_limit_s) - BUDGET_MARGIN_S)
        gate = asyncio.Semaphore(SWEEP_CONCURRENCY)
        outcomes = await asyncio.gather(*(self._one(h, gate, deadline, known) for h in hosts))

        findings: list[Finding] = []
        attempted: list[str] = []
        checked = skipped = flagged_sites = flagged_pages = 0
        for outcome in outcomes:
            if outcome is None:  # out of time before this site started: not attempted, not counted as swept
                skipped += 1
                continue
            attempted.append(outcome.host)
            if outcome.error:  # counted as skipped, never as clean
                skipped += 1
                continue
            checked += 1
            if outcome.findings:
                flagged_sites += 1
                flagged_pages += len(outcome.findings)
                findings.extend(outcome.findings)
        site_list.mark_swept(settings, attempted)

        findings.sort(key=lambda f: (not f.data["new_site"], -f.severity))
        tail = f"; {skipped} skipped (no answer, errors or out of time)" if skipped else ""
        await emit.step(
            f"Sitemaps: checked {checked} sites, {flagged_pages} suspicious pages on {flagged_sites} site(s){tail}"
        )
        return findings

    async def _one(
        self, host: str, gate: asyncio.Semaphore, deadline: float, known: set[str]
    ) -> _Outcome | None:
        # Each host appears once in the list, so one task reads it at a time. The HTTP helper spaces
        # requests to the same registrable domain apart.
        async with gate:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                return await asyncio.wait_for(self._read_site(host, known), timeout=min(PER_SITE_S, remaining))
            except TimeoutError:
                return _Outcome(host, error="timed out")
            except Exception as exc:  # noqa: BLE001 - one bad site must not stop the sweep
                log.warning("sweep of %s failed: %s", host, exc)
                return _Outcome(host, error=type(exc).__name__)

    async def _read_site(self, host: str, known: set[str]) -> _Outcome:
        read = await sitemap.read_site(host)
        if not read.reachable:
            return _Outcome(host, error="; ".join(read.errors[:2]) or "no answer")
        new_site = host not in known
        candidates = list(dict.fromkeys([*read.suspicious_sitemaps, *read.urls]))
        scored = []
        for url in candidates:
            score = sitemap.path_score(url)
            if score.score >= URL_SUSPICIOUS_MIN:
                scored.append((score.score, url, score))
        scored.sort(key=lambda item: -item[0])
        findings = [self._finding(host, url, score, new_site) for _, url, score in scored[:MAX_PER_HOST]]
        return _Outcome(host, findings=findings)

    def _finding(self, host: str, url: str, score, new_site: bool) -> Finding:
        path = urlsplit(url).path or "/"
        words = f"with words: {', '.join(score.terms[:5])}" if score.terms else f"({'; '.join(score.reasons)})"
        reason = f"sitemap lists {path} {words}"
        return Finding(
            agent=self.name,
            kind="suspect_url",
            severity=score.score,
            summary=f"Possible gambling spam on {host}: {reason}.",
            evidence=[url],
            url=url,
            data={
                "source": "sitemap",
                "new_site": new_site,
                "host": host,
                "domain": host,
                "reason": reason,
                "reasons": list(score.reasons),
                "score": score.score,
                "judged_by": "rules",
                "query": "",
                "pivot_from": None,
            },
        )
