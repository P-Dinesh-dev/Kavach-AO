"""GET /api/usage and usage_report(): statuses, fingerprints, live checks, auth. Offline (respx, fake pool)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from agents.core.settings import Settings
from apps.api.kavach_api import usage as report_mod
from apps.api.kavach_api.main import AppDeps, create_app
from apps.api.kavach_api.store import MemoryStore
from tools import usage as ledger

from .conftest import build_registry

KEY = "test-access-key-not-real"
GROQ_KEY = "gsk_TEST_ONLY_0123456789abcdefghijklmnop"
SERP_KEY = "serp_TEST_ONLY_abcdef123456"
OR_KEY = "sk-or-TEST_ONLY_987654"
CATALOG = json.loads((report_mod.CATALOG_PATH).read_text(encoding="utf-8"))
ALL_ENV = {name for svc in CATALOG["services"] for name in svc["env_vars"]}
PROVIDER_IDS = [svc["id"] for svc in CATALOG["services"]]


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch):
    """No real key from the environment or .env reaches a test, and live-check caches start empty."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in ALL_ENV:
        monkeypatch.delenv(name, raising=False)
    report_mod.clear_live_cache()
    yield
    report_mod.clear_live_cache()


def _settings(tmp_path: Path, **keys: str) -> Settings:
    base = {"database_url": ""}
    base.update(keys)
    return Settings(_env_file=None, data_dir=tmp_path / "data", **base)


