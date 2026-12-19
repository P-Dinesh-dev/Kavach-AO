"""tools.http: redirect hops, binary refusal, TLS fallback, retries, timeouts, throttle. Offline."""

from __future__ import annotations

import time

import httpx
import respx

from tools import http as http_tool
from tools.http import PROFILES, DomainThrottle, fetch, fetch_all_profiles

HTML = {"content-type": "text/html; charset=utf-8"}


async def test_redirect_chain_records_every_http_hop():
    with respx.mock:
        respx.get("https://a.gov.in/").mock(
            return_value=httpx.Response(301, headers={"location": "https://a.gov.in/new"})
        )
        respx.get("https://a.gov.in/new").mock(return_value=httpx.Response(302, headers={"location": "/final"}))
        respx.get("https://a.gov.in/final").mock(
            return_value=httpx.Response(200, text="<title>Final Page</title>", headers=HTML)
        )
        r = await fetch("https://a.gov.in/")
    assert r.error is None
    assert r.status == 200
    assert r.final_url == "https://a.gov.in/final"
    assert [(h.url, h.status, h.via) for h in r.redirect_chain] == [
        ("https://a.gov.in/", 301, "http"),
        ("https://a.gov.in/new", 302, "http"),
    ]
    assert r.redirect_chain[1].location == "https://a.gov.in/final"
    assert r.title == "Final Page"


