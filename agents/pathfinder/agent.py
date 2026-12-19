"""Pathfinder: how the site was most likely hacked, and why it was never fixed.

Runs after Chameleon, Librarian, Locksmith and the Victim Simulator, on everything they found, and adds passive
forensic facts of its own:

- the software the site runs, matched to public vulnerability and end-of-life data (NVD, endoflife.date);
- how long the spam has been live (Wayback Machine, certificate logs, dates in Google results);
- where the hacked hosts live (DNS, network owner) and what role they play (main site, staging copy, cPanel host);
- vendor credits and affiliate/campaign IDs that link this site to other hacked sites.

It never tests a vulnerability, never sends exploit payloads, never logs in and never probes hidden paths: it only
reads the page it was given, DNS and public databases. The way in it reports is the most likely one given that
evidence, with a confidence level; only the site's own logs can confirm it, and the checklist says where to look.

Input (JSON string): {"target", "scan_id", "findings": [Finding dicts], "history": [{level, started}],
"peers": [{site, keys: {ip: [...], vendor: [...], ...}}]}.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from agents.core import BaseAgent, Emitter, Finding
from agents.core.base import scan_budget

from .reasoning import CONFIRMED_KINDS, RootCause, analyse, hacked_hosts, spam_urls

FORENSIC_BUDGET_S = 70.0
QUICK_FORENSIC_BUDGET_S = 8.0  # Quick scan (< 2 min): fewer vulnerability-database lookups
NARRATIVE_BUDGET_S = None
QUICK_NARRATIVE_BUDGET_S = 6.0  # the AI's prose summary; the structured analysis stands without it  # all outside lookups together; the agent's own time limit is enforced by the orchestrator
NARRATIVE_SYSTEM = (
    "You explain to the administrator of an Indian government or college website, in plain English, how their site "
    "was most likely hacked and why it stayed hacked. Use ONLY the facts given. Never invent CVE numbers, dates, "
    "file names or software versions. Say 'most likely' for the way in unless its confidence is high, and say that "
    "the site's own logs are needed to be certain. 5 to 7 short sentences, no headings, no lists, no markdown."
)


def _payload(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"pathfinder input must be JSON: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("pathfinder input must be a JSON object")
    return data


def _lab_host(host: str) -> bool:
    """Local and lab targets (127.0.0.1, localhost, *.test, bare IPs) are never real sites to trace."""
    h = host.split(":")[0].strip("[]").lower()
    if not h or "." not in h or h in ("localhost",) or h.endswith((".test", ".localhost", ".local", ".internal")):
        return True
    return all(part.isdigit() for part in h.split(".")) or ":" in host.strip("[]") and host.count(":") > 1


def shared_with_peers(site: str, keys: dict[str, list[str]], peers: list[dict[str, Any]]) -> dict[str, list[str]]:
    """'ip:1.2.3.4' -> [this site, other sites with the same IP], for ip, vendor, campaign and destination keys."""
    out: dict[str, list[str]] = {}
    for kind in ("ip", "vendor", "campaign", "destination"):
        for value in keys.get(kind, []):
            others = sorted({
                str(p.get("site")) for p in peers
                if p.get("site") and p.get("site") != site and value in ((p.get("keys") or {}).get(kind) or [])
            })
            if others:
                out[f"{kind}:{value}"] = [site, *others]
    return out


class PathfinderAgent(BaseAgent):
    name = "pathfinder"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        payload = _payload(target)
        site = str(payload.get("target") or "").lower().removeprefix("www.")
        findings: list[dict[str, Any]] = [
            f for f in payload.get("findings") or [] if isinstance(f, dict) and f.get("agent") != "pathfinder"
        ]
        history = [h for h in payload.get("history") or [] if isinstance(h, dict)]
        peers = [p for p in payload.get("peers") or [] if isinstance(p, dict)]

        if _lab_host(site):
            await self.step(emit, f"{site} is a lab or local test target, not a real site: nothing to trace")
            return [Finding(agent=self.name, kind="clean", severity=0, url=site or None,
                            summary=f"{site} is a lab target; root causes are only traced for real sites.")]
        confirmed = [f for f in findings if f.get("kind") in CONFIRMED_KINDS | {"indexed_spam", "dangling_subdomain"}]
        await self.step(emit, f"Reading what the other agents found: {len(findings)} findings, {len(confirmed)} of them "
                              "showing spam")
        if not confirmed:
            await self.step(emit, f"No sign of hacking on {site}, so there is no way in to trace")
            return [Finding(agent=self.name, kind="clean", severity=0, url=site or None,
                            summary=f"No hack found on {site}, so there is no root cause to trace.")]

        hosts = hacked_hosts(site, findings) or [site]
        urls = spam_urls(findings)
        facts = await self._forensics(site, hosts, urls, findings, emit)

        prelim = analyse(site, findings, software=facts.get("software"), timeline=facts.get("timeline"),
                         roles=facts.get("roles"), hosting=facts.get("hosting"), vendors=facts.get("vendors"),
                         campaigns=facts.get("campaigns"), history=history)
        shared = shared_with_peers(site, prelim.systemic_keys, peers)
        if shared:
            await self.step(emit, f"Comparing with {len(peers)} other hacked sites: {len(shared)} shared link(s) found "
                                  "(same server, vendor, affiliate ID or casino)")
        rc = analyse(site, findings, software=facts.get("software"), timeline=facts.get("timeline"),
                     roles=facts.get("roles"), hosting=facts.get("hosting"), vendors=facts.get("vendors"),
                     campaigns=facts.get("campaigns"), shared=shared, history=history)

        top = rc.entry[0]
        await self.step(emit, f"Type: {rc.compromise_label}")
        await self.step(emit, f"Most likely way in ({top.confidence} confidence): {top.vector}")
        for reason in rc.why_unfixed[:3]:
            await self.step(emit, f"Why it stayed hacked: {reason}")

        narrative = await self._narrative(rc, emit)
        severity = max((int(f.get("severity") or 0) for f in confirmed), default=0)
        return [Finding(
            agent=self.name,
            kind="root_cause",
            severity=severity,
            url=site or None,
            summary=f"{rc.compromise_label.split(' (')[0]}; most likely way in: {top.vector} ({top.confidence} "
                    "confidence).",
            evidence=[e for c in rc.entry[:3] for e in c.evidence][:12],
            data={**rc.model_dump(mode="json"), "narrative": narrative, "forensics": facts.get("raw", {})},
        )]

    async def _forensics(
        self, site: str, hosts: list[str], urls: list[str], findings: list[dict[str, Any]], emit: Emitter
    ) -> dict[str, Any]:
        """Software, timeline, hosting, roles, vendors and campaign IDs, all passive and under one budget."""
        from tools.forensics import infra, software, timeline
        from tools.http import fetch

        facts: dict[str, Any] = {"raw": {}}
        facts["roles"] = {h: infra.host_role(h, site).model_dump() for h in hosts}
        roles = ", ".join(f"{h} ({r['role']})" for h, r in list(facts["roles"].items())[:4])
        await self.step(emit, f"Mapping the hacked hosts: {roles}")

        destinations = [
            str(p.get("final_url")) for f in findings if f.get("kind") == "redirect_hijack"
            for p in ((f.get("data") or {}).get("profiles") or {}).values() if isinstance(p, dict) and p.get("final_url")
        ] + [str((f.get("data") or {}).get("final_url")) for f in findings if (f.get("data") or {}).get("final_url")]
        facts["campaigns"] = infra.campaign_ids(destinations)
        if facts["campaigns"]:
            c = facts["campaigns"][0]
            await self.step(emit, f"Decoded the casino's affiliate tag: {c['host']} {c['param']}={c['decoded']}")

        index_pages = [
            p for f in findings if f.get("kind") == "indexed_spam"
            for p in (f.get("data") or {}).get("pages") or [] if isinstance(p, dict)
        ]

        async def soft() -> None:
            await self.step(emit, f"Fingerprinting the software {site} runs (from its public homepage only)")
            home = await fetch(f"https://{site}/", "desktop", timeout=20.0)
            if not home.html:
                home = await fetch(f"http://{site}/", "desktop", timeout=20.0)
            facts["vendors"] = infra.vendor_credits(home.html or "")
            rep = await software.assess(home.final_url or f"https://{site}/", home.html or "", home.headers or {})
            facts["software"] = rep.model_dump(mode="json")
            names = ", ".join(f"{c.name} {c.version or ''}".strip() for c in rep.components[:5]) or "nothing identifiable"
            await self.step(emit, f"Software seen: {names}; checking public vulnerability and end-of-life records")
            bad = [e for e in rep.exposures if (e.max_cvss or 0) >= 7 or (e.eol and e.eol.eol)]
            if bad:
                await self.step(emit, f"{len(bad)} component(s) with known flaws or no security support")

        async def when() -> None:
            await self.step(emit, "Tracing how long the spam has been live (Wayback Machine, certificate logs)")
            spam_hosts = [h for h in hosts if h != site]
            # Only addresses that are themselves spam can date the hack: a real page that later had spam
            # injected was archived long before the hack (aliah.ac.in, Dec 2026: a false "1024 days").
            from tools import scoring

            spam_named = [u for u in urls if scoring.url_score(u).terms]
            tl = await timeline.history(site, spam_named, spam_hosts, index_pages)
            facts["timeline"] = tl.model_dump(mode="json")
            if tl.first_seen:
                await self.step(emit, f"First seen {tl.first_seen}: live for at least {tl.days_hidden} days")

        async def where() -> None:
            await self.step(emit, "Looking up where the hacked hosts are hosted (DNS and network owner)")
            res = await asyncio.gather(*(infra.hosting(h) for h in hosts[:4]), return_exceptions=True)
            facts["hosting"] = {
                h: r.model_dump(mode="json") for h, r in zip(hosts[:4], res, strict=False) if not isinstance(r, BaseException)
            }

        tasks = [asyncio.create_task(t()) for t in (soft, when, where)]
        done, pending = await asyncio.wait(tasks, timeout=scan_budget(self.ctx, FORENSIC_BUDGET_S, QUICK_FORENSIC_BUDGET_S))
        for t in pending:
            t.cancel()
        errors = [str(t.exception()) for t in done if t.exception() is not None]
        if pending:
            errors.append(f"{len(pending)} forensic lookup(s) cut at the time limit")
        if errors:
            await self.step(emit, "Some outside records did not answer in time; the analysis uses what arrived")
        facts["raw"] = {"errors": errors[:5]}
        return facts

    async def _narrative(self, rc: RootCause, emit: Emitter) -> str:
        facts = {
            "site": rc.site, "type": rc.compromise_label, "how_spam_is_served": rc.mechanism,
            "most_likely_way_in": [c.model_dump() for c in rc.entry[:3]], "where_to_look": rc.malware_location[:3],
            "why_it_stayed_hacked": rc.why_unfixed, "first_seen": rc.first_seen, "days_hidden": rc.days_hidden,
            "hacked_hosts": rc.hacked_hosts,
        }
        try:
            text = await asyncio.wait_for(self.llm.complete(
                [{"role": "system", "content": NARRATIVE_SYSTEM},
                 {"role": "user", "content": json.dumps(facts, ensure_ascii=False, default=str)[:6000]}],
                tier="strong", purpose="pathfinder-narrative", emit=emit, max_tokens=600,
            ), scan_budget(self.ctx, NARRATIVE_BUDGET_S, QUICK_NARRATIVE_BUDGET_S))
            if text.strip():
                return text.strip()
        except Exception:  # noqa: BLE001 - the structured analysis stands without the prose
            pass
        top = rc.entry[0]
        parts = [f"{rc.site}: {rc.compromise_label}.", f"Most likely way in ({top.confidence} confidence): {top.detail}"]
        parts += rc.why_unfixed[:2]
        return " ".join(parts)
