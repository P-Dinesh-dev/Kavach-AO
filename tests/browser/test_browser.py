"""Browser desktop tests. The unit tests need no network and no Playwright install.

Run with:  uv run pytest tests/browser -q
Docker integration (needs the remote desktops and lab up, reachable from this environment):
           uv run pytest tests/browser -q -m docker
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import os
import random
import socket
from pathlib import Path
from typing import Any

import pytest

from agents.core.events import Emitter, MemorySink
from agents.core.settings import Settings, get_settings
from tools.browser import (
    BrowserPool,
    BrowserSession,
    evidence_name,
    human_path,
    is_blocked_url,
    launch_headers,
    profile_context_options,
    record_hop,
)


def make_settings(tmp_path: Path, endpoints: list[str] | None = None, **extra: Any) -> Settings:
    """Settings from arguments only. `_env_file=None` stops the real .env from being read."""
    eps = endpoints if endpoints is not None else ["ws://127.0.0.1:3001/", "ws://127.0.0.1:3002/"]
    novnc = [f"http://127.0.0.1:{6081 + i}/vnc.html" for i in range(len(eps))]
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        browser_ws_endpoints=",".join(eps),
        novnc_urls=",".join(novnc),
        **extra,
    )


# --- profiles ------------------------------------------------------------------------------------


def test_googlebot_profile_is_desktop_googlebot():
    opts = profile_context_options("googlebot")
    assert "Googlebot" in opts["user_agent"]
    assert opts["viewport"] == {"width": 1366, "height": 768}
    assert opts["is_mobile"] is False
    assert opts["extra_http_headers"] == {}


def test_mobile_google_profile_is_android_with_google_referer():
    opts = profile_context_options("mobile_google")
    assert "Android" in opts["user_agent"]
    assert opts["viewport"] == {"width": 412, "height": 915}
    assert opts["is_mobile"] is True
    assert opts["has_touch"] is True
    assert opts["extra_http_headers"] == {"Referer": "https://www.google.com/"}


def test_desktop_profile_is_plain_windows_chrome():
    opts = profile_context_options("desktop")
    assert "Windows" in opts["user_agent"]
    assert "Googlebot" not in opts["user_agent"]
    assert "Android" not in opts["user_agent"]
    assert opts["is_mobile"] is False
    assert opts["extra_http_headers"] == {}


def test_profile_options_are_copies():
    first = profile_context_options("mobile_google")
    first["extra_http_headers"]["Referer"] = "https://evil.example/"
    assert profile_context_options("mobile_google")["extra_http_headers"]["Referer"] == "https://www.google.com/"


def test_launch_header_asks_for_headed_chromium():
    header = launch_headers()["x-playwright-launch-options"]
    options = json.loads(header)
    assert options["headless"] is False
    assert "--start-maximized" in options["args"]


# --- download blocking, naming, hops, path ---------------------------------------------------------


@pytest.mark.parametrize(
    "url, blocked",
    [
        ("https://x.example/Setup.APK?v=2", True),
        ("https://x.example/tool.exe", True),
        ("https://x.example/bundle.zip#frag", True),
        ("https://x.example/apk-info.html", False),
        ("https://x.example/download.apks", False),
        ("https://x.example/", False),
    ],
)
def test_binary_urls_are_blocked(url: str, blocked: bool):
    assert is_blocked_url(url) is blocked


def test_evidence_name_is_plain_and_cannot_escape_the_folder():
    assert evidence_name("chameleon", "mobile_google", "after click!", 3) == (
        "chameleon-mobile_google-after-click-3.png"
    )
    name = evidence_name("../x", "desktop", "../../etc/passwd", 1)
    assert "/" not in name and "\\" not in name and ".." not in name
    assert name.endswith("-1.png")


def test_record_hop_skips_blank_and_repeats():
    hops = []
    assert record_hop(hops, "about:blank") is False
    assert record_hop(hops, "https://a.example/", status=302, location="/b") is True
    assert record_hop(hops, "https://a.example/", status=302, location="/b") is False
    assert record_hop(hops, "https://a.example/b") is True
    assert record_hop(hops, "https://a.example/b") is False
    assert [h.url for h in hops] == ["https://a.example/", "https://a.example/b"]
    assert hops[0].status == 302 and hops[0].location == "/b"
    assert all(h.via == "browser" for h in hops)


def test_human_path_ends_exactly_on_target_and_has_requested_steps():
    points = human_path((0, 0), (300, 120), 25, random.Random(7))
    assert len(points) == 25
    assert points[-1] == (300, 120)
    assert all(math.isfinite(x) and math.isfinite(y) for x, y in points)


def test_human_path_is_deterministic_with_a_seed_and_stays_near_the_line():
    start, end = (10.0, 10.0), (510.0, 310.0)
    a = human_path(start, end, 25, random.Random(42))
    b = human_path(start, end, 25, random.Random(42))
    assert a == b

    dx, dy = end[0] - start[0], end[1] - start[1]
    dist = math.hypot(dx, dy)
    for x, y in a:
        # distance from the straight line through start and end
        off = abs(dy * (x - start[0]) - dx * (y - start[1])) / dist
        assert off <= 0.1 * dist + 3


def test_human_path_with_one_step_is_just_the_target():
    assert human_path((0, 0), (5, 5), 1, random.Random(1)) == [(5, 5)]


# --- pool: leasing, availability ---------------------------------------------------------------


async def test_lease_is_round_robin_and_waits_when_all_busy(tmp_path: Path):
    pool = BrowserPool(make_settings(tmp_path))
    a = await pool._lease()
    b = await pool._lease()
    assert {a, b} == {0, 1}

    waiter = asyncio.create_task(pool._lease())
    await asyncio.sleep(0.05)
    assert not waiter.done(), "third lease must wait while both desktops are busy"

    await pool._release(a)
    c = await asyncio.wait_for(waiter, timeout=2)
    assert c == a

    await pool._release(b)
    await pool._release(c)
    # Cursor moved past the last lease, so the next lease starts from the other desktop.
    assert await pool._lease() == b


async def test_describe_reports_busy_state_without_ws_endpoints(tmp_path: Path):
    pool = BrowserPool(make_settings(tmp_path))
    index = await pool._lease()
    rows = pool.describe()
    assert [r["id"] for r in rows] == ["desktop1", "desktop2"]
    assert rows[index]["busy"] is True
    assert all("ws" not in key for row in rows for key in row)
    await pool._release(index)


async def test_available_detects_open_and_closed_ports(tmp_path: Path):
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    open_port = server.sockets[0].getsockname()[1]
    try:
        up = BrowserPool(make_settings(tmp_path, [f"ws://127.0.0.1:{open_port}/"]))
        assert await up.available() is True
    finally:
        server.close()
        await server.wait_closed()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
    down = BrowserPool(make_settings(tmp_path, [f"ws://127.0.0.1:{closed_port}/"]))
    assert await down.available(timeout_s=2.0) is False


async def test_available_is_false_with_no_endpoints(tmp_path: Path):
    assert await BrowserPool(make_settings(tmp_path, [])).available() is False


# --- session with fake page (no browser) -------------------------------------------------------


class FakeFrame:
    def __init__(self, url: str, parent: FakeFrame | None = None) -> None:
        self.url = url
        self.parent_frame = parent


class FakeRequest:
    def __init__(self, frame: FakeFrame, navigation: bool = True) -> None:
        self.frame = frame
        self._navigation = navigation

    def is_navigation_request(self) -> bool:
        return self._navigation


class FakeResponse:
    def __init__(self, url: str, status: int, headers: dict[str, str], request: FakeRequest) -> None:
        self.url = url
        self.status = status
        self.headers = headers
        self.request = request


class FakeMouse:
    def __init__(self) -> None:
        self.moves: list[tuple[float, float]] = []

    async def move(self, x: float, y: float) -> None:
        self.moves.append((x, y))


class FakePage:
    def __init__(self) -> None:
        self.handlers: dict[str, list[Any]] = {}
        self.viewport_size = {"width": 1366, "height": 768}
        self.url = "about:blank"
        self.mouse = FakeMouse()

    def on(self, event: str, handler: Any) -> None:
        self.handlers.setdefault(event, []).append(handler)

    async def screenshot(self, path: str) -> None:
        Path(path).write_bytes(base64.b64decode(  # 1x1 PNG  # noqa: ASYNC240 (test assertion)
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
        ))


def make_session(tmp_path: Path, emit: Emitter | None = None, steps: int = 25) -> tuple[BrowserSession, FakePage]:
    page = FakePage()
    settings = make_settings(tmp_path, human_mouse_steps=steps)
    session = BrowserSession(
        agent="chameleon",
        emit=emit or Emitter("scan-1", "chameleon", []),
        profile="desktop",
        page=page,  # type: ignore[arg-type]
        settings=settings,
        desktop_id="desktop1",
    )
    return session, page


def test_session_records_redirect_hops_from_main_frame_only(tmp_path: Path):
    session, _ = make_session(tmp_path)
    main = FakeFrame("about:blank")
    session._on_response(FakeResponse("https://college.example/", 302, {"location": "/home"}, FakeRequest(main)))
    # a 3xx on a subresource is not a page hop
    session._on_response(FakeResponse("https://cdn.example/x.js", 302, {}, FakeRequest(main, navigation=False)))
    session._on_framenavigated(FakeFrame("https://college.example/home"))
    session._on_framenavigated(FakeFrame("https://ads.example/", parent=main))  # iframe: ignored
    session._on_framenavigated(FakeFrame("about:blank"))  # ignored

    assert [h.url for h in session._hops] == ["https://college.example/", "https://college.example/home"]
    assert session._hops[0].status == 302
    assert session._hops[0].location == "/home"


async def test_screenshot_saves_under_scan_folder_and_emits_relative_path(tmp_path: Path):
    sink = MemorySink()
    emit = Emitter("scan-9", "chameleon", [sink])
    session, _ = make_session(tmp_path, emit=emit)

    rel = await session.screenshot("home page")

    assert rel.startswith("scan-9/chameleon-desktop-home-page-")
    assert rel.endswith(".png") and "\\" not in rel
    assert (tmp_path / "evidence" / rel).is_file()
    shots = [e for e in sink.events if e.type == "screenshot"]
    assert len(shots) == 1
    assert shots[0].data["path"] == rel
    assert shots[0].data["profile"] == "desktop"


async def test_move_to_emits_cursor_every_third_step(tmp_path: Path):
    sink = MemorySink()
    emit = Emitter("scan-2", "chameleon", [sink])
    session, page = make_session(tmp_path, emit=emit, steps=25)

    await session.move_to(400, 300)

    assert len(page.mouse.moves) == 25
    assert page.mouse.moves[-1] == (400, 300)
    cursor = [e for e in sink.events if e.type == "cursor"]
    assert len(cursor) == len(range(0, 25, 3))  # 9 events for 25 steps


async def test_click_moves_before_clicking_and_emits_click(tmp_path: Path):
    sink = MemorySink()
    emit = Emitter("scan-3", "chameleon", [sink])
    session, page = make_session(tmp_path, emit=emit)

    class FakeMouseWithClick(FakeMouse):
        def __init__(self) -> None:
            super().__init__()
            self.clicks: list[tuple[float, float]] = []

        async def click(self, x: float, y: float) -> None:
            self.clicks.append((x, y))

    page.mouse = FakeMouseWithClick()

    class FakeLocator:
        @property
        def first(self) -> FakeLocator:
            return self

        async def bounding_box(self, timeout: int = 0) -> dict[str, float]:  # noqa: ASYNC109 (mirrors Playwright API)
            return {"x": 100, "y": 200, "width": 40, "height": 20}

    page.locator = lambda selector: FakeLocator()  # type: ignore[attr-defined]

    await session.click("#apply")

    assert page.mouse.clicks == [(120.0, 210.0)]
    assert page.mouse.moves, "click must move the pointer first"
    clicks = [e for e in sink.events if e.type == "click"]
    assert clicks and clicks[0].data["selector"] == "#apply"


# --- docker integration ----------------------------------------------------------------------------


@pytest.mark.docker
async def test_desktop_renders_lab_and_saves_screenshot():
    settings = get_settings()  # read from the environment in the container (BROWSER_WS_ENDPOINTS, DATA_DIR)
    lab_url = os.environ.get("KAVACH_LAB_URL", "http://lab:8088/")
    sink = MemorySink()
    emit = Emitter("docker-it", "browser-test", [sink])
    pool = BrowserPool(settings)

    assert await pool.available(), f"no desktop reachable at {settings.ws_endpoints}"

    async with pool.session("browser-test", emit, profile="desktop") as page:
        hops = await page.goto(lab_url)
        assert page.last_error is None, page.last_error
        rel = await page.screenshot("home")
        title = await page.title()

    desktops = [e for e in sink.events if e.type == "desktop"]
    assert desktops and desktops[0].data["desktop_id"] == "desktop1"
    assert hops and hops[-1].url.rstrip("/") == lab_url.rstrip("/")
    assert "Sri Venkateswara Demo College" in title
    assert (settings.evidence_dir / rel).is_file()


def test_rewrite_for_desktop():
    from tools.browser import rewrite_for_desktop

    aliases = "127.0.0.1:8088=lab.kavach.test:8088"
    assert rewrite_for_desktop("http://127.0.0.1:8088/a?b=1", aliases) == "http://lab.kavach.test:8088/a?b=1"
    assert rewrite_for_desktop("http://127.0.0.1:8088", aliases) == "http://lab.kavach.test:8088"
    assert rewrite_for_desktop("http://127.0.0.1:80889/", aliases) == "http://127.0.0.1:80889/"
    assert rewrite_for_desktop("https://example.gov.in/", aliases) == "https://example.gov.in/"
    assert rewrite_for_desktop("https://example.gov.in/", "") == "https://example.gov.in/"


def test_alias_reverse_mapping_roundtrip():
    from tools.browser import rewrite_for_desktop

    fwd = "127.0.0.1:8088=lab.kavach.test:8088"
    rev = "lab.kavach.test:8088=127.0.0.1:8088"
    u = "http://127.0.0.1:8088/casino-landing"
    assert rewrite_for_desktop(rewrite_for_desktop(u, fwd), rev) == u