async def test_meta_and_js_redirects_are_recorded_but_not_followed():
    html = (
        '<html><head><meta http-equiv="refresh" content="0;url=https://spam.example.com/x"></head>'
        '<body><script>window.location="https://other.example.org/y"</script></body></html>'
    )
    with respx.mock:
        respx.get("https://lab.gov.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        spam = respx.get("https://spam.example.com/x").mock(return_value=httpx.Response(200, text="x"))
        other = respx.get("https://other.example.org/y").mock(return_value=httpx.Response(200, text="y"))
        r = await fetch("https://lab.gov.in/")
    assert not spam.called and not other.called
    assert [(h.via, h.location) for h in r.redirect_chain] == [
        ("meta", "https://spam.example.com/x"),
        ("js", "https://other.example.org/y"),
    ]
    assert r.final_url == "https://lab.gov.in/"


async def test_js_location_replace_is_recorded():
    html = "<script>location.replace('/go/elsewhere')</script>"
    with respx.mock:
        respx.get("https://lab.gov.in/").mock(return_value=httpx.Response(200, text=html, headers=HTML))
        r = await fetch("https://lab.gov.in/")
    assert [(h.via, h.location) for h in r.redirect_chain] == [("js", "https://lab.gov.in/go/elsewhere")]


async def test_apk_url_is_refused_without_a_request():
    with respx.mock:
        apk = respx.get("https://x.gov.in/files/app.apk").mock(return_value=httpx.Response(200, content=b"PK"))
        r = await fetch("https://x.gov.in/files/app.apk")
    assert not apk.called
    assert r.blocked_download is True
    assert r.html == ""


async def test_binary_content_type_is_refused_before_reading_body():
    with respx.mock:
        respx.get("https://x.gov.in/download").mock(
            return_value=httpx.Response(
                200, content=b"MZ\x90\x00", headers={"content-type": "application/octet-stream"}
            )
        )
        r = await fetch("https://x.gov.in/download")
    assert r.blocked_download is True
    assert r.html == ""
    assert r.status == 200


async def test_android_package_content_type_is_refused():
    with respx.mock:
        respx.get("https://x.gov.in/get").mock(
            return_value=httpx.Response(
                200, content=b"PK", headers={"content-type": "application/vnd.android.package-archive"}
            )
        )
        r = await fetch("https://x.gov.in/get")
    assert r.blocked_download is True


async def test_tls_failure_retries_once_without_verification_and_flags_it():
    ok = httpx.Response(200, text="<title>Old Portal</title>", headers=HTML)
    with respx.mock:
        route = respx.get("https://old.gov.in/").mock(
            side_effect=[httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"), ok]
        )
        r = await fetch("https://old.gov.in/")
    assert route.call_count == 2
    assert r.status == 200
    assert r.title == "Old Portal"
    assert r.headers["x-kavach-tls"] == "invalid"


async def test_timeout_is_reported_and_not_retried():
    with respx.mock:
        route = respx.get("https://slow.gov.in/").mock(side_effect=httpx.ReadTimeout("slow"))
        r = await fetch("https://slow.gov.in/")
    assert route.call_count == 1
    assert r.timed_out is True
    assert r.error == "timeout"
    assert r.ok is False


async def test_server_errors_are_retried_twice_then_returned():
    with respx.mock:
        route = respx.get("https://flaky.gov.in/").mock(
            side_effect=[httpx.Response(503), httpx.Response(503), httpx.Response(200, text="<title>Up</title>", headers=HTML)]
        )
        r = await fetch("https://flaky.gov.in/")
    assert route.call_count == 3
    assert r.status == 200 and r.title == "Up"


async def test_connection_errors_give_up_after_three_attempts():
    with respx.mock:
        route = respx.get("https://down.gov.in/").mock(side_effect=httpx.ConnectError("connection refused"))
        r = await fetch("https://down.gov.in/")
    assert route.call_count == 3
    assert r.error is not None and r.error.startswith("ConnectError")
    assert r.timed_out is False


async def test_redirect_loop_stops_after_ten_hops():
    with respx.mock:
        route = respx.get("https://loop.gov.in/").mock(
            return_value=httpx.Response(302, headers={"location": "https://loop.gov.in/"})
        )
        r = await fetch("https://loop.gov.in/")
    assert route.call_count == 11
    assert r.error is not None and "too many redirects" in r.error


async def test_follow_false_stops_at_first_redirect():
    with respx.mock:
        respx.get("https://a.gov.in/").mock(
            return_value=httpx.Response(301, headers={"location": "https://a.gov.in/next"})
        )
        nxt = respx.get("https://a.gov.in/next").mock(return_value=httpx.Response(200, text="x"))
        r = await fetch("https://a.gov.in/", follow=False)
    assert not nxt.called
    assert r.status == 301
    assert len(r.redirect_chain) == 1


async def test_each_profile_sends_its_own_user_agent_and_referer():
    with respx.mock:
        route = respx.get("https://a.gov.in/").mock(return_value=httpx.Response(200, text="<title>T</title>", headers=HTML))
        results = await fetch_all_profiles("https://a.gov.in/")
    assert set(results) == {"googlebot", "mobile_google", "desktop"}
    agents = [c.request.headers["user-agent"] for c in route.calls]
    assert any("Googlebot" in a for a in agents)
    assert any("Android" in a for a in agents)
    assert any("Windows" in a for a in agents)
    mobile = next(c.request for c in route.calls if "Android" in c.request.headers["user-agent"])
    assert mobile.headers["referer"] == "https://www.google.com/"
    assert all(c.request.headers["accept-language"].startswith("en-IN") for c in route.calls)
    assert PROFILES["mobile_google"]["Referer"] == "https://www.google.com/"


async def test_non_html_body_is_not_read_into_html():
    with respx.mock:
        respx.get("https://a.gov.in/data.json").mock(
            return_value=httpx.Response(200, text='{"a": 1}', headers={"content-type": "application/json"})
        )
        r = await fetch("https://a.gov.in/data.json")
    assert r.html == ""
    assert r.status == 200


async def test_domain_throttle_spaces_requests_to_the_same_registrable_host():
    throttle = DomainThrottle(min_interval_s=0.2)
    await throttle.wait("https://a.gov.in/x")
    start = time.monotonic()
    await throttle.wait("https://www.a.gov.in/y")
    assert time.monotonic() - start >= 0.18
    start = time.monotonic()
    await throttle.wait("https://b.gov.in/")
    assert time.monotonic() - start < 0.05


async def test_fetch_never_raises_on_unexpected_errors(monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(http_tool, "_request", boom)
    r = await fetch("https://a.gov.in/")
    assert r.error == "RuntimeError: kaboom"


# --- SSRF guard for the public link check ------------------------------------------------------

import pytest as _pytest  # noqa: E402


@_pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest/meta-data/",  # cloud metadata
    "http://127.0.0.1:8001/api/health",
    "http://10.0.0.5/",
    "http://localhost/",
    "http://[::1]/",
])
async def test_block_private_refuses_internal_addresses(url):
    from tools.http import fetch

    res = await fetch(url, "desktop", block_private=True)
    assert res.error == "blocked: address is private or reserved"
    assert res.status is None and res.html == ""


async def test_block_private_checks_every_redirect_hop():
    import httpx
    import respx

    from tools.http import fetch

    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://public.example.gov.in/go").mock(
            return_value=httpx.Response(302, headers={"location": "http://169.254.169.254/x"})
        )
        res = await fetch("https://public.example.gov.in/go", "desktop", block_private=True)
    assert res.error == "blocked: address is private or reserved"
    assert [h.location for h in res.redirect_chain] == ["http://169.254.169.254/x"]


async def test_domain_throttle_lets_different_servers_of_one_org_go_faster():
    # Different subdomains of one organisation only wait the organisation share (a quarter of the gap),
    # so a big university's 40 subdomains are not read one every 2 s (a large university's domain, Dec 2026).
    throttle = DomainThrottle(min_interval_s=0.4)
    await throttle.wait("https://a.ac.in/")
    start = time.monotonic()
    await throttle.wait("https://lms.a.ac.in/")
    gap = time.monotonic() - start
    assert 0.08 <= gap < 0.3
    # The same server still waits the full gap.
    start = time.monotonic()
    await throttle.wait("https://lms.a.ac.in/page")
    assert time.monotonic() - start >= 0.38
