"""Victim simulator: arrives at a URL the way a phone user does after a Google results click.

A live phone-profile browser opens the URL and watches for up to 10 s for late JavaScript redirects.
Then up to five small human-like actions (wait, scroll, tap a same-site link, stop) are chosen by the AI
from a safe menu. The rule fallback scrolls once and stops. Passive only: no forms, no downloads, no logins.

Finding: redirect_hijack when the visit ends on a non-official host or a spam page (the full hop chain and
screenshots are attached); clean otherwise; retry_later when the browser is unavailable or navigation
failed. A failed visit is never clean.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from agents.chameleon.agent import host_of, normalize_target, strip_echoed_path
from agents.core import BaseAgent, Emitter, Finding, StepLimitExceeded
from tools.browser import rewrite_for_desktop

from .prompts import VICTIM_SYSTEM, action_user_prompt
from .schemas import NextAction

REDIRECT_WAIT_S = 10.0  # watch this long for late JavaScript redirects after arrival
TAP_WAIT_S = 4.0  # watch this long for the page a tapped link opens
POLL_S = 0.5
WAIT_ACTION_S = 2.0
SCROLL_DY = 500
MAX_ACTIONS = 5
MENU_LIMIT = 20
MENU_LABEL_CHARS = 80

# Never offered: download, APK and install links, on top of tools.scoring.spam_terms (gambling etc.).
UNSAFE_LINK_RE = re.compile(r"\.apk|\bapk\b|download|install", re.I)
# Passive only: account, cart and payment pages are never offered.
SKIP_PATH_RE = re.compile(r"login|log-in|signin|sign-in|signup|sign-up|register|checkout|payment|cart", re.I)


@dataclass(frozen=True)
class MenuItem:
    index: int  # the number the AI may pick
    dom_index: int  # position among every a[href] on the page, used to build the Playwright selector
    label: str
    url: str

    @property
    def selector(self) -> str:
        return f"a[href] >> nth={self.dom_index}"


def same_site(host: str, origin: str) -> bool:
    return bool(host) and (host == origin or host.endswith("." + origin))


def _unsafe(label: str, url: str, scoring: Any) -> bool:
    blob = f"{label} {url}"
    return bool(UNSAFE_LINK_RE.search(blob)) or bool(scoring.spam_terms(blob))


def safe_menu(html: str, current_url: str, origin_host: str, scoring: Any) -> list[MenuItem]:
    """Same-site links a careful visitor might open. Risky links are dropped here, before the AI sees them."""
    items: list[MenuItem] = []
    if not html:
        return items
    seen: set[str] = set()
    for dom_index, anchor in enumerate(HTMLParser(html).css("a[href]")):
        href = (anchor.attributes.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        absolute = urljoin(current_url, href)
        parts = urlsplit(absolute)
        if parts.scheme not in ("http", "https"):
            continue
        if not same_site((parts.hostname or "").lower(), origin_host):
            continue
        label = " ".join((anchor.text() or "").split())[:MENU_LABEL_CHARS]
        if _unsafe(label, absolute, scoring) or SKIP_PATH_RE.search(parts.path or ""):
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        items.append(MenuItem(len(items), dom_index, label or "(no text)", absolute))
        if len(items) >= MENU_LIMIT:
            break
    return items


def _distinct(urls: list[str]) -> list[str]:
    out: list[str] = []
    for u in urls:
        if u and not u.startswith("about:") and (not out or out[-1] != u):
            out.append(u)
    return out


def rule_action(step: int) -> NextAction:
    """Fallback visitor: scroll once, then stop."""
    if step == 1:
        return NextAction(action="scroll", reason="rule fallback: look at the page once")
    return NextAction(action="stop", reason="rule fallback: visit done")


class VictimSimAgent(BaseAgent):
    name = "victim_sim"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        from tools import diff, scoring

        url = normalize_target(target)
        origin = host_of(url)
        if not await self._browser_live():
            await self.step(emit, "Live desktop offline: a phone visit needs a real browser, so it cannot run now")
            return [self._retry(url, origin, "The live browser desktop is offline, so the phone visit did not run.")]

        await self.step(emit, f"Opening {origin} as a phone visitor who arrived from a Google results click")
        try:
            async with self.ctx.browser.session(self.name, emit, "mobile_google") as session:  # type: ignore[union-attr]
                return await self._visit(session, url, origin, emit, scoring, diff)
        except StepLimitExceeded:
            raise
        except Exception as e:  # noqa: BLE001 - a browser failure is retry_later, never clean
            await self.step(emit, f"Phone browser failed ({type(e).__name__}); retry later")
            return [self._retry(url, origin, f"The phone visit to {origin} failed ({type(e).__name__}); retry later.")]

    async def _browser_live(self) -> bool:
        browser = self.ctx.browser
        if browser is None:
            return False
        try:
            return await browser.available()
        except Exception:  # noqa: BLE001
            return False

    async def _visit(self, session: Any, url: str, origin: str, emit: Emitter, scoring: Any, diff: Any) -> list[Finding]:
        hops = await session.goto(url)
        chain = _distinct([h.url for h in hops]) or [url]
        shots: list[str] = []
        if session.last_error:
            return [self._retry(
                url, origin,
                f"Could not load {origin} on the phone browser ({str(session.last_error)[:160]}); retry later.",
                chain,
            )]

        await self.step(emit, f"Watching for late JavaScript redirects for up to {REDIRECT_WAIT_S:.0f} seconds")
        chain = await self._watch(session, chain, REDIRECT_WAIT_S, emit)
        shots.append(await session.screenshot("victim-arrival"))

        actions: list[str] = []
        ai_used = False
        for n in range(1, MAX_ACTIONS + 1):
            html = await session.html()
            title = await session.title()
            here = self._here(session)
            menu = safe_menu(html, here, origin, scoring)
            choice, from_ai = await self._choose(n, here, title, diff.visible_text(html) if html else "", menu, emit)
            ai_used = ai_used or from_ai

            if choice.action == "stop":
                await self.step(emit, f"Visitor stops after {len(actions)} action(s)")
                break
            if choice.action == "wait":
                await self.step(emit, "Visitor waits a moment on the page")
                await asyncio.sleep(WAIT_ACTION_S)
                actions.append(f"{n}: wait")
            elif choice.action == "scroll":
                await self.step(emit, "Visitor scrolls down to read")
                await session.scroll(SCROLL_DY)
                actions.append(f"{n}: scroll")
            else:  # tap_link; _choose guarantees the index is in the menu
                item = menu[choice.link_index]  # type: ignore[index]
                await self.step(emit, f"Visitor taps \"{item.label}\" on {host_of(item.url)}")
                if await self._tap(session, item, emit):
                    chain = await self._watch(session, chain, TAP_WAIT_S, emit)
                    actions.append(f"{n}: tap {item.url}")
                else:
                    actions.append(f"{n}: tap failed {item.url}")
            shots.append(await session.screenshot(f"victim-step-{n}"))

        final_url = self._here(session)
        if final_url and final_url != chain[-1] and not final_url.startswith("about:"):
            chain.append(final_url)
        final_host = host_of(final_url)

        await self.step(emit, "Checking where the visit ended and what the final page says")
        final_html = await session.html()
        final_title = await session.title()
        text = f"{final_title}\n{diff.visible_text(final_html) if final_html else ''}"
        terms = scoring.spam_terms(text) if text.strip() else []
        if terms and final_host == origin:
            soft = await self._soft404(origin, emit)
            if soft is not None and soft.echoes_path:  # the site repeats made-up paths: drop the echo first
                terms = scoring.spam_terms(strip_echoed_path(text, final_url))

        off_site = bool(final_host) and not same_site(final_host, origin) and not scoring.is_official(final_host)
        evidence = [" -> ".join(chain), *shots]
        data: dict[str, Any] = {
            "profile": "mobile_google",
            "hops": chain,
            "final_url": final_url,
            "final_host": final_host,
            "off_site": off_site,
            "spam_terms": terms,
            "actions": actions,
            "screenshots": shots,
            "ai_used": ai_used,
        }
        if off_site or terms:
            if terms and off_site:
                summary = (f"A phone visitor arriving from Google ends on {final_host}, which is not an official "
                           f"site, and the page shows spam terms ({', '.join(terms[:4])}).")
            elif off_site:
                summary = f"A phone visitor arriving from Google ends on {final_host}, which is not an official site."
            else:
                summary = (f"A phone visitor arriving from Google lands on {final_host} and sees spam terms "
                           f"({', '.join(terms[:4])}).")
            return [Finding(
                agent=self.name, kind="redirect_hijack", severity=90 if terms else 75,
                summary=summary, evidence=evidence, url=url, data=data,
            )]
        return [Finding(
            agent=self.name, kind="clean", severity=0,
            summary=f"A phone visitor arriving from Google stays on {final_host} with no spam terms or off-site redirect.",
            evidence=evidence, url=url, data=data,
        )]

    def _here(self, session: Any) -> str:
        """The address as this PC knows it. The desktop reports aliased hosts by their internal name."""
        url = session.url or ""
        aliases = self.settings.browser_url_aliases
        if not url or not aliases:
            return url
        reverse = ",".join("=".join(reversed(p.split("=", 1))) for p in aliases.split(",") if "=" in p)
        return rewrite_for_desktop(url, reverse)

    async def _watch(self, session: Any, chain: list[str], window_s: float, emit: Emitter) -> list[str]:
        """Poll the address bar for `window_s` seconds and record every change as a hop."""
        deadline = time.monotonic() + window_s
        while time.monotonic() < deadline:
            await asyncio.sleep(POLL_S)
            current = self._here(session)
            if current and not current.startswith("about:") and current != chain[-1]:
                chain.append(current)
                await self.step(emit, f"Redirect seen: now at {host_of(current)}")
        return chain

    async def _choose(
        self, n: int, url: str, title: str, visible: str, menu: list[MenuItem], emit: Emitter
    ) -> tuple[NextAction, bool]:
        """Returns (action, from_ai). Anything the AI gets wrong falls back to the rule visitor."""
        prompt = action_user_prompt(
            url=url,
            title=title,
            visible_text=visible,
            menu_lines=[f"[{m.index}] {m.label} -> {m.url}" for m in menu],
            step=n,
            max_steps=MAX_ACTIONS,
        )
        try:
            choice = await self.llm.judge(
                VICTIM_SYSTEM, prompt, NextAction, tier="fast", purpose="victim sim next action", emit=emit
            )
        except Exception as e:  # noqa: BLE001 - LLMError or any model failure
            await self.step(emit, f"AI visitor unavailable ({type(e).__name__}); using the rule-based visitor")
            return rule_action(n), False
        valid = {m.index for m in menu}
        if choice.action == "tap_link" and choice.link_index not in valid:
            await self.step(emit, "AI picked a link outside the safe menu; using the rule-based visitor")
            return rule_action(n), True
        return choice, True

    async def _tap(self, session: Any, item: MenuItem, emit: Emitter) -> bool:
        try:
            await session.click(item.selector)
            return True
        except Exception as e:  # noqa: BLE001 - a link that cannot be tapped is skipped, not fatal
            await self.step(emit, f"Could not tap that link ({type(e).__name__})")
            return False

    async def _soft404(self, host: str, emit: Emitter) -> Any:
        from tools import soft404

        try:
            return await soft404.check(host)
        except Exception as e:  # noqa: BLE001 - losing the echo check only loses the echo check
            await self.step(emit, f"Soft-404 check skipped ({type(e).__name__})")
            return None

    def _retry(self, url: str, origin: str, summary: str, chain: list[str] | None = None) -> Finding:
        return Finding(
            agent=self.name, kind="retry_later", severity=0, summary=summary, url=url,
            evidence=[" -> ".join(chain)] if chain else [], data={"host": origin},
        )
