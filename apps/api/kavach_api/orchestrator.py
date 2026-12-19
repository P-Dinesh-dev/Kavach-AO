"""LangGraph orchestration for Kavach.

Scan:  prepare -> chameleon | librarian | locksmith | victim_sim (in parallel) -> translator -> finish
       victim_sim runs only with a live desktop; without one it is skipped with a step event.
       finish: a green verdict clears the compromised flag of a listed site (a clean re-check).
Hunt:  hunt -> confirm (top official suspects, new sites first, one at a time) -> summary
       -> follow_up(new confirmed sites): the API queues a full scan of each (Librarian, Locksmith,
          report), because a hunt itself runs only the Hunter and Chameleon.
Sweep: sweep -> confirm -> summary -> follow_up, the same as a hunt, with the Sweeper as the source.
Twins: twins -> summary

Every agent runs through `run_with_limits`, so a crash or a timeout becomes a `retry_later` finding and
the graph still finishes. A missing agent module (not yet built, or broken) is handled the same way.
"""

from __future__ import annotations

import asyncio
import json
import logging
import operator
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict
from urllib.parse import urlsplit

from langgraph.graph import END, START, StateGraph

from agents.core import AgentContext, Emitter, Finding, Verdict, run_with_limits
from agents.core.context import scan_scope
from agents.core.events import Sink
from agents.core.llm import JUDGE_TIMEOUT_S, LLM
from agents.core.memory import AgentMemory, NullMemory, open_memory
from agents.core.settings import Settings, get_settings

from . import alerts
from .registry import Registry, default_registry
from .store import Store

log = logging.getLogger("kavach.orchestrator")

CHECKERS = ("chameleon", "librarian", "locksmith")
# Findings that mean "this site is compromised" (used for watchlist and hunt summaries and STIX).
CONFIRMED_KINDS = frozenset({"cloaking", "injected_spam", "redirect_hijack"})
OFFICIAL_SUFFIXES = ("gov.in", "nic.in", "ac.in", "edu.in", "res.in")
MAX_CONFIRMED = 3
MAX_AUTO_SCANS = 3  # new confirmed sites per hunt that get a full scan queued
FollowUp = Callable[[list[str]], Awaitable[None]]
_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$"
)


# --- targets -----------------------------------------------------------------------------------


def normalize_target(target: str) -> tuple[str, str]:
    """Return (url, domain). Accepts a URL or a bare domain. Raises ValueError on anything else."""
    raw = (target or "").strip()
    if not raw:
        raise ValueError("target is empty")
    candidate = raw if "://" in raw else f"https://{raw}"
    parts = urlsplit(candidate)
    if parts.scheme not in ("http", "https"):
        raise ValueError("only http and https targets are supported")
    host = (parts.hostname or "").lower().rstrip(".")
    if not _DOMAIN_RE.match(host) and not _lab_host_allowed(host):
        raise ValueError("target is not a valid domain name")
    has_path = parts.path not in ("", "/")
    url = candidate if ("://" in raw or has_path) else f"https://{host}/"
    return url, host


def _lab_host_allowed(host: str) -> bool:
    """Loopback / private IPs, localhost and *.test hosts are allowed only in lab mode."""
    if not get_settings().allow_lab_targets:
        return False
    if host in ("localhost",) or host.endswith((".test", ".localhost")):
        return True
    import ipaddress

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def is_official_host(host: str) -> bool:
    return any(host == s or host.endswith("." + s) for s in OFFICIAL_SUFFIXES)


