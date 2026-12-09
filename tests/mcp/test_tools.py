import json

import httpx
import pytest
import respx

import mcp_server.server as srv

BASE = "http://kavach.test:8000"


@pytest.fixture(autouse=True)
def _api(monkeypatch):
    monkeypatch.setenv("KAVACH_API_URL", BASE)
    monkeypatch.setattr(srv, "POLL_INTERVAL_S", 0.0)
    monkeypatch.setattr(srv, "SCAN_TIMEOUT_S", 5.0)


def test_api_base_defaults_and_strips_trailing_slash(monkeypatch):
    monkeypatch.delenv("KAVACH_API_URL", raising=False)
    assert srv.api_base() == "http://localhost:8001"
    monkeypatch.setenv("KAVACH_API_URL", "http://api.example/")
    assert srv.api_base() == "http://api.example"


async def test_scan_domain_polls_until_finished():
    with respx.mock(assert_all_mocked=True) as router:
        post = router.post(f"{BASE}/api/scans").mock(return_value=httpx.Response(202, json={"scan_id": "s1"}))
        router.get(f"{BASE}/api/scans/s1").mock(
            side_effect=[
                httpx.Response(200, json={"status": "running", "verdict": None}),
                httpx.Response(200, json={"status": "running", "verdict": None}),
                httpx.Response(200, json={"status": "done", "verdict": {"level": "red", "risk_score": 90}}),
            ]
        )
        out = await srv.scan_domain("example.gov.in")

    assert out == {"scan_id": "s1", "verdict": {"level": "red", "risk_score": 90}}
    assert post.called
    assert json.loads(post.calls.last.request.content) == {"target": "example.gov.in"}


async def test_scan_domain_timeout_is_unknown_not_clean(monkeypatch):
    monkeypatch.setattr(srv, "SCAN_TIMEOUT_S", 0.0)  # the first poll already passes the deadline
    with respx.mock(assert_all_mocked=True) as router:
        router.post(f"{BASE}/api/scans").mock(return_value=httpx.Response(202, json={"scan_id": "slow"}))
        router.get(f"{BASE}/api/scans/slow").mock(
            return_value=httpx.Response(200, json={"status": "running", "verdict": None})
        )
        out = await srv.scan_domain("slow.example")

    assert out["scan_id"] == "slow"
    assert out["verdict"]["level"] == "unknown"
    assert out["verdict"]["timed_out"] is True


async def test_check_link_returns_verdict_and_findings():
    findings = [{"agent": "chameleon", "kind": "cloaking", "severity": 80, "summary": "spam for Googlebot"}]
    with respx.mock(assert_all_mocked=True) as router:
        post = router.post(f"{BASE}/api/scans").mock(return_value=httpx.Response(202, json={"scan_id": "s2"}))
        router.get(f"{BASE}/api/scans/s2").mock(
            return_value=httpx.Response(200, json={"status": "done", "verdict": {"level": "red"}, "findings": findings})
        )
        out = await srv.check_link("https://college.example.ac.in/")

    assert out == {"verdict": {"level": "red"}, "findings": findings}
    assert json.loads(post.calls.last.request.content) == {"target": "https://college.example.ac.in/"}


async def test_check_link_timeout_returns_empty_findings(monkeypatch):
    monkeypatch.setattr(srv, "SCAN_TIMEOUT_S", 0.0)
    with respx.mock(assert_all_mocked=True) as router:
        router.post(f"{BASE}/api/scans").mock(return_value=httpx.Response(202, json={"scan_id": "s3"}))
        router.get(f"{BASE}/api/scans/s3").mock(return_value=httpx.Response(200, json={"status": "queued"}))
        out = await srv.check_link("https://slow.example/")

    assert out["findings"] == []
    assert out["verdict"]["level"] == "unknown"


async def test_get_watchlist_returns_the_api_list():
    rows = [{"domain": "sujogportal.odisha.gov.in", "level": "red"}]
    with respx.mock(assert_all_mocked=True) as router:
        router.get(f"{BASE}/api/watchlist").mock(return_value=httpx.Response(200, json=rows))
        assert await srv.get_watchlist() == rows


async def test_get_scan_fetches_by_id_and_escapes_the_path():
    with respx.mock(assert_all_mocked=True) as router:
        route = router.get(f"{BASE}/api/scans/a%2Fb").mock(
            return_value=httpx.Response(200, json={"scan_id": "a/b", "status": "done"})
        )
        out = await srv.get_scan("a/b")

    assert route.called
    assert out == {"scan_id": "a/b", "status": "done"}


async def test_api_error_status_is_raised_not_swallowed():
    with respx.mock(assert_all_mocked=True) as router:
        router.get(f"{BASE}/api/watchlist").mock(return_value=httpx.Response(500, json={"detail": "down"}))
        with pytest.raises(httpx.HTTPStatusError):
            await srv.get_watchlist()


async def test_server_is_named_kavach_and_exposes_the_four_tools():
    assert srv.mcp.name == "kavach"
    tools = await srv.mcp.list_tools()
    assert {t.name for t in tools} == {"scan_domain", "check_link", "get_watchlist", "get_scan"}
