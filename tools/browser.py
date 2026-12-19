"""Live browser desktops. Hacked pages are rendered only here, never in a local browser.

Each desktop is one container (infra/desktop) running `playwright run-server` (Playwright 1.50.0)
with headed Chromium on its own Xvfb display, plus noVNC for the dashboard. We connect with
`chromium.connect(ws)`, open one fresh context per session (profile UA, viewport, referer), and give
the desktop back to the pool when the session ends.

Playwright is imported lazily, so the pure helpers in this module import without it installed.
"""

from __future__ import annotations

import asyncio
import copy
import itertools
import json
import math
import random
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit

from agents.core.events import Emitter
from agents.core.settings import Settings
from tools.models import Hop, Profile

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Frame, Page, Playwright, Response, Route

WaitUntil = Literal["load", "domcontentloaded", "networkidle", "commit"]
HopVia = Literal["http", "meta", "js", "browser"]

# Profile identities come from tools.http.PROFILES so the HTTP and browser views can't drift apart.
from tools.http import PROFILES as _HTTP_PROFILES  # noqa: E402

GOOGLEBOT_UA = _HTTP_PROFILES["googlebot"]["User-Agent"]
CHROME_WINDOWS_UA = _HTTP_PROFILES["desktop"]["User-Agent"]
ANDROID_CHROME_UA = _HTTP_PROFILES["mobile_google"]["User-Agent"]

_PROFILE_CONTEXT: dict[Profile, dict[str, Any]] = {
    "googlebot": {
        "user_agent": GOOGLEBOT_UA,
        "viewport": {"width": 1366, "height": 768},
        "is_mobile": False,
        "has_touch": False,
        "extra_http_headers": {},
    },
    "mobile_google": {
        "user_agent": ANDROID_CHROME_UA,
        "viewport": {"width": 412, "height": 915},
        "is_mobile": True,
        "has_touch": True,
        "extra_http_headers": {"Referer": "https://www.google.com/"},
    },
    "desktop": {
        "user_agent": CHROME_WINDOWS_UA,
        "viewport": {"width": 1366, "height": 768},
        "is_mobile": False,
        "has_touch": False,
        "extra_http_headers": {},
    },
}

# Headed Chromium on the desktop's X display, so the noVNC view shows the session.
LAUNCH_OPTIONS: dict[str, Any] = {"headless": False, "args": ["--start-maximized"]}
LAUNCH_HEADER = "x-playwright-launch-options"
CONNECT_TIMEOUT_MS = 30_000
# After the document loads: wait up to this long for images etc., then for the network to go quiet.
LOAD_GRACE_MS = 10_000
IDLE_GRACE_MS = 4_000
SETTLE_MS = 1_000  # let late JS redirects (location.href) land before reading the page
BLOCKED_EXTENSIONS = (".apk", ".exe", ".zip")

_SHOT_COUNTER = itertools.count(1)


# --- pure helpers (unit-tested, no I/O) ----------------------------------------------------------


def profile_context_options(profile: Profile) -> dict[str, Any]:
    """Keyword arguments for `browser.new_context()` for this profile. Returns a fresh copy."""
    return copy.deepcopy(_PROFILE_CONTEXT[profile])


def launch_headers() -> dict[str, str]:
    """Header that tells `playwright run-server` how to launch Chromium for this connection."""
    return {LAUNCH_HEADER: json.dumps(LAUNCH_OPTIONS)}


def is_blocked_url(url: str) -> bool:
    """True for binaries we never fetch (APK, EXE, ZIP), so a hacked page cannot push a download."""
    return urlsplit(url).path.lower().endswith(BLOCKED_EXTENSIONS)


