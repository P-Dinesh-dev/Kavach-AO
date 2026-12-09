"""Locksmith: passive check of one official domain for how an attacker got in or could stay.

Reads only public certificate logs, DNS records, the homepage and its headers. It never logs in,
probes, or fetches gambling-named hosts. Dangling subdomains are checked by DNS first and by one
GET only when the name points at a third-party host.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import tools.crtsh as crtsh
import tools.dns as dns_tool
import tools.fingerprint as fingerprint_tool
import tools.http as http_tool
from agents.core import BaseAgent, Emitter, Finding, LLMError
from agents.locksmith import outdated, prompts, schemas, signatures

log = logging.getLogger("kavach.locksmith")

MAX_NAMES_RESOLVED = 150
MAX_HTTP_CHECKS = 20
MAX_SUSPICIOUS_FINDINGS = 20
ENTRY_SEVERITY_CAP = 80
REQUIRED_HEADERS = (
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
)


@dataclass
class _Dangling:
    name: str
    provider: str
    method: str  # "nxdomain" | "fingerprint"
    cname: str
    evidence: str


@dataclass
class _Signals:
    domain: str
    flagged: dict[str, str] = field(default_factory=dict)  # gambling-style name -> term
    dangling: list[_Dangling] = field(default_factory=list)
    old_software: outdated.OutdatedHit | None = None
    header_gaps: list[str] = field(default_factory=list)  # data only, never a finding
    server: str | None = None
    unchecked: list[str] = field(default_factory=list)  # checks that failed: never report clean

    def has_signal(self) -> bool:
        return bool(self.flagged or self.dangling or self.old_software)


def _clean_domain(target: str) -> str:
    t = target.strip()
    t = (urlsplit(t).hostname or "") if "://" in t else t.split("/")[0]
    t = t.strip().lower().rstrip(".")
    if t.startswith("www."):
        t = t[4:]
    return t if "." in t else ""


def _clean_name(name: str) -> str:
    return name.strip().lower().lstrip("*.").rstrip(".")


def _rule_rank(sig: _Signals) -> list[dict]:
    """Fallback ranking when the AI is unavailable. Same shape as EntryVector."""
    ranked: list[dict] = []
    for d in sig.dangling:
        ranked.append(
            {
                "vector": f"Unclaimed host: {d.name} points at {d.provider}",
                "likelihood": 0.9,
                "why": "Anyone can claim the empty third-party resource and serve pages under this official name.",
                "fix": "Delete the DNS record, or re-claim the resource on the provider's account you control.",
            }
        )
    if sig.old_software:
        hit = sig.old_software
        ranked.append(
            {
                "vector": f"Outdated {hit.cms} {hit.version}",
                "likelihood": hit.severity / 100,
                "why": f"Public exploits and vulnerable plugins exist for {hit.cms} releases before {hit.min_safe}.",
                "fix": f"Upgrade {hit.cms} to {hit.min_safe} or later, and update every plugin and theme.",
            }
        )
    if sig.flagged:
        names = ", ".join(sorted(sig.flagged)[:3])
        ranked.append(
            {
                "vector": f"Gambling-named subdomain already exists: {names}",
                "likelihood": 0.6,
                "why": "A rogue name under the official domain points to a past compromise or DNS takeover.",
                "fix": "Review DNS zone changes and registrar logins, then remove every record you do not recognise.",
            }
        )
    if sig.header_gaps:
        ranked.append(
            {
                "vector": "Missing browser security headers",
                "likelihood": 0.15,
                "why": "Without these headers, injected content is easier to load and to frame.",
                "fix": "Add HSTS, a Content-Security-Policy, X-Frame-Options and X-Content-Type-Options.",
            }
        )
    return sorted(ranked, key=lambda r: -r["likelihood"])


def _signal_lines(sig: _Signals) -> list[str]:
    lines = [f"Certificate-log name with gambling term '{t}': {n}" for n, t in sorted(sig.flagged.items())]
    lines += [f"DNS: {d.name} points at {d.provider} ({d.evidence})" for d in sig.dangling]
    if sig.old_software:
        h = sig.old_software
        lines.append(f"Software: {h.cms} {h.version} (safe from {h.min_safe})")
    if sig.header_gaps:
        lines.append(f"Missing security headers: {', '.join(sig.header_gaps)}")
    if sig.server:
        lines.append(f"Server header: {sig.server}")
    return lines


class LocksmithAgent(BaseAgent):
    name = "locksmith"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        domain = _clean_domain(target)
        if not domain:
            raise ValueError(f"not a domain: {target!r}")
        sig = _Signals(domain=domain)
        url = f"https://{domain}/"

        # 1. Certificate logs: gambling-style names under the domain.
        await self.step(emit, f"Reading public certificate logs for {domain}", domain=domain)
        certs, crt_error = await crtsh.cert_names_checked(domain)
        if crt_error:
            sig.unchecked.append("certificate logs (crt.sh)")
            await self.step(emit, f"Certificate logs unavailable ({crt_error[:60]}); subdomain check incomplete")
        names = sorted({_clean_name(c.name) for c in certs if c.name} - {""})
        names = [n for n in names if n == domain or n.endswith("." + domain)]
        for n in names:
            term = signatures.gambling_term(n)
            if term:
                sig.flagged[n] = term
        names.sort(key=lambda n: n not in sig.flagged)  # flagged names first when truncating

        # 2. DNS: names that point at third-party hosts, and whether those hosts are gone.
        dns_errors = 0
        resolved = names[:MAX_NAMES_RESOLVED]
        to_fetch: list[tuple[str, signatures.Provider, str]] = []
        if resolved:
            await self.step(emit, f"Checking where {len(resolved)} names point (DNS)")
            infos = await dns_tool.resolve_many(resolved, concurrency=10)
            for info in infos:
                if info.error:
                    dns_errors += 1
                provider, cname = signatures.provider_for(info.cname)
                if provider is None:
                    continue
                if info.nxdomain:
                    sig.dangling.append(
                        _Dangling(info.name, provider.name, "nxdomain", cname, f"CNAME {cname} does not resolve")
                    )
                elif info.name not in sig.flagged:  # never fetch gambling-named hosts
                    to_fetch.append((info.name, provider, cname))

        if to_fetch:
            batch = to_fetch[:MAX_HTTP_CHECKS]
            await self.step(emit, f"Checking {len(batch)} subdomains that point at third-party hosts")
            for name, provider, cname in batch:
                res = await http_tool.fetch(f"https://{name}/", profile="desktop")
                hit = signatures.fingerprint_hit(res.html or "", provider)
                if hit:
                    sig.dangling.append(
                        _Dangling(name, provider.name, "fingerprint", cname, f'page says "{hit}"')
                    )

        # 3. Homepage, headers and software version (passive).
        await self.step(emit, f"Reading the homepage and software version of {domain}")
        home = await http_tool.fetch(url, profile="desktop")
        fp = await fingerprint_tool.fingerprint(url)
        headers = {k.lower(): v for k, v in home.headers.items()} if home.ok else {}
        sig.header_gaps = [h for h in REQUIRED_HEADERS if home.ok and h not in headers]
        sig.server = headers.get("server") or fp.server
        sig.old_software = outdated.assess(fp.cms, fp.cms_version)

        findings: list[Finding] = []
        for n, term in list(sig.flagged.items())[:MAX_SUSPICIOUS_FINDINGS]:
            findings.append(
                Finding(
                    agent=self.name,
                    kind="suspicious_subdomain",
                    severity=75,
                    summary=f"Certificate logs list {n}, a name with the gambling term '{term}'.",
                    evidence=[f"crt.sh certificate name: {n}"],
                    url=f"https://{n}/",
                    data={"name": n, "term": term},
                )
            )
        for d in sig.dangling:
            findings.append(
                Finding(
                    agent=self.name,
                    kind="dangling_subdomain",
                    severity=85,
                    summary=f"{d.name} points at {d.provider}, which is unclaimed, so anyone could take it over.",
                    evidence=[d.evidence],
                    url=f"https://{d.name}/",
                    data={"name": d.name, "provider": d.provider, "method": d.method, "cname": d.cname},
                )
            )
        if sig.old_software:
            h = sig.old_software
            findings.append(
                Finding(
                    agent=self.name,
                    kind="outdated_software",
                    severity=h.severity,
                    summary=f"The site runs {h.cms} {h.version}, older than the safe line {h.min_safe}.",
                    evidence=[f"homepage generator: {h.cms} {h.version}"],
                    url=url,
                    data={"cms": h.cms, "version": h.version, "min_safe": h.min_safe},
                )
            )

        if not sig.has_signal():
            inconclusive = home.timed_out or (bool(resolved) and dns_errors == len(resolved))
            if inconclusive:
                return [
                    Finding(
                        agent=self.name,
                        kind="retry_later",
                        severity=0,
                        summary=f"Checks for {domain} timed out or failed; retry later (not clean).",
                        url=url,
                    )
                ]
            if sig.unchecked:
                findings.append(
                    Finding(
                        agent=self.name,
                        kind="retry_later",
                        severity=0,
                        summary=f"Nothing found for {domain}, but {', '.join(sig.unchecked)} could not be checked; "
                        "retry later (not clean).",
                        url=url,
                        data={"unchecked": sig.unchecked, "header_gaps": sig.header_gaps, "server": sig.server},
                    )
                )
                return findings
            findings.append(
                Finding(
                    agent=self.name,
                    kind="clean",
                    severity=0,
                    summary=f"No gambling-named subdomains, unclaimed hosts or outdated software found for {domain}.",
                    url=url,
                    data={"header_gaps": sig.header_gaps, "server": sig.server},
                )
            )
            return findings

        findings.append(await self._entry_point(sig, emit))
        return findings

    async def _entry_point(self, sig: _Signals, emit: Emitter) -> Finding:
        rules = _rule_rank(sig)
        lines = _signal_lines(sig)
        await self.step(emit, "Ranking likely entry points from all the signals")
        source = "rules"
        ranked = rules
        try:
            res = await self.llm.judge(
                prompts.SYSTEM,
                prompts.build_user(sig.domain, lines),
                schemas.EntryPoints,
                tier="strong",
                purpose="locksmith-entry-points",
                emit=emit,
            )
            if res.ranked:
                ranked = [r.model_dump() for r in sorted(res.ranked, key=lambda r: -r.likelihood)]
                source = "ai"
        except LLMError as e:
            log.warning("locksmith ranking unavailable, using rules: %s", e)
            await self.step(emit, "AI ranking unavailable; using rule-based ranking instead")

        top = ranked[0]
        severity = min(ENTRY_SEVERITY_CAP, round(max(r["likelihood"] for r in ranked) * 100))
        return Finding(
            agent=self.name,
            kind="entry_point",
            severity=severity,
            summary=f"Most likely way in: {top['vector']}.",
            evidence=lines,
            url=f"https://{sig.domain}/",
            data={
                "ranked": ranked,
                "source": source,
                "header_gaps": sig.header_gaps,
                "server": sig.server,
            },
        )
