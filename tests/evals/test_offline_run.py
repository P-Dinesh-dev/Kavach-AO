import json
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

import evals.run as run_mod
from agents.core import Finding
from evals.dataset import DATASET_PATH, load

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


async def test_offline_run_end_to_end_writes_json_and_markdown(tmp_path):
    result = await run_mod.run_eval(("chameleon",), offline=True, results_dir=tmp_path, now=NOW)

    assert result["json_path"].parent == tmp_path and result["json_path"].suffix == ".json"
    assert result["md_path"].suffix == ".md" and result["md_path"].exists()
    assert result["langfuse"] is False  # offline runs never upload

    report = json.loads(result["json_path"].read_text(encoding="utf-8"))
    assert report["mode"] == "offline"
    assert report["run_id"] == "20261209T120000Z"

    items = load(DATASET_PATH)
    positives = sum(i.label == "compromised" for i in items)
    m = report["agents"]["chameleon"]["metrics"]
    assert m["n"] == len(items)
    # Canned outputs: every compromised item is detected except NDMC (canned retry_later); clean items are clean.
    assert m["unknown"] == 1
    assert m["unknown_rate"] == pytest.approx(1 / len(items))
    assert m["tp"] == positives - 1
    assert m["fp"] == 0 and m["fn"] == 0
    assert m["precision"] == pytest.approx(1.0)
    assert m["recall"] == pytest.approx(1.0)
    assert m["recall_incl_unknown"] == pytest.approx((positives - 1) / positives)
    assert m["false_alarm_rate"] == pytest.approx(0.0)
    assert set(m["per_kind_recall"]) == {"cloaking", "injected_spam"}

    rows = {r["id"]: r for r in report["agents"]["chameleon"]["items"]}
    assert rows["ndmc-fake-app-store-2026-12-06"]["prediction"] == "unknown"
    assert rows["lab-soft404-kls-admin"]["prediction"] == "clean"

    md = result["md_path"].read_text(encoding="utf-8")
    assert "Offline run" in md
    assert "| Agent | N | Precision |" in md


async def test_offline_limit_takes_first_n_items(tmp_path):
    result = await run_mod.run_eval(("chameleon",), offline=True, limit=3, results_dir=tmp_path, now=NOW)
    report = result["report"]
    assert report["dataset_items"] == 3
    assert report["agents"]["chameleon"]["metrics"]["n"] == 3


async def test_stale_labels_are_flagged_when_checks_are_old(tmp_path):
    later = datetime(2027, 3, 1, tzinfo=UTC)
    result = await run_mod.run_eval(("chameleon",), offline=True, results_dir=tmp_path, now=later)
    stale = result["report"]["stale_labels"]
    assert "odisha-banpur-2026-12-06" in stale
    assert "lab-home-cloaking" in stale  # lab items are checked on 2026-12-09 too


async def test_results_never_overwrite_an_earlier_run(tmp_path):
    first = await run_mod.run_eval(("chameleon",), offline=True, limit=1, results_dir=tmp_path, now=NOW)
    second = await run_mod.run_eval(("chameleon",), offline=True, limit=1, results_dir=tmp_path, now=NOW)
    assert first["json_path"] != second["json_path"]
    assert second["json_path"].exists() and first["json_path"].exists()


async def test_live_path_calls_agent_through_run_with_limits(tmp_path, monkeypatch):
    seen_targets: list[str] = []
    built: list[object] = []

    class FakeAgent:
        name = "fake"

        def __init__(self, ctx):
            built.append(ctx)

        async def scan(self, target, emit):
            seen_targets.append(target)
            return [Finding(agent=self.name, kind="clean", severity=0, summary="ok", url=target)]

    langfuse_calls: list[int] = []
    monkeypatch.setattr(run_mod, "load_agent_class", lambda name: FakeAgent)
    monkeypatch.setattr(run_mod, "AgentContext", lambda: "ctx")
    monkeypatch.setattr(run_mod, "sync_langfuse", lambda report, items: langfuse_calls.append(len(items)) or False)

    result = await run_mod.run_eval(("fake",), limit=4, time_limit_s=5, results_dir=tmp_path, now=NOW)

    assert len(seen_targets) == 4 and len(built) == 4 and built[0] == "ctx"
    assert result["report"]["mode"] == "live"
    assert langfuse_calls == [4]
    rows = result["report"]["agents"]["fake"]["items"]
    assert {r["prediction"] for r in rows} == {"clean"}


async def test_live_agent_that_raises_is_scored_as_unknown_not_clean(tmp_path, monkeypatch):
    class Broken:
        name = "broken"

        def __init__(self, ctx):
            pass

        async def scan(self, target, emit):
            raise RuntimeError("boom")

    monkeypatch.setattr(run_mod, "load_agent_class", lambda name: Broken)
    monkeypatch.setattr(run_mod, "AgentContext", lambda: None)
    monkeypatch.setattr(run_mod, "sync_langfuse", lambda report, items: False)

    result = await run_mod.run_eval(("broken",), limit=3, time_limit_s=5, results_dir=tmp_path, now=NOW)
    m = result["report"]["agents"]["broken"]["metrics"]
    assert m["unknown"] == 3
    assert m["fp"] == 0 and m["tn"] == 0


def test_missing_agent_module_is_an_import_error():
    with pytest.raises(ImportError):
        run_mod.load_agent_class("no_such_agent")


def test_main_returns_2_for_missing_agent_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(run_mod, "get_settings", lambda: SimpleNamespace(agent_time_limit_s=5))
    monkeypatch.setattr(run_mod, "RESULTS_DIR", tmp_path / "results")
    assert run_mod.main(["--agent", "no_such_agent", "--limit", "1"]) == 2
    assert not (tmp_path / "results").exists()


def test_sync_langfuse_without_keys_returns_false(monkeypatch):
    monkeypatch.setattr(
        run_mod,
        "get_settings",
        lambda: SimpleNamespace(langfuse_public_key="", langfuse_secret_key="", langfuse_host="https://x.invalid"),
    )
    assert run_mod.sync_langfuse({"agents": {}}, []) is False


def test_sync_langfuse_never_raises_when_sdk_is_missing(monkeypatch):
    monkeypatch.setattr(
        run_mod,
        "get_settings",
        lambda: SimpleNamespace(langfuse_public_key="pk", langfuse_secret_key="sk", langfuse_host="https://x.invalid"),
    )
    monkeypatch.setitem(sys.modules, "langfuse", None)  # makes `import langfuse` raise ImportError
    assert run_mod.sync_langfuse({"agents": {}}, []) is False
