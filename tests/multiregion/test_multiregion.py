"""Multi-region scanner tests. Offline: the local fetch is patched, worker calls go through respx,
the soft-404 probe is patched. Real tools.scoring / tools.diff run on the fake pages.

Run with:  scripts/py -m pytest tests/multiregion -q
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from agents.core import AgentContext, null_emitter
from agents.core.settings import Settings
from agents.multiregion import MultiRegionAgent
from tools.models import FetchResult, Soft404Result

URL = "https://sujogportal.odisha.gov.in/"
EU = "https://fw-eu.test"
AP = "https://fw-ap.test"
CLEAN = "<html><title>Portal</title><body>Notices and tenders for the public</body></html>"
SPAM = "<html><title>Portal</title><body>Notices. Slot gacor maxwin togel daftar</body></html>"
TOKEN = "unit-test-token"


def page(html: str, url: str = URL, profile: str = "mobile_google", final: str | None = None) -> FetchResult:
    return FetchResult(url=url, profile=profile, final_url=final or url, status=200, html=html,
                       title="Portal")


@pytest.fixture(autouse=True)
def no_soft404(monkeypatch):
    async def fake(domain: str, profile: str = "googlebot") -> Soft404Result:
        return Soft404Result(domain=domain, probe_url=f"https://{domain}/zq81", status=404)

    monkeypatch.setattr("tools.soft404.check", fake)


def local_pages(monkeypatch, html: str = CLEAN, final: str | None = None) -> None:
    async def fake_fetch(url: str, profile: str = "desktop", **kw) -> FetchResult:
        return page(html, url=url, profile=profile, final=final)

    monkeypatch.setattr("tools.http.fetch", fake_fetch)


def make_agent(workers: str) -> MultiRegionAgent:
    settings = Settings(_env_file=None, fetch_workers=workers, fetch_worker_token=TOKEN)
    return MultiRegionAgent(AgentContext(settings=settings, llm=None))


def worker_route(router: respx.MockRouter, base: str, html: str, final: str | None = None,
                 seen: list[dict] | None = None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append({"token": request.headers.get("x-kavach-token"), **body})
        result = page(html, url=body["url"], profile=body["profile"], final=final)
        return httpx.Response(200, json=result.model_dump(mode="json"))

    router.post(f"{base}/fetch").mock(side_effect=handler)


async def scan(agent: MultiRegionAgent):
    return await agent.scan(URL, null_emitter("multiregion", "test"))


async def test_spam_seen_in_only_one_region_is_cloaking(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU},ap={AP}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, CLEAN)
        worker_route(router, AP, SPAM)  # only the Asia-Pacific worker sees the spam
        findings = await scan(agent)

    f = findings[0]
    assert f.kind == "cloaking"
    assert f.data["region_specific"] is True
    assert set(f.data["checked_regions"]) == {"local", "eu", "ap"}  # ap answered, it just saw spam
    assert f.data["regions"]["ap"]["mobile_google"]["spam_terms"]


async def test_all_regions_agree_and_clean_is_clean(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU},ap={AP}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, CLEAN)
        worker_route(router, AP, CLEAN)
        findings = await scan(agent)

    assert findings[0].kind == "clean"
    assert findings[0].data["region_specific"] is False
    assert sorted(findings[0].data["checked_regions"]) == ["ap", "eu", "local"]


async def test_spam_in_every_region_is_not_called_cloaking(monkeypatch):
    local_pages(monkeypatch, SPAM)
    agent = make_agent(f"eu={EU}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, SPAM)
        findings = await scan(agent)

    assert findings[0].kind == "injected_spam"
    assert findings[0].data["region_specific"] is False


async def test_off_site_redirect_in_one_region_is_cloaking(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, CLEAN, final="https://slot-win.xyz/")
        findings = await scan(agent)

    assert findings[0].kind == "cloaking"
    assert findings[0].data["regions"]["eu"]["googlebot"]["off_site"] is True


async def test_no_workers_is_retry_later_and_says_only_local_was_checked(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    findings = await scan(make_agent(""))

    f = findings[0]
    assert f.kind == "retry_later"
    assert "only the local region" in f.summary.lower()
    assert "not a clean result" in f.summary.lower()


async def test_unreachable_worker_is_never_clean(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU},ap={AP}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, CLEAN)
        router.post(f"{AP}/fetch").mock(side_effect=httpx.ConnectError("refused"))
        findings = await scan(agent)

    f = findings[0]
    assert f.kind == "retry_later"
    assert "ap" in f.data["unreachable_regions"]
    assert "not a clean result" in f.summary.lower()


async def test_worker_that_rejects_the_token_is_retry_later(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU}")
    with respx.mock(assert_all_called=False) as router:
        router.post(f"{EU}/fetch").mock(return_value=httpx.Response(401, json={"detail": "bad token"}))
        findings = await scan(agent)

    assert findings[0].kind == "retry_later"
    assert "401" in findings[0].data["regions"]["eu"]["googlebot"]["failure"]


async def test_worker_timeout_is_retry_later(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    agent = make_agent(f"eu={EU}")
    with respx.mock(assert_all_called=False) as router:
        router.post(f"{EU}/fetch").mock(side_effect=httpx.ReadTimeout("slow"))
        findings = await scan(agent)

    assert findings[0].kind == "retry_later"
    assert findings[0].data["regions"]["eu"]["mobile_google"]["failure"] == "timed out"


async def test_worker_receives_the_shared_token_and_profile(monkeypatch):
    local_pages(monkeypatch, CLEAN)
    seen: list[dict] = []
    agent = make_agent(f"eu={EU}")
    with respx.mock(assert_all_called=False) as router:
        worker_route(router, EU, CLEAN, seen=seen)
        await scan(agent)

    assert {s["profile"] for s in seen} == {"mobile_google", "googlebot"}
    assert all(s["token"] == TOKEN for s in seen)
    assert all(s["url"] == URL for s in seen)