def _clean(part: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", part).strip("-")[:40] or "x"


def evidence_name(agent: str, profile: str, label: str, n: int) -> str:
    """File name for one screenshot. Slashes and dots are stripped, so a label cannot escape the folder."""
    return f"{_clean(agent)}-{_clean(profile)}-{_clean(label)}-{n}.png"


def rewrite_for_desktop(url: str, aliases: str) -> str:
    """Map an address this PC uses (e.g. the SSH-tunnelled lab at 127.0.0.1:8088) to the name the
    remote desktop container uses for it. `aliases` = "from=to,from2=to2" (host[:port] pairs).
    Only the URL opened in the remote browser changes; evidence keeps the original URL."""
    if not aliases:
        return url
    for pair in aliases.split(","):
        if "=" not in pair:
            continue
        src, dst = (x.strip() for x in pair.split("=", 1))
        for scheme in ("http://", "https://"):
            if url.startswith(scheme + src + "/") or url == scheme + src:
                return scheme + dst + url[len(scheme + src):]
    return url


def record_hop(
    hops: list[Hop],
    url: str,
    *,
    status: int | None = None,
    location: str | None = None,
    via: HopVia = "browser",
) -> bool:
    """Append a hop to the chain. Skips about:blank and repeats of the previous URL + status.

    Returns True when a hop was added.
    """
    if not url or url.startswith("about:"):
        return False
    if hops and hops[-1].url == url and hops[-1].status == status:
        return False
    hops.append(Hop(url=url, status=status, location=location, via=via))
    return True


def human_path(
    start: tuple[float, float],
    end: tuple[float, float],
    steps: int,
    rng: random.Random | None = None,
) -> list[tuple[float, float]]:
    """Points of an eased, slightly bowed mouse path from start to end. The last point is exactly `end`."""
    rng = rng or random.Random()
    steps = max(1, steps)
    (sx, sy), (ex, ey) = start, end
    dx, dy = ex - sx, ey - sy
    dist = math.hypot(dx, dy)
    nx, ny = (-dy / dist, dx / dist) if dist else (0.0, 0.0)  # unit normal to the straight line
    bow = rng.uniform(-0.06, 0.06) * dist  # one arc per move, so the path is not a straight line
    points: list[tuple[float, float]] = []
    for i in range(1, steps):
        t = i / steps
        ease = (1 - math.cos(math.pi * t)) / 2  # ease-in-out
        lift = math.sin(math.pi * t)  # zero at both ends, so the arc starts and ends on the line
        jitter_x = rng.uniform(-1.0, 1.0) * 1.2 * lift
        jitter_y = rng.uniform(-1.0, 1.0) * 1.2 * lift
        px = sx + dx * ease + nx * bow * lift
        py = sy + dy * ease + ny * bow * lift
        points.append((px + jitter_x, py + jitter_y))
    points.append((ex, ey))
    return points


async def _tcp_open(url: str, timeout_s: float) -> bool:
    parts = urlsplit(url)
    host = parts.hostname
    if not host:
        return False
    port = parts.port or (443 if parts.scheme == "wss" else 80)
    writer: asyncio.StreamWriter | None = None
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout_s)
        return True
    except (OSError, TimeoutError):
        return False
    finally:
        if writer is not None:
            writer.close()


async def _abort_route(route: Route) -> None:
    await route.abort()


# --- pool ----------------------------------------------------------------------------------------


