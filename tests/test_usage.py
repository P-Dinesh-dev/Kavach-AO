"""Usage ledger (tools/usage.py), its hooks in agents/core/llm.py and tools/search.py. Offline.

Data lives in tmp dirs. Settings never reads .env here: the autouse fixture turns env_file off.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import litellm
import pytest
import respx

from agents.core import get_settings
from agents.core.llm import LLM, LLMError
from agents.core.settings import Settings
from tools import search as search_tool
from tools import usage as usage_mod
from tools.usage import model_price, parse_model, rate_limit_headers, record, scan_cost, summary

SERP_URL = "https://serpapi.com/search.json"
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
LEDGER_KEYS = {"ts", "provider", "model", "kind", "tokens_in", "tokens_out", "ok"}


@pytest.fixture(autouse=True)
def _never_read_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)


def _today() -> date:
    return datetime.now(UTC).date()


def _row(day: date, provider: str, *, model: str = "", ok: bool = True, tin: int = 0, tout: int = 0,
         headers: dict | None = None) -> dict:
    row = {
        "ts": f"{day.isoformat()}T12:00:00Z", "provider": provider, "model": model,
        "kind": "completion", "tokens_in": tin, "tokens_out": tout, "ok": ok,
    }
    if headers:
        row["rate_limit"] = headers
    return row


def _write(data_dir: Path, day: date, rows: list[dict]) -> None:
    folder = data_dir / "usage"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{day.isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def _lines(data_dir: Path, day: date | None = None) -> list[dict]:
    rows: list[dict] = []
    for path in sorted((data_dir / "usage").glob("*.jsonl")):
        if day is None or path.name == f"{day.isoformat()}.jsonl":
            rows += [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows


# --- parsing and header filtering -----------------------------------------------------------------


def test_parse_model_splits_litellm_prefix() -> None:
    assert parse_model("groq/openai/gpt-oss-20b") == ("groq", "openai/gpt-oss-20b")
    assert parse_model("gemini/gemini-3.5-flash") == ("gemini", "gemini-3.5-flash")
    assert parse_model("openrouter/nvidia/nemotron-3.5-super-vl:free") == ("openrouter", "nvidia/nemotron-3.5-super-vl:free")
    assert parse_model("gpt-4o") == ("other", "gpt-4o")


def test_rate_limit_headers_keep_only_rate_limit_names() -> None:
    raw = {
        "llm_provider-x-ratelimit-remaining-requests": "5",
        "X-RateLimit-Limit": "1, 2000",
        "ratelimit-reset": "3",
        "Set-Cookie": "sid=abc",
        "Authorization": "Bearer not-a-real-token",
        "X-Request-Id": "r1",
    }
    assert rate_limit_headers(raw) == {
        "x-ratelimit-remaining-requests": "5",
        "x-ratelimit-limit": "1, 2000",
        "ratelimit-reset": "3",
    }


def test_rate_limit_headers_truncate_and_tolerate_bad_input() -> None:
    assert len(rate_limit_headers({"x-ratelimit-limit": "9" * 500})["x-ratelimit-limit"]) == 80
    assert rate_limit_headers(None) == {}
    assert rate_limit_headers("not a mapping") == {}  # type: ignore[arg-type]


# --- writing ----------------------------------------------------------------------------------------


def test_record_appends_one_utc_line_per_call(tmp_path: Path) -> None:
    record("groq", model="openai/gpt-oss-20b", kind="completion", tokens_in=12, tokens_out=3, data_dir=tmp_path)
    record("groq", model="openai/gpt-oss-20b", kind="completion", ok=False, data_dir=tmp_path)
    rows = _lines(tmp_path, _today())
    assert len(rows) == 2
    assert set(rows[0]) == LEDGER_KEYS
    assert rows[0]["tokens_in"] == 12 and rows[0]["tokens_out"] == 3 and rows[0]["ok"] is True
    assert rows[1]["ok"] is False


def test_record_stores_rate_limits_but_never_secrets(tmp_path: Path) -> None:
    record("groq", model="openai/gpt-oss-20b", kind="completion", data_dir=tmp_path, headers={
        "llm_provider-x-ratelimit-remaining-tokens": "180000",
        "authorization": "Bearer SHOULD-NOT-APPEAR",
        "cookie": "session=SHOULD-NOT-APPEAR",
    })
    text = (tmp_path / "usage" / f"{_today().isoformat()}.jsonl").read_text(encoding="utf-8")
    assert "SHOULD-NOT-APPEAR" not in text
    assert json.loads(text)["rate_limit"] == {"x-ratelimit-remaining-tokens": "180000"}


def test_record_never_raises_when_storage_is_unusable(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a folder", encoding="utf-8")
    record("groq", kind="completion", data_dir=blocker)  # must not raise


# --- aggregation ------------------------------------------------------------------------------------


def test_summary_windows_per_provider_and_model(tmp_path: Path) -> None:
    today = _today()
    old = today - timedelta(days=10)
    _write(tmp_path, today, [
        _row(today, "groq", model="openai/gpt-oss-20b", tin=10, tout=5),
        _row(today, "groq", model="openai/gpt-oss-20b", tin=10, tout=5),
        _row(today, "groq", model="openai/gpt-oss-120b", ok=False),
    ])
    _write(tmp_path, old, [_row(old, "groq", model="openai/gpt-oss-20b", tin=100)])

    groq = summary(days=31, data_dir=tmp_path)["providers"]["groq"]
    assert groq["today"] == {
        "requests": 3, "failures": 1, "tokens_in": 20, "tokens_out": 10, "cost_usd": 0.0, "pii_redactions": 0,
    }
    assert groq["last_7_days"] == groq["today"]  # the old row is 10 days back
    month_extra = 1 if old >= today.replace(day=1) else 0
    assert groq["this_month"]["requests"] == 3 + month_extra
    assert groq["models"]["openai/gpt-oss-20b"]["today"]["requests"] == 2
    assert groq["models"]["openai/gpt-oss-120b"]["today"]["failures"] == 1


def test_summary_daily_history_is_zero_filled_and_oldest_first(tmp_path: Path) -> None:
    today = _today()
    _write(tmp_path, today, [_row(today, "gemini")])
    daily = summary(days=7, data_dir=tmp_path)["providers"]["gemini"]["daily"]
    assert len(daily) == 7
    assert daily[-1]["date"] == today.isoformat() and daily[-1]["requests"] == 1
    assert all(d["requests"] == 0 for d in daily[:-1])


def test_summary_reports_latest_rate_limit_headers_with_timestamp(tmp_path: Path) -> None:
    today = _today()
    yesterday = today - timedelta(days=1)
    _write(tmp_path, yesterday, [_row(yesterday, "brave", headers={"x-ratelimit-remaining": "900"})])
    _write(tmp_path, today, [
        _row(today, "brave", headers={"x-ratelimit-remaining": "850"}),
        _row(today, "brave"),  # no headers: must not clear the latest seen
    ])
    seen = summary(days=31, data_dir=tmp_path)["providers"]["brave"]["rate_limit"]
    assert seen["headers"] == {"x-ratelimit-remaining": "850"}
    assert seen["seen_at"] == f"{today.isoformat()}T12:00:00Z"


def test_summary_skips_corrupt_lines_and_handles_empty_folder(tmp_path: Path) -> None:
    assert summary(data_dir=tmp_path)["providers"] == {}
    today = _today()
    _write(tmp_path, today, [_row(today, "groq")])
    with (tmp_path / "usage" / f"{today.isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("{not json\n")
    assert summary(data_dir=tmp_path)["providers"]["groq"]["today"]["requests"] == 1


# --- hooks in agents/core/llm.py --------------------------------------------------------------------


@pytest.fixture
def ledger_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = Settings(_env_file=None, data_dir=tmp_path / "data")
    monkeypatch.setattr(usage_mod, "get_settings", lambda: cfg)
    return cfg.data_dir


def _chat(text: str = "answer") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        _hidden_params={"additional_headers": {
            "llm_provider-x-ratelimit-remaining-requests": "990",
            "set-cookie": "not-kept",
        }},
    )


async def test_complete_logs_failed_primary_then_successful_fallback(ledger_dir, monkeypatch) -> None:
    async def fake(**kwargs):
        if kwargs["model"].startswith("groq/"):
            raise RuntimeError("rate limited")
        return _chat()

    monkeypatch.setattr(litellm, "acompletion", fake)
    llm = LLM(Settings(_env_file=None, data_dir=ledger_dir))
    text = await llm.complete([{"role": "user", "content": "PROMPT-TEXT-SHOULD-NOT-BE-LOGGED"}])
    assert text == "answer"

    rows = _lines(ledger_dir, _today())
    groq = next(r for r in rows if r["provider"] == "groq")
    gemini = next(r for r in rows if r["provider"] == "gemini")
    assert groq["ok"] is False and groq["model"] == "openai/gpt-oss-20b"
    assert gemini["ok"] is True and gemini["model"] == "gemini-3.5-flash"
    assert gemini["tokens_in"] == 10 and gemini["tokens_out"] == 5 and gemini["kind"] == "completion"
    assert gemini["rate_limit"] == {"x-ratelimit-remaining-requests": "990"}
    raw = (ledger_dir / "usage" / f"{_today().isoformat()}.jsonl").read_text(encoding="utf-8")
    assert "PROMPT-TEXT" not in raw and "not-kept" not in raw


async def test_failing_usage_logger_never_breaks_a_model_call(ledger_dir, monkeypatch) -> None:
    async def fake(**kwargs):
        return _chat("still fine")

    def broken(*args, **kwargs):
        raise RuntimeError("ledger exploded")

    monkeypatch.setattr(litellm, "acompletion", fake)
    monkeypatch.setattr(usage_mod, "record", broken)
    llm = LLM(Settings(_env_file=None, data_dir=ledger_dir))
    assert await llm.complete([{"role": "user", "content": "hi"}]) == "still fine"


async def test_embedding_success_and_failure_are_both_logged(ledger_dir, monkeypatch) -> None:
    calls = {"n": 0}

    async def fake(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return SimpleNamespace(data=[{"embedding": [0.1, 0.2]}],
                                   usage=SimpleNamespace(prompt_tokens=3, completion_tokens=0))
        raise RuntimeError("embedding down")

    monkeypatch.setattr(litellm, "aembedding", fake)
    llm = LLM(Settings(_env_file=None, data_dir=ledger_dir))
    assert await llm.embed(["a"]) == [[0.1, 0.2]]
    with pytest.raises(RuntimeError):
        await llm.embed(["b"])
    rows = [r for r in _lines(ledger_dir, _today()) if r["kind"] == "embedding"]
    assert [(r["provider"], r["ok"], r["tokens_in"]) for r in rows] == [("gemini", True, 3), ("gemini", False, 0)]


async def test_stream_failure_before_first_token_is_logged(ledger_dir, monkeypatch) -> None:
    async def fake(**kwargs):
        raise RuntimeError("no stream")

    monkeypatch.setattr(litellm, "acompletion", fake)
    llm = LLM(Settings(_env_file=None, data_dir=ledger_dir))
    with pytest.raises(LLMError):
        async for _ in llm.stream("sys", "user"):
            pass
    rows = _lines(ledger_dir, _today())
    assert rows and all(r["kind"] == "stream" and r["ok"] is False for r in rows)


# --- hooks in tools/search.py -----------------------------------------------------------------------


@pytest.fixture
def search_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Real search code with a temp DATA_DIR (cache and ledger) and fake keys. get_settings is cached, so clear it."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SERPAPI_API_KEY", "serp-test-key")
    monkeypatch.setenv("BRAVE_API_KEY", "brave-test-key")
    get_settings.cache_clear()
    yield tmp_path / "data"
    get_settings.cache_clear()


async def test_serpapi_live_request_is_logged_and_cache_hit_is_not(search_env: Path) -> None:
    body = {"organic_results": [{"link": "https://a.example/x", "title": "A", "position": 1}]}
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(SERP_URL).mock(return_value=httpx.Response(200, json=body))
        assert len(await search_tool.serp_search("ledger query")) == 1
        assert len(await search_tool.serp_search("ledger query")) == 1  # served from disk cache
    assert route.call_count == 1
    rows = _lines(search_env, _today())
    assert len(rows) == 1
    assert rows[0]["provider"] == "serpapi" and rows[0]["kind"] == "search" and rows[0]["ok"] is True


async def test_brave_failure_is_logged_with_rate_limit_headers(search_env: Path) -> None:
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(BRAVE_URL).mock(return_value=httpx.Response(
            400, json={"error": "bad"}, headers={"X-RateLimit-Limit": "1, 2000"}))
        assert await search_tool.brave_search("ledger query") == []
    rows = _lines(search_env, _today())
    assert len(rows) == 1
    assert rows[0]["provider"] == "brave" and rows[0]["ok"] is False
    assert rows[0]["rate_limit"] == {"x-ratelimit-limit": "1, 2000"}


# --- list prices, cost and PII counts (round 14) ----------------------------------------------------


def test_record_stores_cost_scan_and_pii_only_when_given(tmp_path: Path) -> None:
    record("gemini", model="gemini-3.5-flash", kind="completion", cost_usd=0.0123, scan_id="scan-1",
           pii_redactions=2, data_dir=tmp_path)
    record("gemini", model="gemini-3.5-flash", kind="completion", data_dir=tmp_path)
    first, second = _lines(tmp_path, _today())
    assert first["cost_usd"] == 0.0123 and first["scan_id"] == "scan-1" and first["pii_redactions"] == 2
    assert not {"cost_usd", "scan_id", "pii_redactions"} & set(second)


def test_summary_adds_cost_and_pii_per_provider_model_and_totals(tmp_path: Path) -> None:
    today = _today()
    _write(tmp_path, today, [
        {**_row(today, "groq", model="openai/gpt-oss-20b"), "cost_usd": 0.5, "pii_redactions": 1},
        {**_row(today, "groq", model="openai/gpt-oss-20b"), "cost_usd": 0.25},
        {**_row(today, "gemini", model="gemini-3.5-flash"), "cost_usd": 1.0, "pii_redactions": 3},
    ])
    out = summary(data_dir=tmp_path)
    groq = out["providers"]["groq"]
    assert groq["today"]["cost_usd"] == 0.75 and groq["today"]["pii_redactions"] == 1
    assert groq["models"]["openai/gpt-oss-20b"]["today"]["cost_usd"] == 0.75
    assert out["providers"]["gemini"]["this_month"]["pii_redactions"] == 3
    assert out["totals"]["today"]["cost_usd"] == 1.75
    assert out["totals"]["today"]["pii_redactions"] == 4
    assert out["totals"]["last_7_days"]["requests"] == 3


def test_model_price_uses_the_shipped_price_file() -> None:
    # 1M input and 1M output tokens at gemini-3.5-flash list price: $1.50 in, $9.00 out.
    assert model_price("gemini/gemini-3.5-flash", 1_000_000, 1_000_000) == pytest.approx(10.5)
    assert model_price("groq/openai/gpt-oss-20b", 2_000_000, 0) == pytest.approx(0.15)


def test_model_price_falls_back_to_litellm_model_cost(tmp_path: Path, monkeypatch) -> None:
    # A model that is not in the file but is in litellm.model_cost.
    monkeypatch.setattr(litellm, "model_cost", {
        "groq/openai/gpt-oss-safeguard-20b": {"input_cost_per_token": 1e-6, "output_cost_per_token": 2e-6},
    })
    empty = tmp_path / "prices.json"
    empty.write_text('{"models": {}}', encoding="utf-8")
    assert usage_mod.model_rates("groq/openai/gpt-oss-safeguard-20b", prices_path=empty) == pytest.approx((1.0, 2.0))
    assert usage_mod.model_price("groq/openai/gpt-oss-safeguard-20b", 1_000_000, 1_000_000) == pytest.approx(3.0)


def test_model_price_free_openrouter_models_are_zero_and_unknown_is_none(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(litellm, "model_cost", {})
    empty = tmp_path / "prices.json"
    empty.write_text('{"models": {}}', encoding="utf-8")
    assert usage_mod.model_rates("openrouter/acme/model-x:free", prices_path=empty) == (0.0, 0.0)
    assert usage_mod.model_rates("openrouter/acme/model-x", prices_path=empty) is None
    assert usage_mod.model_rates("nobody/unknown-model", prices_path=empty) is None
    assert usage_mod.model_price("nobody/unknown-model", 10, 10) is None


def test_scan_cost_sums_one_scan_and_counts_unpriced_calls(tmp_path: Path) -> None:
    today = _today()
    _write(tmp_path, today, [
        {**_row(today, "groq", model="openai/gpt-oss-20b", tin=100, tout=10), "cost_usd": 0.5,
         "scan_id": "scan-A", "pii_redactions": 2},
        {**_row(today, "gemini", model="gemini-3.5-flash", tin=50, tout=5, ok=False), "cost_usd": 0.25,
         "scan_id": "scan-A"},
        {**_row(today, "groq", model="openai/gpt-oss-20b", tin=7, tout=3), "scan_id": "scan-A"},  # unpriced
        {**_row(today, "groq", model="openai/gpt-oss-20b", tin=1000, tout=1000), "cost_usd": 9.0,
         "scan_id": "scan-B"},
    ])
    out = scan_cost("scan-A", data_dir=tmp_path, usd_inr_rate=80.0)
    assert out["scan_id"] == "scan-A"
    assert out["calls"] == 3 and out["failures"] == 1
    assert out["tokens_in"] == 157 and out["tokens_out"] == 18
    assert out["cost_usd"] == 0.75 and out["cost_inr"] == 60.0
    assert out["pii_redactions"] == 2
    assert out["priced_calls"] == 2 and out["unpriced_calls"] == 1
    groq = next(m for m in out["by_model"] if m["provider"] == "groq")
    assert groq["calls"] == 2 and groq["cost_usd"] == 0.5 and groq["tokens_in"] == 107
    assert scan_cost("no-such-scan", data_dir=tmp_path)["calls"] == 0
