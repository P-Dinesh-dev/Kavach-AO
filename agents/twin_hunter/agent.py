"""Twin Hunter: finds fake look-alikes of an official Indian government domain.

Pipeline: generate look-alike names -> crt.sh brand search -> DNS check -> for each live name:
RDAP age, desktop fetch, text similarity to the official homepage, optional screenshots and
perceptual hash, then an AI judge (rule fallback) -> `lookalike_domain` findings.
"""

from __future__ import annotations

import asyncio

from agents.core import BaseAgent, Emitter, Finding, LLMError
from agents.twin_hunter.candidates import (
    brand_token,
    candidate_domains,
    filter_cert_names,
    normalise_domain,
)
from agents.twin_hunter.crt import brand_cert_names
from agents.twin_hunter.prompts import SYSTEM, build_user_prompt
from agents.twin_hunter.rules import rule_verdict, severity_for
from agents.twin_hunter.schemas import TwinVerdict
from agents.twin_hunter.similarity import page_signature, phash_distance, text_similarity, visible_text

MIN_BRAND_LEN = 4  # shorter brands match too many unrelated certificates
MAX_DNS = 60  # DNS names checked per scan
DNS_CONCURRENCY = 10
MAX_INSPECT = 8  # live names fetched and judged per scan


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _tool_is_official(domain: str) -> bool:
    from tools.scoring import is_official

    return is_official(domain)