class BrowserPool:
    """Leases live desktops. One session holds one desktop; `session()` waits when all are busy."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.endpoints: list[str] = settings.ws_endpoints
        self.novnc_urls: list[str] = settings.novnc
        self._busy: set[int] = set()
        self._next = 0  # round-robin cursor: the next lease starts looking here
        self._cond = asyncio.Condition()

    async def available(self, timeout_s: float = 2.0) -> bool:
        """True if any desktop's ws port accepts a TCP connection within `timeout_s`."""
        if not self.endpoints:
            return False
        results = await asyncio.gather(*(_tcp_open(ep, timeout_s) for ep in self.endpoints))
        return any(results)

    def describe(self) -> list[dict[str, Any]]:
        """Status for `GET /api/desktops`. No ws endpoints, which are internal."""
        return [
            {
                "id": f"desktop{i + 1}",
                "novnc_url": self.novnc_urls[i] if i < len(self.novnc_urls) else None,
                "busy": i in self._busy,
            }
            for i in range(len(self.endpoints))
        ]

    async def _lease(self) -> int:
        async with self._cond:
            while True:
                n = len(self.endpoints)
                if n == 0:
                    raise RuntimeError("no browser desktops configured (BROWSER_WS_ENDPOINTS is empty)")
                for k in range(n):
                    i = (self._next + k) % n
                    if i not in self._busy:
                        self._busy.add(i)
                        self._next = (i + 1) % n
                        return i
                await self._cond.wait()

    async def _release(self, index: int) -> None:
        async with self._cond:
            self._busy.discard(index)
            self._cond.notify_all()

    @asynccontextmanager
    async def session(
        self, agent: str, emit: Emitter, profile: Profile = "desktop"
    ) -> AsyncIterator[BrowserSession]:
        """Lease a desktop, open a fresh context with the profile, and yield a BrowserSession.

        The context is closed and the desktop released in `finally`, even when the agent raises.
        """
        index = await self._lease()
        desktop_id = f"desktop{index + 1}"
        novnc = self.novnc_urls[index] if index < len(self.novnc_urls) else ""
        playwright: Playwright | None = None
        browser: Browser | None = None
        context: BrowserContext | None = None
        try:
            await emit.emit("desktop", f"Using {desktop_id}", desktop_id=desktop_id, novnc_url=novnc)
            from playwright.async_api import async_playwright

            playwright = await async_playwright().start()
            browser = await playwright.chromium.connect(
                self.endpoints[index], headers=launch_headers(), timeout=CONNECT_TIMEOUT_MS
            )
            context = await browser.new_context(accept_downloads=False, **profile_context_options(profile))
            await context.route(is_blocked_url, _abort_route)
            page = await context.new_page()
            yield BrowserSession(
                agent=agent,
                emit=emit,
                profile=profile,
                page=page,
                settings=self.settings,
                desktop_id=desktop_id,
            )
        finally:
            if context is not None:
                await _quietly(context.close())
            if browser is not None:
                await _quietly(browser.close())
            if playwright is not None:
                await _quietly(playwright.stop())
            await self._release(index)


async def _quietly(coro: Any) -> None:
    try:
        await coro
    except Exception:  # noqa: BLE001 - cleanup must never mask the agent's own error
        pass


# --- session -------------------------------------------------------------------------------------