def _host(url: str | None) -> str:
    try:
        return (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""


# --- state -------------------------------------------------------------------------------------


class ScanState(TypedDict, total=False):
    target: str
    url: str
    domain: str
    scan_id: str
    findings: Annotated[list[Finding], operator.add]
    verdict: dict[str, Any] | None


class HuntState(TypedDict, total=False):
    scan_id: str
    findings: Annotated[list[Finding], operator.add]


class SweepState(TypedDict, total=False):
    scan_id: str
    findings: Annotated[list[Finding], operator.add]


class TwinsState(TypedDict, total=False):
    scan_id: str
    domain: str
    findings: Annotated[list[Finding], operator.add]


@dataclass
class _Run:
    scan_id: str
    store: Store
    sinks: list[Sink]
    ctx: AgentContext
    registry: Registry
    follow_up: FollowUp | None = None  # hunts: called with new confirmed hosts to queue full scans
    started: float = field(default_factory=time.monotonic)  # for the scan's total time budget

    @property
    def quick(self) -> bool:
        return self.ctx.extra.get("scan_mode") == "quick"

    def checker_limit(self) -> float | None:
        return self.settings.scan_checker_limit_s if self.quick else None

    def tail_limit(self, cap: float, floor: float) -> float | None:
        return self.left_s(cap, floor) if self.quick else None

    def left_s(self, cap: float, floor: float) -> float:
        """Time a late phase may use: its cap, cut to what is left of the scan's total budget (never below floor)."""
        left = self.settings.scan_total_budget_s - (time.monotonic() - self.started)
        return max(floor, min(cap, left))

    @property
    def settings(self) -> Settings:
        assert self.ctx.settings is not None
        return self.ctx.settings

    def emitter(self) -> Emitter:
        return Emitter(self.scan_id, "orchestrator", self.sinks)


def _retry(agent: str, url: str | None, summary: str) -> Finding:
    """A retry_later finding: a timeout, a failure, or a missing agent. Never 'clean'."""
    return Finding(agent=agent, kind="retry_later", severity=0, summary=summary, url=url)


async def _run_agent(
    run: _Run, name: str, *, arg: str, url: str | None, emit: Emitter, limit_s: float | None = None
) -> list[Finding]:
    """Run one named agent under its time limit. Never raises."""
    child = emit.child(name)
    cls = run.registry.get(name)
    if cls is None:
        await child.status("skipped", f"{name} is not available in this build")
        return [_retry(name, url, f"{name} is not available in this build; retry later.")]
    try:
        agent = cls(run.ctx)
    except Exception as e:  # noqa: BLE001
        log.exception("agent %s failed to start", name)
        await child.error(f"could not start ({type(e).__name__})")
        await child.status("failed", type(e).__name__)
        return [_retry(name, url, f"{name} could not start ({type(e).__name__}); retry later.")]
    findings = await run_with_limits(agent, arg, child, limit_s or run.settings.agent_time_limit_s)
    for f in findings:
        if f.url == arg:  # keep the record pointing at the page, not at a JSON payload
            f.url = url
    return findings


async def _call_with_limits(
    run: _Run,
    name: str,
    label: str,
    cls: type,
    child: Emitter,
    call: Callable[[Any], Awaitable[list[Finding]]],
) -> list[Finding]:
    """Build a discovery agent (Hunter or Sweeper) and run one call on it under the time limit. Never raises."""
    await child.status("running")
    try:
        agent = cls(run.ctx)
        found = await asyncio.wait_for(call(agent), timeout=run.settings.agent_time_limit_s)
    except TimeoutError:
        await child.error("time limit reached")
        await child.status("failed", "timed out")
        return [_retry(name, None, f"{label} ran out of time; retry later.")]
    except Exception as e:  # noqa: BLE001
        log.exception("%s failed", name)
        await child.error(f"{type(e).__name__}: {e}")
        await child.status("failed", type(e).__name__)
        return [_retry(name, None, f"{label} failed ({type(e).__name__}); retry later.")]
    for f in found:
        await child.finding(f)
    await child.status("done", f"{len(found)} finding(s)")
    return list(found)


async def get_memory(ctx: AgentContext) -> AgentMemory:
    """The long-term memory for this context, opened once and kept in ctx.extra. Never raises: NullMemory instead.
    Opening is cheap (no connection yet), so it never slows API startup."""
    try:
        memory = ctx.extra.get("memory")
        if memory is None:
            llm = ctx.llm if ctx.llm is not None else LLM(ctx.settings)
            memory = open_memory(ctx.settings, llm)
            ctx.extra["memory"] = memory
        return memory
    except Exception:  # noqa: BLE001 - memory is optional; a scan never depends on it
        log.warning("memory unavailable; continuing without it")
        return NullMemory()


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _spam_memory_text(f: Finding, host: str) -> str:
    """Short plain summary of one confirmed spam finding: summary, Googlebot title, spam terms, redirect host."""
    profiles: dict[str, Any] = _as_dict((f.data or {}).get("profiles"))
    views: dict[str, dict[str, Any]] = {k: _as_dict(v) for k, v in profiles.items()}
    parts = [(f.summary or f.kind).rstrip(". ")]
    title = str(views.get("googlebot", {}).get("title") or "").strip()
    if title:
        parts.append(f"Googlebot title: {title[:120]}")
    terms = sorted({str(t) for view in views.values() for t in (view.get("spam_terms") or [])})
    if terms:
        parts.append("Spam terms: " + ", ".join(terms[:10]))
    for name in ("mobile_google", "googlebot", "desktop"):
        final_host = _host(str(views.get(name, {}).get("final_url") or ""))
        if final_host and final_host != host:
            parts.append(f"Redirects to {final_host}")
            break
    return ". ".join(parts)


async def _remember_confirmed(run: _Run, findings: list[Finding]) -> None:
    """Confirmed spam findings go to long-term memory. Failures are logged and never fail the scan."""
    confirmed = [f for f in findings if f.kind in CONFIRMED_KINDS]
    if not confirmed:
        return
    from apps.api.kavach_api.campaigns import (
        spam_hosts,  # lazy: the campaigns module loads the clustering stack
    )

    memory = await get_memory(run.ctx)
    for f in confirmed:
        host = _host(f.url)
        if not host:
            continue
        try:
            hosts = sorted(spam_hosts(f.model_dump(mode="json")))
            await memory.remember(
                "spam_page",
                host,
                _spam_memory_text(f, host),
                agent=f.agent,
                data={"url": f.url, "kind": f.kind, "scan_id": run.scan_id, "spam_hosts": hosts[:20]},
            )
        except Exception as e:  # noqa: BLE001 - memory is best effort
            log.warning("could not remember a %s finding (%s)", f.kind, type(e).__name__)


async def _remember_site_history(run: _Run, domain: str, verdict: Verdict) -> None:
    try:
        memory = await get_memory(run.ctx)
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        await memory.remember(
            "site_history",
            domain,
            f"{day}: verdict {verdict.level} ({verdict.risk_score}) — {verdict.headline}",
            agent="orchestrator",
            data={"scan_id": run.scan_id, "level": verdict.level, "risk_score": verdict.risk_score},
        )
    except Exception as e:  # noqa: BLE001 - memory is best effort
        log.warning("could not remember site history (%s)", type(e).__name__)


async def _persist(run: _Run, findings: list[Finding], emit: Emitter) -> None:
    if not findings:
        return
    try:
        await run.store.add_findings(run.scan_id, findings)
    except Exception as e:  # noqa: BLE001 - losing the DB write must not stop the scan
        log.exception("could not save findings")
        await emit.error(f"could not save {len(findings)} finding(s) ({type(e).__name__})")
    await _remember_confirmed(run, findings)


def _final_verdict(state: ScanState) -> Verdict:
    """The translator's verdict. If the translator did not finish, the verdict is 'unknown'."""
    findings = list(state.get("findings", []))
    report = next((f for f in reversed(findings) if f.kind == "report"), None)
    raw = report.data.get("verdict") if report is not None else None
    if isinstance(raw, Verdict):
        return raw
    if isinstance(raw, dict):
        try:
            return Verdict.model_validate(raw)
        except ValueError:
            log.warning("translator verdict did not validate; using unknown")
    return Verdict(
        target=state.get("domain", ""),
        risk_score=0,
        level="unknown",
        headline="No verdict: the report step did not finish. Retry later.",
        findings=findings,
    )


async def _mark_red(run: _Run, domain: str, verdict: Verdict, emit: Emitter) -> None:
    """Watchlist upsert on every red verdict; alert only when the site was not already listed as compromised.

    The watchlist holds confirmed compromised *official* sites only: lab targets and other hosts never enter it.
    """
    if not is_official_host(domain):
        await emit.emit("log", f"{domain} is not an official domain: not added to the watchlist")
        return
    prev = await run.store.get_watch(domain)
    was = bool(prev and prev.get("still_compromised"))
    await run.store.upsert_watchlist(domain, still_compromised=True, last_scan_id=run.scan_id)
    if was:
        return
    sent = await alerts.notify(
        verdict.model_dump(mode="json"), {"id": run.scan_id, "domain": domain}, settings=run.settings
    )
    if sent:
        await emit.emit("log", "Telegram alert sent")


async def _clear_on_recheck(run: _Run, domain: str, emit: Emitter) -> None:
    """A green full scan of a listed site that is still flagged clears the flag. Only green does this."""
    prev = await run.store.get_watch(domain)
    if prev is None or not prev.get("still_compromised"):
        return
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    await run.store.upsert_watchlist(
        domain,
        still_compromised=False,
        last_scan_id=run.scan_id,
        notes=f"Clean on re-check {day} (scan {run.scan_id[:8]})",
    )
    await emit.step(f"{domain} now looks clean; the watchlist no longer marks it as compromised")


def _new_confirmed(findings: list[Finding], confirmed: set[str]) -> list[tuple[str, str]]:
    """(host, page) for confirmed hosts the Hunter marked as new sites, in the order it reported them.

    The page is the URL Chameleon confirmed (its most severe finding), so the follow-up full scan
    checks the hacked page itself, not just the homepage, which is often clean on a cloaked site."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for f in findings:
        host = _host(f.url) if f.url else ""
        if f.kind == "suspect_url" and (f.data or {}).get("new_site") and host in confirmed and host not in seen:
            hits = [c for c in findings if c.kind in CONFIRMED_KINDS and c.url and _host(c.url) == host]
            best = max(hits, key=lambda c: c.severity) if hits else None
            out.append((host, best.url if best and best.url else host))
            seen.add(host)
    return out


def _top_official_suspects(findings: Iterable[Finding], limit: int = MAX_CONFIRMED) -> list[Finding]:
    cands = [
        f for f in findings
        if f.kind == "suspect_url" and f.url and is_official_host(_host(f.url))
    ]
    # Browser time goes to sites the Hunter has not reported before, then to the most severe.
    cands.sort(key=lambda f: (not bool((f.data or {}).get("new_site")), -f.severity))
    seen: set[str] = set()
    out: list[Finding] = []
    for f in cands:
        host = _host(f.url)
        if host in seen:  # one confirmation per site: spend browser time on distinct sites
            continue
        seen.add(host)
        out.append(f)
        if len(out) >= limit:
            break
    return out


# --- graphs ------------------------------------------------------------------------------------


def build_scan_graph(run: _Run) -> Any:
    emit = run.emitter()

    async def prepare(state: ScanState) -> dict[str, Any]:
        url, domain = normalize_target(state["target"])
        await emit.step(f"Target normalised to {domain}", url=url, domain=domain)
        return {"url": url, "domain": domain}

    async def chameleon(state: ScanState) -> dict[str, Any]:
        found = await _run_agent(run, "chameleon", arg=state["url"], url=state["url"], emit=emit,
                                  limit_s=run.checker_limit())
        await _persist(run, found, emit)
        return {"findings": found}

    async def librarian(state: ScanState) -> dict[str, Any]:
        found = await _run_agent(run, "librarian", arg=state["domain"], url=state["domain"], emit=emit,
                                  limit_s=run.checker_limit())
        await _persist(run, found, emit)
        return {"findings": found}

    async def locksmith(state: ScanState) -> dict[str, Any]:
        found = await _run_agent(run, "locksmith", arg=state["domain"], url=state["domain"], emit=emit,
                                  limit_s=run.checker_limit())
        await _persist(run, found, emit)
        return {"findings": found}

    async def victim_sim(state: ScanState) -> dict[str, Any]:
        if run.ctx.browser is None:  # the phone visit needs a live desktop
            await emit.step("Victim Simulator skipped: no live desktop")
            return {}
        found = await _run_agent(run, "victim_sim", arg=state["url"], url=state["url"], emit=emit,
                                  limit_s=run.checker_limit())
        await _persist(run, found, emit)
        return {"findings": found}

    async def pathfinder(state: ScanState) -> dict[str, Any]:
        """How the site was most likely hacked and why it stayed hacked, from every checker's findings."""
        try:
            history = await run.store.domain_history(state["domain"])
        except Exception:  # noqa: BLE001 - history only sharpens the re-infection check
            history = []
        try:
            peers = [
                {"site": (r.get("data") or {}).get("site"), "keys": (r.get("data") or {}).get("systemic_keys") or {}}
                for r in await run.store.root_causes(300)
            ]
        except Exception:  # noqa: BLE001 - peers only add the cross-site links
            peers = []
        payload = json.dumps(
            {
                "target": state["domain"],
                "scan_id": run.scan_id,
                "findings": [f.model_dump(mode="json") for f in state.get("findings", [])],
                "history": history,
                "peers": [p for p in peers if p["site"] and p["site"] != state["domain"]],
            },
            ensure_ascii=False,
            default=str,
        )
        found = await _run_agent(run, "pathfinder", arg=payload, url=state["domain"], emit=emit,
                                  limit_s=run.tail_limit(run.settings.scan_pathfinder_limit_s, 8))
        await _persist(run, found, emit)
        return {"findings": found}

    async def translator(state: ScanState) -> dict[str, Any]:
        payload = json.dumps(
            {
                "target": state["domain"],
                "scan_id": run.scan_id,
                "findings": [f.model_dump(mode="json") for f in state.get("findings", [])],
            },
            ensure_ascii=False,
            default=str,
        )
        found = await _run_agent(run, "translator", arg=payload, url=state["domain"], emit=emit,
                                  limit_s=run.tail_limit(run.settings.scan_translator_limit_s, 22))
        await _persist(run, found, emit)
        return {"findings": found}

    async def finish(state: ScanState) -> dict[str, Any]:
        verdict = _final_verdict(state)
        await run.store.finish_scan(
            run.scan_id,
            risk_score=verdict.risk_score,
            level=verdict.level,
            headline=verdict.headline,
            status="done",
        )
        if verdict.level == "red":
            await _mark_red(run, state["domain"], verdict, emit)
        elif verdict.level == "green":
            await _clear_on_recheck(run, state["domain"], emit)
        await _remember_site_history(run, state["domain"], verdict)
        await emit.emit("verdict", verdict.headline, **verdict.model_dump(mode="json"))
        return {"verdict": verdict.model_dump(mode="json")}

    g: StateGraph = StateGraph(ScanState)
    g.add_node("prepare", prepare)
    g.add_node("chameleon", chameleon)
    g.add_node("librarian", librarian)
    g.add_node("locksmith", locksmith)
    g.add_node("victim_sim", victim_sim)
    g.add_node("pathfinder", pathfinder)
    g.add_node("translator", translator)
    g.add_node("finish", finish)
    g.add_edge(START, "prepare")
    for name in (*CHECKERS, "victim_sim"):
        g.add_edge("prepare", name)
    g.add_edge([*CHECKERS, "victim_sim"], "pathfinder")  # join: waits for every parallel node
    g.add_edge("pathfinder", "translator")
    g.add_edge("translator", "finish")
    g.add_edge("finish", END)
    return g.compile()


async def _confirm_suspects(run: _Run, emit: Emitter, findings: list[Finding]) -> list[Finding]:
    """Chameleon checks the top official suspects one at a time, up to the hunt confirm limit."""
    suspects = _top_official_suspects(findings, limit=run.settings.hunt_confirm_limit)
    if not suspects:
        await emit.step("No official suspects to confirm")
        return []
    new: list[Finding] = []
    for s in suspects:
        await emit.step(f"Confirming {s.url} with Chameleon", url=s.url)
        found = await _run_agent(run, "chameleon", arg=s.url or "", url=s.url, emit=emit)
        await _persist(run, found, emit)
        new.extend(found)
    return new


async def _summarise_discovery(run: _Run, emit: Emitter, findings: list[Finding], prefix: str) -> None:
    """Headline and watchlist for a hunt or a sweep, then follow-up scans for new confirmed sites."""
    suspects = sum(1 for f in findings if f.kind == "suspect_url")
    confirmed = {_host(f.url) for f in findings if f.kind in CONFIRMED_KINDS and f.url}
    headline = f"{prefix}: {suspects} suspect(s) found, {len(confirmed)} site(s) confirmed as compromised"
    await run.store.finish_scan(run.scan_id, risk_score=None, level="unknown", headline=headline)
    await emit.step(headline)
    # Sites Chameleon confirmed in the live browser join the watchlist (official domains only).
    for host in sorted(h for h in confirmed if h):
        hits = [f for f in findings if f.kind in CONFIRMED_KINDS and _host(f.url) == host]
        verdict = Verdict(
            target=host,
            risk_score=max(f.severity for f in hits),
            level="red",
            headline=f"{host} is showing gambling or scam content to visitors or search engines.",
            findings=hits,
        )
        await _mark_red(run, host, verdict, emit)
    new_sites = _new_confirmed(findings, confirmed)[:MAX_AUTO_SCANS]
    if new_sites and run.follow_up is not None:
        hosts = [h for h, _ in new_sites]
        await emit.step(f"Queuing a full scan of {len(hosts)} new site(s): {', '.join(hosts)}")
        try:
            # Each full scan starts from the page Chameleon confirmed on that site.
            await run.follow_up([page for _, page in new_sites])
        except Exception:  # noqa: BLE001 - a follow-up failure must not fail the finished run
            log.exception("could not queue follow-up scans for %s %s", prefix.lower(), run.scan_id)


def build_hunt_graph(run: _Run, seeds: list[str], max_queries: int) -> Any:
    emit = run.emitter()

    async def hunt(state: HuntState) -> dict[str, Any]:
        cls = run.registry.get("hunter")
        child = emit.child("hunter")
        if cls is None:
            found = [_retry("hunter", None, "Hunter is not available in this build; retry later.")]
        else:
            found = await _call_with_limits(
                run, "hunter", "Hunter", cls, child, lambda a: a.hunt(seeds, child, max_queries)
            )
        await _persist(run, found, emit)
        return {"findings": found}

    async def confirm(state: HuntState) -> dict[str, Any]:
        return {"findings": await _confirm_suspects(run, emit, list(state.get("findings", [])))}

    async def summary(state: HuntState) -> dict[str, Any]:
        await _summarise_discovery(run, emit, list(state.get("findings", [])), "Hunt")
        return {}

    g: StateGraph = StateGraph(HuntState)
    g.add_node("hunt", hunt)
    g.add_node("confirm", confirm)
    g.add_node("summary", summary)
    g.add_edge(START, "hunt")
    g.add_edge("hunt", "confirm")
    g.add_edge("confirm", "summary")
    g.add_edge("summary", END)
    return g.compile()


def build_sweep_graph(run: _Run, domains: list[str], limit: int) -> Any:
    """Sweep -> confirm -> summary. `domains` empty means the Sweeper picks the official domains itself."""
    emit = run.emitter()

    async def sweep(state: SweepState) -> dict[str, Any]:
        cls = run.registry.get("sweeper")
        child = emit.child("sweeper")
        if cls is None:
            found = [_retry("sweeper", None, "Sweeper is not available in this build; retry later.")]
        else:
            found = await _call_with_limits(
                run, "sweeper", "Sweeper", cls, child, lambda a: a.sweep(domains, child, limit)
            )
        await _persist(run, found, emit)
        return {"findings": found}

    async def confirm(state: SweepState) -> dict[str, Any]:
        return {"findings": await _confirm_suspects(run, emit, list(state.get("findings", [])))}

    async def summary(state: SweepState) -> dict[str, Any]:
        await _summarise_discovery(run, emit, list(state.get("findings", [])), "Sweep")
        return {}

    g: StateGraph = StateGraph(SweepState)
    g.add_node("sweep", sweep)
    g.add_node("confirm", confirm)
    g.add_node("summary", summary)
    g.add_edge(START, "sweep")
    g.add_edge("sweep", "confirm")
    g.add_edge("confirm", "summary")
    g.add_edge("summary", END)
    return g.compile()


def build_twins_graph(run: _Run) -> Any:
    emit = run.emitter()

    async def twins(state: TwinsState) -> dict[str, Any]:
        if run.registry.get("twin_hunter") is None:
            await emit.step("Twin Hunter is not available in this build; skipped")
            return {}
        found = await _run_agent(
            run, "twin_hunter", arg=state["domain"], url=state["domain"], emit=emit
        )
        await _persist(run, found, emit)
        return {"findings": found}

    async def summary(state: TwinsState) -> dict[str, Any]:
        findings = list(state.get("findings", []))
        lookalikes = sum(1 for f in findings if f.kind == "lookalike_domain")
        headline = f"Twin hunt for {state['domain']}: {lookalikes} lookalike domain(s) found"
        await run.store.finish_scan(run.scan_id, risk_score=None, level="unknown", headline=headline)
        await emit.step(headline)
        return {}

    g: StateGraph = StateGraph(TwinsState)
    g.add_node("twins", twins)
    g.add_node("summary", summary)
    g.add_edge(START, "twins")
    g.add_edge("twins", "summary")
    g.add_edge("summary", END)
    return g.compile()


def build_rootcause_graph(run: _Run) -> Any:
    """Pathfinder alone, on the evidence already stored for a site: no new searches, no browsers."""
    emit = run.emitter()

    async def trace(state: TwinsState) -> dict[str, Any]:
        domain = state["domain"]
        rows = await run.store.domain_findings(domain)
        findings = [
            {k: r.get(k) for k in ("agent", "kind", "severity", "summary", "url", "data")}
            for r in rows if r.get("kind") not in ("root_cause", "report")
        ]
        await emit.step(f"Loaded {len(findings)} stored finding(s) about {domain} from earlier hunts and scans")
        try:
            history = await run.store.domain_history(domain)
        except Exception:  # noqa: BLE001
            history = []
        try:
            peers = [
                {"site": (r.get("data") or {}).get("site"), "keys": (r.get("data") or {}).get("systemic_keys") or {}}
                for r in await run.store.root_causes(300)
            ]
        except Exception:  # noqa: BLE001
            peers = []
        payload = json.dumps(
            {"target": domain, "scan_id": run.scan_id, "findings": findings, "history": history,
             "peers": [p for p in peers if p["site"] and p["site"] != domain]},
            ensure_ascii=False, default=str,
        )
        found = await _run_agent(run, "pathfinder", arg=payload, url=domain, emit=emit)
        await _persist(run, found, emit)
        return {"findings": found}

    async def summary(state: TwinsState) -> dict[str, Any]:
        found = [f for f in state.get("findings", []) if f.kind == "root_cause"]
        headline = found[0].summary if found else f"Root cause for {state['domain']}: nothing to trace"
        await run.store.finish_scan(
            run.scan_id, risk_score=found[0].severity if found else None, level="unknown", headline=headline
        )
        await emit.step(headline)
        return {}

    g: StateGraph = StateGraph(TwinsState)
    g.add_node("trace", trace)
    g.add_node("summary", summary)
    g.add_edge(START, "trace")
    g.add_edge("trace", "summary")
    g.add_edge("summary", END)
    return g.compile()


# --- runners -----------------------------------------------------------------------------------


async def _live_browser(pool: Any) -> Any:
    if pool is None:
        return None
    try:
        return pool if await pool.available() else None
    except Exception:  # noqa: BLE001 - an unreachable desktop means HTTP-only, never a crash
        return None


async def _make_run(
    scan_id: str, store: Store, sinks: Iterable[Sink], ctx: AgentContext, registry: Registry | None
) -> _Run:
    pool = ctx.extra.get("browser_pool")
    browser = await _live_browser(pool) if pool is not None else ctx.browser
    await get_memory(ctx)  # seeds ctx.extra["memory"] so the agents (Chameleon) can read it; the dict is shared
    run = _Run(scan_id, store, list(sinks), replace(ctx, browser=browser), registry or default_registry)
    if browser is None:
        await run.emitter().step("No live desktop available: HTTP-only checks for this run")
    return run


async def _execute(run: _Run, graph: Any, state: dict[str, Any]) -> str:
    emit = run.emitter()
    await emit.status("running")
    try:
        with scan_scope(run.scan_id):  # agents and model calls inside see this scan id (costing, memory)
            await graph.ainvoke(state)
        await emit.status("done")
    except Exception as e:  # noqa: BLE001 - a graph bug marks the scan failed; the API stays up
        log.exception("scan %s failed", run.scan_id)
        await emit.error(f"{type(e).__name__}: {e}")
        try:
            await run.store.finish_scan(
                run.scan_id,
                risk_score=None,
                level="unknown",
                headline=f"Scan failed ({type(e).__name__}); retry later.",
                status="failed",
            )
        except Exception:  # noqa: BLE001
            log.exception("could not mark scan %s failed", run.scan_id)
        await emit.status("failed", type(e).__name__)
    return run.scan_id


async def create_scan_row(store: Store, *, target: str, domain: str, kind: str = "scan") -> str:
    """Create the scans row (and the domains row for real scans) and return the new scan id."""
    scan_id = str(uuid.uuid4())
    await store.create_scan(scan_id=scan_id, domain=domain, target=target, kind=kind)
    if kind == "scan":
        await store.upsert_domain(domain)
    return scan_id


async def run_scan(
    target: str,
    *,
    store: Store,
    sinks: Iterable[Sink],
    ctx: AgentContext,
    scan_id: str | None = None,
    registry: Registry | None = None,
    mode: str = "deep",
) -> str:
    """Scan one URL or domain end to end. Returns the scan id. Never raises for agent failures.

    mode "deep" (default) runs every check with the full time limits. mode "quick" finishes in under 2 minutes:
    shorter per-agent budgets and fewer pages, with every shortcut stated in the findings."""
    url, domain = normalize_target(target)
    sid = scan_id or await create_scan_row(store, target=target, domain=domain, kind="scan")
    quick = mode == "quick"
    ctx = replace(ctx, extra={**ctx.extra, "scan_mode": "quick" if quick else "deep"})  # per scan, never shared
    JUDGE_TIMEOUT_S.set(ctx.settings.quick_llm_judge_timeout_s if quick else None)
    run = await _make_run(sid, store, sinks, ctx, registry)
    graph = build_scan_graph(run)
    state: ScanState = {"target": target, "url": url, "domain": domain, "scan_id": sid, "findings": []}
    return await _execute(run, graph, dict(state))


async def run_hunt(
    seeds: Iterable[str] = (),
    *,
    store: Store,
    sinks: Iterable[Sink],
    ctx: AgentContext,
    max_queries: int = 8,
    scan_id: str | None = None,
    registry: Registry | None = None,
    follow_up: FollowUp | None = None,
) -> str:
    seed_list = [s.strip() for s in seeds if s and s.strip()]
    label = "hunt: " + (", ".join(seed_list) if seed_list else "default seeds")
    sid = scan_id or await create_scan_row(store, target=label, domain="hunt", kind="hunt")
    run = await _make_run(sid, store, sinks, ctx, registry)
    run.follow_up = follow_up
    graph = build_hunt_graph(run, seed_list, max_queries)
    return await _execute(run, graph, {"scan_id": sid, "findings": []})


async def run_twins(
    domain: str,
    *,
    store: Store,
    sinks: Iterable[Sink],
    ctx: AgentContext,
    scan_id: str | None = None,
    registry: Registry | None = None,
) -> str:
    _, host = normalize_target(domain)
    sid = scan_id or await create_scan_row(store, target=host, domain=host, kind="twins")
    run = await _make_run(sid, store, sinks, ctx, registry)
    graph = build_twins_graph(run)
    return await _execute(run, graph, {"scan_id": sid, "domain": host, "findings": []})


async def run_sweep(
    domains: Iterable[str] = (),
    *,
    store: Store,
    sinks: Iterable[Sink],
    ctx: AgentContext,
    limit: int = 40,
    scan_id: str | None = None,
    registry: Registry | None = None,
    follow_up: FollowUp | None = None,
) -> str:
    """Sweep official sites' sitemaps for suspect pages, then confirm and summarise like a hunt."""
    domain_list = [d.strip().lower() for d in domains if d and d.strip()]
    label = f"sweep: {len(domain_list)} domains" if domain_list else "sweep: known official domains"
    sid = scan_id or await create_scan_row(store, target=label, domain="sweep", kind="sweep")
    await get_memory(ctx)  # open before the copy below, so one memory instance serves the whole process
    if not domain_list:
        # Sites Kavach already knows go first; the sweeper adds Common Crawl hosts only when these run out.
        try:
            known = [str(d.get("domain")) for d in await store.list_domains() if d.get("domain")]
        except Exception:  # noqa: BLE001 - a store hiccup only means the sweeper picks hosts itself
            known = []
        ctx = replace(ctx, extra={**ctx.extra, "store_domains": known})
    run = await _make_run(sid, store, sinks, ctx, registry)
    run.follow_up = follow_up
    graph = build_sweep_graph(run, domain_list, limit)
    return await _execute(run, graph, {"scan_id": sid, "findings": []})


def make_context(
    settings: Settings | None = None, llm: LLM | None = None, browser_pool: Any = None
) -> AgentContext:
    """Base context shared by all runs. `browser_pool` is resolved per run (None = HTTP-only)."""
    s = settings if settings is not None else get_settings()
    return AgentContext(settings=s, llm=llm if llm is not None else LLM(s), extra={"browser_pool": browser_pool})


def load_browser_pool(settings: Settings) -> Any:
    """tools.browser.BrowserPool, or None when that module cannot be imported."""
    try:
        from tools.browser import BrowserPool
    except Exception as e:  # noqa: BLE001
        log.warning("browser tools unavailable (%s); scans run HTTP-only", type(e).__name__)
        return None
    return BrowserPool(settings)


__all__: list[str] = [
    "CHECKERS",
    "CONFIRMED_KINDS",
    "build_hunt_graph",
    "build_scan_graph",
    "build_sweep_graph",
    "build_twins_graph",
    "create_scan_row",
    "is_official_host",
    "load_browser_pool",
    "make_context",
    "normalize_target",
    "run_hunt",
    "run_scan",
    "run_sweep",
    "run_twins",
]


async def run_root_cause(
    domain: str,
    *,
    store: Store,
    sinks: Iterable[Sink],
    ctx: AgentContext,
    scan_id: str | None = None,
    registry: Registry | None = None,
) -> str:
    """Pathfinder on one site's stored evidence (the 'why was it hacked' backfill). Returns the scan id."""
    _, host = normalize_target(domain)
    host = host.removeprefix("www.")
    sid = scan_id or await create_scan_row(store, target=host, domain=host, kind="rootcause")
    run = await _make_run(sid, store, sinks, ctx, registry)
    graph = build_rootcause_graph(run)
    return await _execute(run, graph, {"scan_id": sid, "domain": host, "findings": []})

