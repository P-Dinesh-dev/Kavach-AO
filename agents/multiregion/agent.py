"""Multi-region scanner: fetches one URL from this machine and from every configured fetch worker.

Each region is asked for a phone-Google view and a Googlebot view. Spam terms, off-site redirects and the
similarity to the local view are compared per region. Spam or an off-site redirect seen in some regions but
not others is `cloaking` (data.region_specific=True). The comparison is rule-based; no AI is used.

A clean verdict needs at least two regions and every configured region answering. A configured worker
that times out, refuses the token or cannot be reached is never silently treated as clean.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, cast

import httpx
from pydantic import ValidationError

from agents.chameleon.agent import host_of, normalize_target, strip_echoed_path
from agents.core import BaseAgent, Emitter, Finding
from tools.models import FetchResult, Profile

PROFILES_CHECKED = ("mobile_google", "googlebot")
LOCAL = "local"
WORKER_TIMEOUT_S = 30.0
SEVERITY = {"cloaking": 85, "redirect_hijack": 85, "injected_spam": 75}


def same_site(host: str, origin: str) -> bool:
    return bool(host) and (host == origin or host.endswith("." + origin))


def failure_reason(result: FetchResult | None) -> str:
    """Why a view did not answer, or '' when it did. Mirrors the chameleon rule: 5xx and errors are failures."""
    if result is None:
        return "no response"
    if result.timed_out:
        return "timed out"
    if result.error:
        return str(result.error)[:120]
    if result.status is None or result.status >= 500:
        return f"HTTP {result.status}"
    return ""


@dataclass
class View:
    region: str
    profile: str
    result: FetchResult | None
    failure: str = ""
    spam_terms: list[str] = field(default_factory=list)
    final_host: str = ""
    title: str = ""
    off_site: bool = False
    similarity: float | None = None

    @property
    def answered(self) -> bool:
        return not self.failure and self.result is not None

    @property
    def signal(self) -> bool:
        return self.answered and (bool(self.spam_terms) or self.off_site)


def build_view(
    region: str, profile: str, result: FetchResult | None, failure: str, *,
    url: str, origin: str, soft: Any, scoring: Any, diff: Any, baseline: FetchResult | None,
) -> View:
    reason = failure or failure_reason(result)
    if reason or result is None:
        return View(region, profile, result, reason or "no response")
    html = result.html or ""
    text = f"{result.title}\n{diff.visible_text(html)}" if html else result.title
    if soft is not None and soft.echoes_path:
        text = strip_echoed_path(text, url)
    terms = scoring.spam_terms(text) if text.strip() else []
    final_host = host_of(result.final_url or url)
    off_site = bool(final_host) and not same_site(final_host, origin) and not scoring.is_official(final_host)
    similarity: float | None = 1.0 if region == LOCAL else None
    if region != LOCAL and baseline is not None:
        try:
            similarity = round(diff.compare(baseline, result).similarity, 3)
        except Exception:  # noqa: BLE001 - a comparison failure only drops the similarity number
            similarity = None
    return View(region, profile, result, "", list(terms), final_host, result.title, off_site, similarity)


def decide(views: list[View], regions: list[str], origin: str, workers: list[str]) -> tuple[str, int, str, bool, list[str], list[str]]:
    """Returns (kind, severity, summary, region_specific, checked_regions, unreachable_regions)."""
    by_region = {r: [v for v in views if v.region == r] for r in regions}
    ok = [r for r in regions if by_region[r] and all(v.answered for v in by_region[r])]
    missing = [r for r in regions if r not in ok]
    signal = [r for r in ok if any(v.signal for v in by_region[r])]
    clean = [r for r in ok if r not in signal]
    missing_note = ""
    if missing:
        reasons = []
        for r in missing:
            first = next((v.failure for v in by_region[r] if v.failure), "no response")
            reasons.append(f"{r} ({first})")
        missing_note = " Not checked: " + ", ".join(reasons) + "."

    if signal and clean:
        spam = sorted({t for r in signal for v in by_region[r] for t in v.spam_terms})
        return ("cloaking", SEVERITY["cloaking"],
                f"{origin} shows spam or an off-site redirect in {', '.join(signal)} but not in "
                f"{', '.join(clean)}, so the content depends on the visitor's region."
                f"{' Spam terms: ' + ', '.join(spam[:5]) + '.' if spam else ''}{missing_note}",
                True, ok, missing)
    if signal:
        off = any(v.off_site for r in signal for v in by_region[r] if v.answered)
        kind = "redirect_hijack" if off else "injected_spam"
        return (kind, SEVERITY[kind],
                f"{origin} shows spam or an off-site redirect in every region that answered ({', '.join(signal)}).{missing_note}",
                False, ok, missing)
    if len(ok) >= 2 and not missing:
        return ("clean", 0,
                f"All {len(ok)} regions ({', '.join(ok)}) show the same clean page to phone and Googlebot visitors.",
                False, ok, missing)
    if not workers:
        text = ("No fetch worker is configured, so only the local region was checked. "
                "This is not a clean result; configure FETCH_WORKERS and retry.")
    elif len(ok) < 2:
        text = (f"Only {len(ok)} region answered, so only one region was checked. "
                f"This is not a clean result; retry later.{missing_note}")
    else:
        text = f"{len(ok)} regions look clean, but not every region answered. This is not a clean result; retry later.{missing_note}"
    return ("retry_later", 0, text, False, ok, missing)


class MultiRegionAgent(BaseAgent):
    name = "multiregion"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        from tools import diff, http, scoring

        url = normalize_target(target)
        origin = host_of(url)
        workers = self.settings.worker_map
        regions = [LOCAL, *workers]
        worker_text = ", ".join(workers) if workers else "no worker configured"
        await self.step(emit, f"Fetching {origin} from the local machine and the worker regions: {worker_text}")

        async def local(profile: str) -> tuple[FetchResult | None, str]:
            try:
                return await http.fetch(url, cast(Profile, profile)), ""
            except Exception as e:  # noqa: BLE001
                return None, f"local fetch error ({type(e).__name__})"

        keys = [(LOCAL, p) for p in PROFILES_CHECKED] + [(name, p) for name in workers for p in PROFILES_CHECKED]
        outcomes = await asyncio.gather(*(
            local(p) if region == LOCAL else self._via_worker(workers[region], url, p) for region, p in keys
        ))
        raw = {key: outcome for key, outcome in zip(keys, outcomes, strict=True)}

        await self.step(emit, "Comparing every region with the local view: spam terms, redirects and similarity")
        soft = await self._soft404(origin, emit)
        baselines = {p: raw[(LOCAL, p)][0] for p in PROFILES_CHECKED}
        views: list[View] = []
        for region, profile in keys:
            result, failure = raw[(region, profile)]
            views.append(build_view(
                region, profile, result, failure, url=url, origin=origin, soft=soft,
                scoring=scoring, diff=diff, baseline=baselines[profile],
            ))
        for region in regions:
            mine = [v for v in views if v.region == region]
            state = "answered" if all(v.answered for v in mine) else "did not answer"
            await self.step(emit, f"Region {region}: {state}")

        kind, severity, summary, region_specific, checked, unreachable = decide(views, regions, origin, list(workers))
        data: dict[str, Any] = {
            "regions": {
                region: {
                    v.profile: {
                        "status": v.result.status if v.result else None,
                        "final_host": v.final_host,
                        "title": v.title[:160],
                        "spam_terms": v.spam_terms,
                        "off_site": v.off_site,
                        "similarity": v.similarity,
                        "failure": v.failure,
                    }
                    for v in views if v.region == region
                }
                for region in regions
            },
            "region_specific": region_specific,
            "checked_regions": checked,
            "unreachable_regions": unreachable,
            "workers": list(workers),
        }
        evidence = [
            f"{v.region} / {v.profile}: "
            + (f"unreachable ({v.failure})" if not v.answered else
               f"HTTP {v.result.status if v.result else '?'}, final host {v.final_host}, spam {v.spam_terms or 'none'}, "
               f"off-site {'yes' if v.off_site else 'no'}, similarity {v.similarity}")
            for v in views
        ]
        return [Finding(agent=self.name, kind=kind, severity=severity, summary=summary,
                        evidence=evidence, url=url, data=data)]

    async def _via_worker(self, base: str, url: str, profile: str) -> tuple[FetchResult | None, str]:
        headers = {"X-Kavach-Token": self.settings.fetch_worker_token}
        try:
            async with httpx.AsyncClient(timeout=WORKER_TIMEOUT_S) as client:
                resp = await client.post(f"{base}/fetch", json={"url": url, "profile": profile}, headers=headers)
        except httpx.TimeoutException:
            return None, "timed out"
        except httpx.HTTPError as e:
            return None, f"network error ({type(e).__name__})"
        if resp.status_code == 401:
            return None, "worker rejected the token (401)"
        if resp.status_code != 200:
            return None, f"worker HTTP {resp.status_code}"
        try:
            return FetchResult.model_validate(resp.json()), ""
        except (ValueError, ValidationError):
            return None, "worker sent an unreadable answer"

    async def _soft404(self, host: str, emit: Emitter) -> Any:
        from tools import soft404

        try:
            return await soft404.check(host)
        except Exception as e:  # noqa: BLE001
            await self.step(emit, f"Soft-404 check skipped ({type(e).__name__})")
            return None