class BrowserSession:
    """One page on one leased desktop. Created by `BrowserPool.session()`; do not construct directly."""

    def __init__(
        self,
        *,
        agent: str,
        emit: Emitter,
        profile: Profile,
        page: Page,
        settings: Settings,
        desktop_id: str,
    ) -> None:
        self.agent = agent
        self.emit = emit
        self.profile: Profile = profile
        self.page = page
        self.settings = settings
        self.desktop_id = desktop_id
        self.scan_id = emit.scan_id
        self.last_error: str | None = None  # set when goto() failed or timed out; check it, do not assume clean
        self._hops: list[Hop] = []
        self._rng = random.Random()
        viewport = page.viewport_size or {"width": 1366, "height": 768}
        self._pos: tuple[float, float] = (viewport["width"] / 2, viewport["height"] / 2)
        page.on("response", self._on_response)
        page.on("framenavigated", self._on_framenavigated)

    @property
    def url(self) -> str:
        """Current page URL, in the addresses this PC uses (lab aliases mapped back)."""
        return self._from_desktop(self.page.url)

    def _from_desktop(self, url: str) -> str:
        aliases = self.settings.browser_url_aliases
        if not aliases or not url:
            return url
        reverse = ",".join("=".join(reversed(p.split("=", 1))) for p in aliases.split(",") if "=" in p)
        return rewrite_for_desktop(url, reverse)

    # Redirect tracking ---------------------------------------------------------

    def _on_response(self, response: Response) -> None:
        req = response.request
        if not req.is_navigation_request() or req.frame.parent_frame is not None:
            return
        status = response.status
        if 300 <= status < 400:
            record_hop(self._hops, response.url, status=status, location=response.headers.get("location"))

    def _on_framenavigated(self, frame: Frame) -> None:
        if frame.parent_frame is None:
            record_hop(self._hops, frame.url)

    # Navigation ----------------------------------------------------------------

    async def goto(self, url: str, wait: WaitUntil = "networkidle", timeout_ms: int = 30_000) -> list[Hop]:
        """Open `url` and return every hop the browser saw (HTTP 3xx, meta refresh, JS navigations).

        A timeout or network error does not raise. It sets `last_error`, emits an error event, and
        returns the hops seen so far. Treat a result with `last_error` set as retry_later, never clean.
        """
        self._hops.clear()
        self.last_error = None
        await self.emit.emit("navigate", f"Opening {url} as {self.profile}", url=url, profile=self.profile)
        # Chromium drops a Referer set only through extra_http_headers on the document navigation,
        # so the profile's referer is also passed to goto(). Verified against the lab on desktop1.
        referer = _PROFILE_CONTEXT[self.profile]["extra_http_headers"].get("Referer")
        remote_url = rewrite_for_desktop(url, self.settings.browser_url_aliases)
        try:
            if wait == "networkidle":
                # Busy sites (analytics, chat widgets, sliders, video) never go quiet for 500 ms, so
                # waiting for "networkidle" timed out on pages that had fully loaded (a large university's domain,
                # Dec 2026). Only the document itself is required; the rest is a best-effort settle.
                await self.page.goto(remote_url, wait_until="domcontentloaded", timeout=timeout_ms, referer=referer)
                grace: tuple[tuple[Literal["load", "networkidle"], int], ...] = (
                    ("load", LOAD_GRACE_MS),
                    ("networkidle", IDLE_GRACE_MS),
                )
                for state, ms in grace:
                    try:
                        await self.page.wait_for_load_state(state, timeout=ms)
                    except Exception:  # noqa: BLE001, S112 - still busy: the page is already usable
                        break
            else:
                await self.page.goto(remote_url, wait_until=wait, timeout=timeout_ms, referer=referer)
            await asyncio.sleep(SETTLE_MS / 1000)
        except Exception as e:  # noqa: BLE001 - Playwright timeout / net errors
            self.last_error = f"{type(e).__name__}: {e}"
            await self.emit.error(f"navigation failed: {self.last_error}")
        record_hop(self._hops, self.page.url)
        for hop in self._hops:  # report hops in the addresses this PC used, not container-internal names
            hop.url = self._from_desktop(hop.url)
            if hop.location:
                hop.location = self._from_desktop(hop.location)
        return list(self._hops)

    async def screenshot(self, label: str) -> str:
        """Save a PNG under evidence_dir/<scan_id>/. Returns the path relative to evidence_dir (forward slashes)."""
        name = evidence_name(self.agent, self.profile, label, next(_SHOT_COUNTER))
        folder = self.settings.evidence_dir / self.scan_id
        folder.mkdir(parents=True, exist_ok=True)
        await self.page.screenshot(path=str(folder / name))
        rel = Path(self.scan_id, name).as_posix()
        await self.emit.screenshot(rel, label=label, profile=self.profile)
        return rel

    # Human-like input ----------------------------------------------------------

    async def move_to(self, x: float, y: float) -> None:
        """Move the pointer along an eased, slightly bowed path. Emits a `cursor` event every 3rd step."""
        points = human_path(self._pos, (x, y), self.settings.human_mouse_steps, self._rng)
        last = len(points) - 1
        for i, (px, py) in enumerate(points):
            await self.page.mouse.move(px, py)
            if i % 3 == 0 or i == last:
                await self.emit.emit("cursor", x=round(px), y=round(py))
            await asyncio.sleep(0.008 + self._rng.uniform(0.0, 0.012))
        self._pos = (x, y)

    async def click(self, selector: str) -> None:
        """Move to the element's centre, then click there. Raises RuntimeError if it is not visible."""
        box = await self.page.locator(selector).first.bounding_box(timeout=5_000)
        if box is None:
            raise RuntimeError(f"element not visible: {selector}")
        cx = box["x"] + box["width"] / 2
        cy = box["y"] + box["height"] / 2
        await self.move_to(cx, cy)
        await self.emit.emit("click", f"Click {selector}", x=round(cx), y=round(cy), selector=selector)
        await self.page.mouse.click(cx, cy)

    async def type(self, selector: str, text: str) -> None:
        """Click the field, then type with a per-key delay from settings."""
        await self.click(selector)
        await self.emit.emit("type", f"Typing into {selector}", text=text, selector=selector)
        await self.page.type(selector, text, delay=self.settings.human_typing_delay_ms)

    async def scroll(self, dy: float) -> None:
        await self.page.mouse.wheel(0, dy)
        await asyncio.sleep(0.4)

    # Reads ---------------------------------------------------------------------

    async def html(self) -> str:
        return await self.page.content()

    async def title(self) -> str:
        return await self.page.title()