def _write_calls(data_dir: Path, provider: str, count: int, *, model: str = "", tokens: int = 0,
                 day: date | None = None) -> None:
    day = day or datetime.now(UTC).date()
    folder = data_dir / "usage"
    folder.mkdir(parents=True, exist_ok=True)
    row = {"ts": f"{day.isoformat()}T12:00:00Z", "provider": provider, "model": model, "kind": "completion",
           "tokens_in": tokens, "tokens_out": 0, "ok": True}
    with (folder / f"{day.isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
        for _ in range(count):
            fh.write(json.dumps(row) + "\n")


def _find(report: dict, provider_id: str) -> dict:
    return next(p for p in report["providers"] if p["id"] == provider_id)


def _sha8(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


async def test_report_shape_and_fingerprints_never_expose_keys(tmp_path: Path) -> None:
    settings = _settings(tmp_path, groq_api_key=GROQ_KEY, gemini_api_key="gem_TEST_ONLY_key_value_1")
    report = await report_mod.usage_report(settings)

    assert set(report) == {"generated_at", "note", "providers", "costs"}
    assert [p["id"] for p in report["providers"]] == PROVIDER_IDS
    assert set(_find(report, "groq")) == {
        "id", "name", "category", "configured", "key_fingerprint", "limits", "live",
        "status", "rotate_hint", "docs_url", "console_url",
    }
    groq = _find(report, "groq")
    assert groq["configured"] is True and groq["key_fingerprint"] == _sha8(GROQ_KEY)
    assert groq["key_fingerprint"] != GROQ_KEY and len(groq["key_fingerprint"]) == 8
    dumped = json.dumps(report)
    assert GROQ_KEY not in dumped and "gem_TEST_ONLY_key_value_1" not in dumped
    assert "TEST_ONLY" not in dumped
    assert "config/free_tiers" not in dumped  # the catalog path is never exposed


async def test_unconfigured_services_report_not_configured(tmp_path: Path) -> None:
    report = await report_mod.usage_report(_settings(tmp_path))
    assert all(p["status"] == "not_configured" for p in report["providers"])
    assert all(p["configured"] is False and p["key_fingerprint"] is None for p in report["providers"])


async def test_status_thresholds_from_local_ledger(tmp_path: Path) -> None:
    settings = _settings(tmp_path, groq_api_key=GROQ_KEY, gemini_api_key="gem-key-1", openrouter_api_key=OR_KEY)
    _write_calls(settings.data_dir, "groq", 1000, model="openai/gpt-oss-20b")          # 100% -> exhausted
    _write_calls(settings.data_dir, "gemini", 200, model="gemini-3.5-flash")            # 80% -> warn
    _write_calls(settings.data_dir, "openrouter", 10, model="nvidia/x:free")           # 20% -> ok

    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://openrouter.ai/api/v1/key").mock(return_value=httpx.Response(200, json={"data": {}}))
        report = await report_mod.usage_report(settings)
    groq = _find(report, "groq")
    rows = {row["label"]: row for row in groq["limits"]}
    per_model_row = rows["gpt-oss-20b requests per day (approx.)"]
    assert per_model_row["used"] == 1000 and per_model_row["limit"] == 1000
    assert per_model_row["percent"] == 100.0 and per_model_row["unit"] == "requests"
    assert per_model_row["period"] == "day" and per_model_row["reset_at"].endswith("Z")
    assert groq["status"] == "exhausted"
    assert rows["gpt-oss-120b requests per day (approx.)"]["used"] == 0  # ledger on, no calls: known zero

    gemini = _find(report, "gemini")
    assert gemini["limits"][0]["used"] == 200 and gemini["status"] == "warn"
    assert _find(report, "openrouter")["status"] == "ok"


async def test_services_without_data_are_unknown(tmp_path: Path) -> None:
    settings = _settings(tmp_path, sarvam_api_key="sarvam-test-1", telegram_bot_token="t", telegram_chat_id="1")
    report = await report_mod.usage_report(settings)
    sarvam = _find(report, "sarvam")
    assert sarvam["status"] == "unknown" and sarvam["limits"][0]["used"] is None
    assert sarvam["limits"][0]["unit"] == "INR" and sarvam["limits"][0]["reset_at"] is None
    telegram = _find(report, "telegram")
    assert telegram["configured"] is True and telegram["status"] == "unknown" and telegram["limits"] == []


async def test_serpapi_live_check_replaces_local_count_and_is_cached(tmp_path: Path) -> None:
    settings = _settings(tmp_path, serpapi_api_key=SERP_KEY)
    _write_calls(settings.data_dir, "serpapi", 3)
    body = {"plan_searches_left": 200, "searches_per_month": 250, "this_month_usage": 50}
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get("https://serpapi.com/account.json").mock(return_value=httpx.Response(200, json=body))
        first = await report_mod.usage_report(settings)
        second = await report_mod.usage_report(settings)
    assert route.call_count == 1  # second report is served from the 5-minute cache
    assert "api_key=" + SERP_KEY in str(route.calls[0].request.url)
    serp = _find(first, "serpapi")
    assert serp["live"] == body
    assert serp["limits"][0]["used"] == 50 and serp["limits"][0]["percent"] == 20.0
    assert serp["status"] == "ok"
    assert _find(second, "serpapi")["live"] == body
    assert SERP_KEY not in json.dumps(first)


async def test_live_failure_is_reported_without_url_or_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path, serpapi_api_key=SERP_KEY)
    _write_calls(settings.data_dir, "serpapi", 7)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://serpapi.com/account.json").mock(side_effect=httpx.ConnectError(f"boom {SERP_KEY}"))
        report = await report_mod.usage_report(settings)
    serp = _find(report, "serpapi")
    assert serp["live"] == {"error": "request failed (ConnectError)"}
    assert serp["limits"][0]["used"] == 7  # falls back to the local ledger
    assert SERP_KEY not in json.dumps(report)


async def test_live_http_error_is_a_status_code(tmp_path: Path) -> None:
    settings = _settings(tmp_path, serpapi_api_key=SERP_KEY)
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get("https://serpapi.com/account.json").mock(return_value=httpx.Response(401))
        report = await report_mod.usage_report(settings)
    serp = _find(report, "serpapi")
    assert serp["live"] == {"error": "HTTP 401"}
    assert serp["limits"][0]["used"] == 0  # no live number: falls back to the local ledger (no calls yet)
    assert serp["status"] == "ok"


async def test_openrouter_live_uses_bearer_header_and_free_tier_flag(tmp_path: Path) -> None:
    settings = _settings(tmp_path, openrouter_api_key=OR_KEY)
    body = {"data": {"usage": 0.25, "limit": None, "is_free_tier": True, "rate_limit": {"requests": 50}}}
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get("https://openrouter.ai/api/v1/key").mock(return_value=httpx.Response(200, json=body))
        report = await report_mod.usage_report(settings)
    assert route.calls[0].request.headers["authorization"] == f"Bearer {OR_KEY}"
    live = _find(report, "openrouter")["live"]
    assert live == {"usage": 0.25, "limit": None, "is_free_tier": True, "rate_limit": {"requests": 50}}
    assert OR_KEY not in json.dumps(report)


class _FakePool:
    """Stands in for the asyncpg pool that PgStore keeps in `_pool`."""

    def __init__(self, size_bytes: int) -> None:
        self.size_bytes = size_bytes
        self.queries: list[str] = []

    async def fetchval(self, query: str) -> int:
        self.queries.append(query)
        return self.size_bytes


class _PgLike:
    def __init__(self, pool: _FakePool) -> None:
        self._pool = pool


async def test_supabase_size_from_store_pool_against_free_limit(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="postgres://x", supabase_secret_key="sb_TEST_ONLY_key")
    pool = _FakePool(250 * 1024 * 1024)
    report = await report_mod.usage_report(settings, store=_PgLike(pool))
    db = _find(report, "supabase")
    assert pool.queries == ["select pg_database_size(current_database())"]
    assert db["live"] == {"database_mb": 250.0}
    assert db["limits"][0]["used"] == 250.0 and db["limits"][0]["percent"] == 50.0
    assert db["status"] == "ok"
    assert "postgres://" not in json.dumps(report) and "sb_TEST_ONLY_key" not in json.dumps(report)


async def test_supabase_live_is_skipped_for_memory_store(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="postgres://x", supabase_secret_key="sb_TEST_ONLY_key")
    report = await report_mod.usage_report(settings, store=MemoryStore())
    assert _find(report, "supabase")["live"] is None
    assert _find(report, "supabase")["status"] == "unknown"


def test_summary_and_report_share_the_same_ledger_folder(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    ledger.record("groq", model="openai/gpt-oss-20b", kind="completion", data_dir=settings.data_dir)
    assert ledger.summary(data_dir=settings.data_dir)["providers"]["groq"]["today"]["requests"] == 1


def test_next_reset_for_month_rolls_into_next_year() -> None:
    dec = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
    assert report_mod._next_reset("month", dec) == "2027-01-01T00:00:00Z"
    assert report_mod._next_reset("day", dec) == "2026-12-13T00:00:00Z"
    assert report_mod._next_reset("once", dec) is None
    assert (dec + timedelta(days=1)).date().isoformat() == "2026-12-13"


# --- route ------------------------------------------------------------------------------------------


@pytest.fixture
def make_client(store, llm, fakes):
    def _make(cfg: Settings) -> TestClient:
        deps = AppDeps(settings=cfg, store=store, registry=build_registry(fakes), llm=llm,
                       browser_pool=None, scheduler=False)
        return TestClient(create_app(deps))

    return _make


def test_usage_route_is_200_when_auth_is_off(make_client, settings) -> None:
    with make_client(settings) as client:
        resp = client.get("/api/usage")
    assert resp.status_code == 200
    body = resp.json()
    assert [p["id"] for p in body["providers"]] == PROVIDER_IDS
    assert body["note"]


def test_usage_route_requires_login_when_auth_is_on(make_client, settings) -> None:
    cfg = settings.model_copy(update={"kavach_access_key": KEY})
    with make_client(cfg) as client:
        assert client.get("/api/usage").status_code == 401
        assert client.get("/api/usage", headers={"Authorization": "Bearer nonsense"}).status_code == 401
        token = client.post("/api/auth/login", json={"key": KEY}).json()["token"]
        resp = client.get("/api/usage", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert KEY not in resp.text
