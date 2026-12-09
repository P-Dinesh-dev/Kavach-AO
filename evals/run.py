"""Run Kavach agents against the labelled dataset and score them.

    python -m evals.run [--agent chameleon] [--limit N] [--offline]

Live mode runs the real agents through `agents.core.run_with_limits` (needs model keys and network).
`--offline` replays canned findings so CI can check the plumbing with no network or keys.
Offline numbers are a plumbing check, not an accuracy measure.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agents.core import Finding, get_settings, null_emitter, run_with_limits
from agents.core.base import AgentContext
from evals.dataset import DATASET_PATH, Item, load
from evals.metrics import Outcome, markdown_table, predict, score

RESULTS_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_AGENTS: tuple[str, ...] = ("chameleon",)
LANGFUSE_DATASET = "kavach-eval"
STALE_AFTER_DAYS = 30
OFFLINE_TIME_LIMIT_S = 10.0
# Offline plumbing check: items whose canned output is not the label-derived default.
# The NDMC portal was unreachable when last checked, so its canned output is retry_later.
OFFLINE_OVERRIDES: dict[str, list[str]] = {"ndmc-fake-app-store-2026-12-06": ["retry_later"]}

log = logging.getLogger("kavach.evals")


class CannedAgent:
    """Stands in for a live agent in --offline runs. Returns findings derived from the label."""

    def __init__(self, name: str, item: Item) -> None:
        self.name = name
        self._item = item

    async def scan(self, target: str, emit: Any) -> list[Finding]:
        kinds = OFFLINE_OVERRIDES.get(self._item.id) or canned_kinds(self._item)
        return [
            Finding(
                agent=self.name,
                kind=k,
                severity=0 if k in ("clean", "retry_later") else 80,
                summary=f"canned {k} for {self._item.id}",
                url=target,
            )
            for k in kinds
        ]


def canned_kinds(item: Item) -> list[str]:
    if item.label == "compromised":
        return [str(item.kind)]
    return ["clean"]


def load_agent_class(name: str) -> type:
    """Import `agents.<name>.agent` and return `<Name>Agent`. Lazy, so missing agents fail only when asked for."""
    module = importlib.import_module(f"agents.{name}.agent")
    class_name = "".join(part.capitalize() for part in name.split("_")) + "Agent"
    return getattr(module, class_name)


async def _run_items(agent_name: str, items: Sequence[Item], *, offline: bool, time_limit_s: float) -> list[dict]:
    agent_cls = None if offline else load_agent_class(agent_name)
    rows: list[dict] = []
    for item in items:
        agent = CannedAgent(agent_name, item) if agent_cls is None else agent_cls(AgentContext())
        emit = null_emitter(agent=agent_name, scan_id=f"eval-{item.id}")
        findings = await run_with_limits(agent, item.url, emit, time_limit_s)
        kinds = [f.kind for f in findings]
        rows.append(
            {
                "id": item.id,
                "url": item.url,
                "label": item.label,
                "kind": item.kind,
                "prediction": predict(kinds),
                "finding_kinds": kinds,
            }
        )
    return rows


def stale_labels(items: Sequence[Item], today: date, max_age_days: int = STALE_AFTER_DAYS) -> list[str]:
    """Ids whose ground truth was checked more than `max_age_days` ago. Re-check these before trusting a score."""
    cutoff = today - timedelta(days=max_age_days)
    return [i.id for i in items if date.fromisoformat(i.checked) < cutoff]


def _unique_base(results_dir: Path, run_id: str) -> Path:
    base = results_dir / run_id
    n = 2
    while base.with_suffix(".json").exists() or base.with_suffix(".md").exists():
        base = results_dir / f"{run_id}-{n}"
        n += 1
    return base


def render_markdown(report: dict) -> str:
    lines = [f"# Kavach eval run {report['run_id']} ({report['mode']})", ""]
    lines.append(f"Dataset: {report['dataset_items']} items from `{report['dataset']}`.")
    if report["mode"] == "offline":
        lines.append("Offline run: canned outputs. This checks the plumbing only, not accuracy.")
    lines.append("Live labels go stale. Re-check items before trusting a score.")
    if report["stale_labels"]:
        lines.append(f"Stale labels (checked more than {STALE_AFTER_DAYS} days ago): {', '.join(report['stale_labels'])}")
    lines.append("")
    metrics = {name: a["metrics"] for name, a in report["agents"].items()}
    lines.append(markdown_table(metrics))
    lines += ["", "| Agent | Item | Label | Kind | Prediction | Finding kinds |", "|---|---|---|---|---|---|"]
    for name, a in report["agents"].items():
        for row in a["items"]:
            kinds = ", ".join(row["finding_kinds"]) or "none"
            lines.append(
                f"| {name} | {row['id']} | {row['label']} | {row['kind'] or '-'} | {row['prediction']} | {kinds} |"
            )
    return "\n".join(lines) + "\n"


def write_results(report: dict, results_dir: Path) -> tuple[Path, Path]:
    results_dir.mkdir(parents=True, exist_ok=True)
    base = _unique_base(results_dir, report["run_id"])
    json_path = base.with_suffix(".json")
    md_path = base.with_suffix(".md")
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


def sync_langfuse(report: dict, items: Sequence[Item]) -> bool:
    """Best effort: upload the dataset and log one trace per item. Returns True if it ran. Never raises."""
    try:
        s = get_settings()
        if not (s.langfuse_public_key and s.langfuse_secret_key):
            return False
        from langfuse import Langfuse

        client = Langfuse(public_key=s.langfuse_public_key, secret_key=s.langfuse_secret_key, host=s.langfuse_host)
        try:
            client.create_dataset(name=LANGFUSE_DATASET)
        except Exception:  # noqa: BLE001 - usually "already exists"
            log.info("langfuse dataset %s not created (probably exists)", LANGFUSE_DATASET)
        for item in items:
            try:
                client.create_dataset_item(
                    dataset_name=LANGFUSE_DATASET,
                    id=f"{LANGFUSE_DATASET}:{item.id}",
                    input={"url": item.url, "domain": item.domain},
                    expected_output={"label": item.label, "kind": item.kind},
                    metadata={"source": item.source, "checked": item.checked},
                )
            except Exception as e:  # noqa: BLE001
                log.warning("langfuse dataset item %s failed: %r", item.id, e)
        for agent, data in report["agents"].items():
            for row in data["items"]:
                try:
                    with client.start_as_current_span(
                        name=f"kavach-eval/{agent}/{row['id']}", input={"url": row["url"]}
                    ) as span:
                        span.update(output={"prediction": row["prediction"], "finding_kinds": row["finding_kinds"]})
                        span.score_trace(name="correct", value=float(row["prediction"] == row["label"]))
                except Exception as e:  # noqa: BLE001
                    log.warning("langfuse trace for %s/%s failed: %r", agent, row["id"], e)
            f1 = data["metrics"]["f1"]
            if f1 is not None:
                try:
                    with client.start_as_current_span(name=f"kavach-eval/{agent}/summary") as span:
                        span.score_trace(name="f1", value=float(f1))
                except Exception as e:  # noqa: BLE001
                    log.warning("langfuse summary for %s failed: %r", agent, e)
        client.flush()
        return True
    except Exception as e:  # noqa: BLE001 - tracing must never fail the eval run
        log.warning("langfuse sync skipped: %r", e)
        return False


async def run_eval(
    agents: Sequence[str] = DEFAULT_AGENTS,
    *,
    limit: int | None = None,
    offline: bool = False,
    dataset: Path = DATASET_PATH,
    results_dir: Path = RESULTS_DIR,
    time_limit_s: float | None = None,
    now: datetime | None = None,
) -> dict:
    """Run each agent over the dataset, score it, write results. Returns the report and file paths."""
    now = now or datetime.now(UTC)
    all_items = load(dataset)
    items = all_items[:limit] if limit is not None else all_items
    if time_limit_s is None:
        time_limit_s = OFFLINE_TIME_LIMIT_S if offline else float(get_settings().agent_time_limit_s)

    agent_rows: dict[str, list[dict]] = {}
    agent_metrics: dict[str, dict] = {}
    for name in agents:
        rows = await _run_items(name, items, offline=offline, time_limit_s=time_limit_s)
        outcomes = [Outcome(r["id"], r["label"], r["kind"], r["prediction"]) for r in rows]
        agent_rows[name] = rows
        agent_metrics[name] = score(outcomes)

    report = {
        "run_id": now.strftime("%Y%m%dT%H%M%SZ"),
        "created": now.isoformat(),
        "mode": "offline" if offline else "live",
        "dataset": str(dataset),
        "dataset_items": len(items),
        "limit": limit,
        "stale_labels": stale_labels(all_items, now.date()),
        "agents": {name: {"metrics": agent_metrics[name], "items": agent_rows[name]} for name in agents},
    }
    json_path, md_path = write_results(report, results_dir)
    langfuse_ran = False if offline else sync_langfuse(report, items)
    return {"report": report, "json_path": json_path, "md_path": md_path, "langfuse": langfuse_ran}


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m evals.run", description="Score Kavach agents on the labelled dataset.")
    p.add_argument("--agent", action="append", help="agent name; repeat or comma-separate (default: chameleon)")
    p.add_argument("--limit", type=int, default=None, help="only the first N dataset items")
    p.add_argument("--offline", action="store_true", help="canned agent outputs; no network or model keys")
    p.add_argument("--dataset", type=Path, default=DATASET_PATH, help="JSONL dataset path")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    raw_agents = args.agent or [",".join(DEFAULT_AGENTS)]
    names = tuple(n.strip() for raw in raw_agents for n in raw.split(",") if n.strip())
    try:
        result = asyncio.run(
            run_eval(names, limit=args.limit, offline=args.offline, dataset=args.dataset)
        )
    except ValueError as e:  # invalid dataset
        print(e, file=sys.stderr)
        return 2
    except (ImportError, AttributeError) as e:
        print(f"agent unavailable: {e}", file=sys.stderr)
        return 2
    print(render_markdown(result["report"]))
    print(f"JSON: {result['json_path']}")
    print(f"Markdown: {result['md_path']}")
    if not args.offline:
        print(f"Langfuse: {'uploaded' if result['langfuse'] else 'skipped (no keys or upload failed)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