class TwinHunterAgent(BaseAgent):
    name = "twin_hunter"
    max_steps = 150  # ~4 steps per inspected candidate plus discovery; the time limit is the orchestrator's

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        official = normalise_domain(target)
        if "." not in official:
            await self.step(emit, f"'{target}' is not a domain; nothing to hunt")
            return []
        brand = brand_token(official)
        problems: list[str] = []

        generated = candidate_domains(official)
        await self.step(
            emit,
            f"Generated {len(generated)} look-alike names for '{brand}' (typos, homoglyphs, suffix words, 9 TLDs)",
        )

        cert_names: list[str] = []
        if len(brand) >= MIN_BRAND_LEN:
            await self.step(emit, f"Searching public certificate logs for names containing '{brand}' (crt.sh)")
            raw, error = await brand_cert_names(brand)
            if error:
                problems.append(error)
                await self.step(emit, f"Certificate logs unavailable: {error}")
            else:
                cert_names = filter_cert_names(raw, official, _tool_is_official)
                await self.step(
                    emit,
                    f"Certificate logs: {len(raw)} names, {len(cert_names)} outside the official domain",
                )

        pool = _dedupe([*cert_names, *generated])[:MAX_DNS]
        await self.step(emit, f"DNS-checking the {len(pool)} most likely names")
        from tools.dns import resolve_many

        dns = await resolve_many(pool, concurrency=DNS_CONCURRENCY)
        dns_failed = [d.name for d in dns if d.error and not d.nxdomain]
        if dns_failed:
            problems.append(f"{len(dns_failed)} DNS lookups failed")
        live = [d.name for d in dns if not d.nxdomain and not d.error and (d.a or d.aaaa or d.cname)]
        await self.step(emit, f"{len(live)} of {len(pool)} names resolve; inspecting up to {MAX_INSPECT}")

        browser_ok = await self._browser_available(emit)
        official_title, official_text = await self._official_page(official, emit, problems)
        official_sig = page_signature(official_title, official_text)
        official_shot = None
        if browser_ok:
            official_shot = await self._screenshot(f"https://{official}/", official, emit)

        findings: list[Finding] = []
        for domain in live[:MAX_INSPECT]:
            finding = await self._inspect(
                domain=domain,
                official=official,
                brand=brand,
                official_title=official_title,
                official_text=official_text,
                official_sig=official_sig,
                official_shot=official_shot,
                browser_ok=browser_ok,
                problems=problems,
                emit=emit,
            )
            if finding is not None:
                findings.append(finding)

        if problems:
            findings.append(
                Finding(
                    agent=self.name,
                    kind="retry_later",
                    severity=0,
                    summary="Twin hunter could not finish every check: "
                    + "; ".join(_dedupe(problems))
                    + ". Retry later; this is not a clean result.",
                    url=f"https://{official}/",
                )
            )
        return findings

    # ----------------------------------------------------------------- helpers
    async def _browser_available(self, emit: Emitter) -> bool:
        pool = self.ctx.browser
        if pool is None:
            await self.step(emit, "No live desktop configured; comparing text only (HTTP)")
            return False
        try:
            ok = await pool.available()
        except Exception:  # noqa: BLE001 - a broken desktop pool must not stop the hunt
            ok = False
        if not ok:
            await self.step(emit, "Live desktop is offline; comparing text only (HTTP)")
        return ok

    async def _screenshot(self, url: str, label: str, emit: Emitter) -> str | None:
        pool = self.ctx.browser
        if pool is None:
            return None
        try:
            async with pool.session(self.name, emit) as session:
                await session.goto(url)
                return await session.screenshot(label)
        except Exception as e:  # noqa: BLE001
            await self.step(emit, f"Desktop screenshot of {label} failed ({type(e).__name__}); text only")
            return None

    async def _official_page(self, official: str, emit: Emitter, problems: list[str]) -> tuple[str, str]:
        from tools.http import fetch

        await self.step(emit, f"Opening the official homepage {official} as a desktop visitor")
        page = await fetch(f"https://{official}/", "desktop")
        if not page.html:
            problems.append(f"official homepage {official} did not answer")
            await self.step(emit, f"Official homepage gave no page ({page.error or 'empty'}); comparing without it")
            return "", ""
        return page.title, visible_text(page.html)

    async def _inspect(
        self,
        *,
        domain: str,
        official: str,
        brand: str,
        official_title: str,
        official_text: str,
        official_sig: str,
        official_shot: str | None,
        browser_ok: bool,
        problems: list[str],
        emit: Emitter,
    ) -> Finding | None:
        from tools.http import fetch
        from tools.rdap import rdap

        await self.step(emit, f"Checking when {domain} was registered")
        info = await rdap(domain)
        age_days = info.age_days

        await self.step(emit, f"Opening {domain} as a desktop visitor")
        page = await fetch(f"https://{domain}/", "desktop")
        if page.blocked_download:
            await self.step(emit, f"{domain} serves a download; not fetched")
            return None
        if not page.html:
            if page.timed_out or page.error:
                problems.append(f"{domain} did not answer")
                await self.step(emit, f"{domain} did not answer; will retry later")
            else:
                await self.step(emit, f"{domain} returned no HTML page")
            return None

        title = page.title
        text = visible_text(page.html)
        similarity = text_similarity(page_signature(title, text), official_sig)
        await self.step(emit, f"{domain}: '{title[:60]}', {similarity:.0%} similar to {official}")

        shot = None
        phash = None
        if browser_ok:
            shot = await self._screenshot(f"https://{domain}/", domain, emit)
            if shot and official_shot:
                phash = await asyncio.to_thread(phash_distance, shot, official_shot)

        verdict, judged_by = await self._judge(
            domain=domain,
            official=official,
            brand=brand,
            age_days=age_days,
            similarity=similarity,
            title=title,
            text=text,
            official_title=official_title,
            official_text=official_text,
            emit=emit,
        )
        if not verdict.is_impersonation:
            return None

        evidence = [page.final_url or f"https://{domain}/", *(p for p in (shot, official_shot) if p)]
        return Finding(
            agent=self.name,
            kind="lookalike_domain",
            severity=severity_for(verdict.confidence),
            summary=f"{domain} is a look-alike of {official}: {verdict.reason}",
            evidence=evidence,
            url=f"https://{domain}/",
            data={
                "domain": domain,
                "resembles": official,
                "age_days": age_days,
                "similarity": round(similarity, 3),
                "phash_distance": phash,
                "confidence": round(verdict.confidence, 3),
                "reason": verdict.reason,
                "judged_by": judged_by,
                "title": title[:200],
            },
        )

    async def _judge(
        self,
        *,
        domain: str,
        official: str,
        brand: str,
        age_days: int | None,
        similarity: float,
        title: str,
        text: str,
        official_title: str,
        official_text: str,
        emit: Emitter,
    ) -> tuple[TwinVerdict, str]:
        user = build_user_prompt(
            official=official,
            candidate=domain,
            age_days=age_days,
            official_title=official_title,
            official_text=official_text,
            candidate_title=title,
            candidate_text=text,
        )
        try:
            verdict = await self.llm.judge(SYSTEM, user, TwinVerdict, tier="strong", purpose="twin_hunter", emit=emit)
            return verdict, "ai"
        except LLMError:
            await self.step(emit, f"AI judge unavailable for {domain}; using the rule fallback")
            return (
                rule_verdict(domain=domain, brand=brand, age_days=age_days, similarity=similarity, text=f"{title} {text}"),
                "rules",
            )
