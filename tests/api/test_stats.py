"""Public stats, geo guesses and the new HTTP endpoints, offline (MemoryStore, fake check)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.api.kavach_api import check as check_module
from apps.api.kavach_api.geo import guess_sector, guess_state
from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.stats import regions, timeseries
from apps.api.kavach_api.store import MemoryStore

from .conftest import build_registry

# --- geo ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("domain", "state"),
    [
        ("odisha.gov.in", "Odisha"),
        ("wb.gov.in", "West Bengal"),
        ("westbengal.gov.in", "West Bengal"),
        ("mahaonline.gov.in", "Maharashtra"),
        ("maharashtra.gov.in", "Maharashtra"),
        ("bihar.gov.in", "Bihar"),
        ("tn.gov.in", "Tamil Nadu"),
        ("tamilnadu.gov.in", "Tamil Nadu"),
        ("kerala.gov.in", "Kerala"),
        ("ap.gov.in", "Andhra Pradesh"),
        ("telangana.gov.in", "Telangana"),
        ("ndmc.gov.in", "Delhi"),
        ("karnataka.gov.in", "Karnataka"),
        ("mp.gov.in", "Madhya Pradesh"),
        ("jk.gov.in", "Jammu and Kashmir"),
        ("https://odisha.gov.in/page", "Odisha"),
        ("cse-rajasthan.ac.in", "Rajasthan"),
    ],
)
def test_guess_state_finds_states_and_uts(domain, state) -> None:
    assert guess_state(domain) == state


@pytest.mark.parametrize("domain", ["kbpcoes.edu.in", "webinar.ac.in", "bengaluru.ac.in", "example.com", "", None])
def test_guess_state_returns_none_when_unsure(domain) -> None:
    assert guess_state(domain) is None


@pytest.mark.parametrize(
    ("domain", "sector"),
    [
        ("iisc.ac.in", "education"),
        ("kbpcoes.edu.in", "education"),
        ("institute.res.in", "research"),
        ("odisha.gov.in", "government"),
        ("nic-portal.nic.in", "government"),
        ("example.org.in", "other"),
        ("example.com", "other"),
        ("", "other"),
    ],
)
def test_guess_sector_from_suffix(domain, sector) -> None:
    assert guess_sector(domain) == sector


# --- stats helpers -----------------------------------------------------------------------------

TODAY = datetime(2026, 12, 10, 12, 0, tzinfo=UTC).date()


def test_timeseries_counts_by_level_per_day_with_zero_days() -> None:
    rows = [
        {"started": datetime(2026, 12, 10, 1, tzinfo=UTC), "level": "red"},
        {"started": datetime(2026, 12, 10, 23, tzinfo=UTC), "level": "red"},
        {"started": datetime(2026, 12, 9, 5, tzinfo=UTC), "level": "green"},
        {"started": datetime(2026, 12, 9, 5, tzinfo=UTC), "level": None},  # unfinished -> unknown
        {"started": datetime(2020, 1, 1, tzinfo=UTC), "level": "red"},  # outside the window
    ]
    out = timeseries(rows, days=3, today=TODAY)
    assert out == [
        {"date": "2026-12-08", "red": 0, "amber": 0, "green": 0, "unknown": 0},
        {"date": "2026-12-09", "red": 0, "amber": 0, "green": 1, "unknown": 1},
        {"date": "2026-12-10", "red": 2, "amber": 0, "green": 0, "unknown": 0},
    ]


def test_regions_have_no_domain_names_and_count_distinct_domains() -> None:
    rows = [
        {"domain": "odisha.gov.in", "level": "red"},
        {"domain": "odisha.gov.in", "level": "green"},  # same domain: counted once, still compromised
        {"domain": "health.odisha.gov.in", "level": "green"},
        {"domain": "police.odisha.gov.in", "level": "green"},
        {"domain": "wb.gov.in", "level": "green"},
        {"domain": "kbpcoes.edu.in", "level": "amber"},
    ]
    meta = {"kbpcoes.edu.in": {"state": "Telangana", "sector": "education"}}
    out = regions(rows, meta)
    assert {tuple(sorted(r)) for r in out} == {("compromised", "scanned", "sector", "state")}
    dumped = json.dumps(out)
    for name in ("odisha.gov.in", "wb.gov.in", "kbpcoes.edu.in"):
        assert name not in dumped
    by_state = {r["state"]: r for r in out}
    assert by_state["Odisha"] == {"state": "Odisha", "sector": "government", "scanned": 3, "compromised": 1}
    # Groups smaller than MIN_GROUP would identify a site: never published on their own.
    assert "West Bengal" not in by_state and "Telangana" not in by_state


def test_small_groups_pool_into_withheld_row() -> None:
    rows = [{"domain": d, "level": "green"} for d in ("wb.gov.in", "bihar.gov.in", "kerala.gov.in")]
    out = regions(rows)
    assert out == [{"state": "withheld", "sector": "government", "scanned": 3, "compromised": 0}]


# --- HTTP -------------------------------------------------------------------------------------


@pytest.fixture
def client(settings, llm, fakes, store):
    deps = AppDeps(
        settings=settings,
        store=store,
        registry=build_registry(fakes),
        llm=llm,
        browser_pool=None,
        scheduler=False,
    )
    with TestClient(create_app(deps)) as test_client:  # runs the lifespan so app.state is filled
        yield test_client


async def _seed(store: MemoryStore) -> None:
    seeds = [
        ("odisha.gov.in", "scan", "red"),
        ("odisha.gov.in", "scan", "green"),
        ("kbpcoes.edu.in", "scan", "amber"),
        ("wb.gov.in", "hunt", "red"),  # hunts are not scans: excluded from stats
    ]
    for domain, kind, level in seeds:
        scan_id = str(uuid4())
        await store.create_scan(scan_id=scan_id, domain=domain, target=domain, kind=kind)
        await store.finish_scan(scan_id, risk_score=50, level=level, headline="test")
    await store.upsert_domain("kbpcoes.edu.in", state="Telangana", sector="education")
    await store.upsert_lookalike("incometax-refund.in", resembles="incometax.gov.in", similarity=0.9,
                                 verdict="lookalike", data={"note": "test"})


async def test_timeseries_endpoint_shape(client, store) -> None:
    await _seed(store)
    body = client.get("/api/stats/timeseries?days=7").json()
    assert len(body) == 7
    assert set(body[0]) == {"date", "red", "amber", "green", "unknown"}
    today = body[-1]
    assert today["date"] == datetime.now(UTC).date().isoformat()
    assert (today["red"], today["amber"], today["green"], today["unknown"]) == (1, 1, 1, 0)
    assert "odisha" not in json.dumps(body)


def test_timeseries_days_are_clamped(client) -> None:
    assert len(client.get("/api/stats/timeseries?days=0").json()) == 1
    assert len(client.get("/api/stats/timeseries?days=100000").json()) == 365
    assert len(client.get("/api/stats/timeseries").json()) == 90


async def test_regions_endpoint_shape_and_no_names(client, store) -> None:
    await _seed(store)
    body = client.get("/api/stats/regions").json()
    assert all(set(row) == {"state", "sector", "scanned", "compromised"} for row in body)
    dumped = json.dumps(body)
    for name in ("odisha.gov.in", "kbpcoes.edu.in", "wb.gov.in"):
        assert name not in dumped
    # The seed has only one or two sites per group: all are below MIN_GROUP, so nothing identifies a site.
    assert all(row["scanned"] >= 3 for row in body)


async def test_lookalikes_endpoint_lists_table_rows(client, store) -> None:
    await _seed(store)
    rows = client.get("/api/lookalikes").json()
    assert len(rows) == 1
    assert rows[0]["domain"] == "incometax-refund.in"
    assert rows[0]["resembles"] == "incometax.gov.in"
    assert rows[0]["verdict"] == "lookalike"


def test_lookalikes_empty_by_default(client) -> None:
    assert client.get("/api/lookalikes").json() == []


def test_check_endpoint_rejects_bad_input_with_400(client) -> None:
    resp = client.post("/api/check", json={"url": "javascript:alert(1)"})
    assert resp.status_code == 400
    assert "http" in resp.json()["detail"]
    resp = client.post("/api/check", json={"url": "http://127.0.0.1/"})
    assert resp.status_code == 400


def test_check_endpoint_returns_the_check_shape(client, monkeypatch) -> None:
    async def fake_check(url, *, store, settings=None):
        return {
            "url": url, "host": "incometax.gov.in", "verdict": "official", "reasons": ["x"],
            "official": True, "on_watchlist": False, "lookalike_of": None,
            "safe_browsing": {"checked": False, "threats": []},
            "quick": {"status": 200, "final_url": url, "redirect_chain": [], "spam_terms": [], "title": "t",
                      "error": None},
            "checked_at": "2026-12-10T00:00:00+00:00",
        }

    monkeypatch.setattr("apps.api.kavach_api.main.check_link", fake_check)
    resp = client.post("/api/check", json={"url": "https://incometax.gov.in"})
    assert resp.status_code == 200
    assert resp.json()["verdict"] == "official"
    assert set(resp.json()) == {
        "url", "host", "verdict", "reasons", "official", "on_watchlist", "lookalike_of",
        "safe_browsing", "quick", "checked_at",
    }


def test_check_endpoint_rate_limits_per_client(client, monkeypatch) -> None:
    calls: list[str] = []

    async def fake_check(url, *, store, settings=None):
        calls.append(url)
        return {"verdict": "official"}

    monkeypatch.setattr("apps.api.kavach_api.main.check_link", fake_check)
    statuses = [client.post("/api/check", json={"url": "https://incometax.gov.in"}).status_code
                for _ in range(11)]
    last = client.post("/api/check", json={"url": "https://incometax.gov.in"})
    assert statuses == [200] * 10 + [429]
    assert last.status_code == 429
    assert last.headers["retry-after"] == "60"
    assert len(calls) == 10


def test_check_limiter_is_a_sliding_window() -> None:
    limiter = check_module.RateLimiter(limit=2, window_s=10, clock=lambda: 0.0)
    assert limiter.allow("a") and limiter.allow("a")
    assert not limiter.allow("a")

