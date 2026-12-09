"""Scoring for eval runs. Pure functions, no I/O.

Three outcomes per item:
  * compromised / clean: the agent reached a verdict.
  * unknown: no verdict (retry_later, timeout, no usable finding). Unknown is never clean.

Precision and recall are computed over decided items only. `recall_incl_unknown` counts
undecided compromised items as misses, so a flaky agent cannot look good by abstaining.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from evals.dataset import CONFIRMING_KINDS

Prediction = Literal["compromised", "clean", "unknown"]


def predict(kinds: Iterable[str]) -> Prediction:
    """Map one agent's finding kinds to a predicted label.

    - any confirming kind            -> compromised
    - otherwise any retry_later      -> unknown (retry_later is never clean)
    - otherwise any clean            -> clean
    - otherwise (nothing usable)     -> unknown
    """
    kinds = list(kinds)
    if any(k in CONFIRMING_KINDS for k in kinds):
        return "compromised"
    if "retry_later" in kinds:
        return "unknown"
    if "clean" in kinds:
        return "clean"
    return "unknown"


@dataclass(frozen=True)
class Outcome:
    item_id: str
    label: str  # "compromised" | "clean" (ground truth)
    kind: str | None
    prediction: Prediction


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _f1(p: float | None, r: float | None) -> float | None:
    if p is None or r is None or p + r == 0:
        return None
    return 2 * p * r / (p + r)


def score(outcomes: Sequence[Outcome]) -> dict:
    """Aggregate metrics for one agent over a list of outcomes."""
    tp = fp = fn = tn = 0
    unknown_pos = unknown_neg = 0
    for o in outcomes:
        pos = o.label == "compromised"
        if o.prediction == "unknown":
            if pos:
                unknown_pos += 1
            else:
                unknown_neg += 1
        elif pos and o.prediction == "compromised":
            tp += 1
        elif pos:
            fn += 1
        elif o.prediction == "compromised":
            fp += 1
        else:
            tn += 1

    total = len(outcomes)
    unknown = unknown_pos + unknown_neg
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    return {
        "n": total,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "unknown": unknown,
        "precision": precision,
        "recall": recall,
        "recall_incl_unknown": _ratio(tp, tp + fn + unknown_pos),
        "f1": _f1(precision, recall),
        "false_alarm_rate": _ratio(fp, fp + tn),
        "unknown_rate": _ratio(unknown, total),
        "per_kind_recall": per_kind_recall(outcomes),
    }


def per_kind_recall(outcomes: Sequence[Outcome]) -> dict[str, dict]:
    """Recall for each ground-truth kind of compromised item.

    `detected` = predicted compromised (any confirming finding), regardless of which kind the agent named.
    """
    seen: Counter[str] = Counter()
    detected: Counter[str] = Counter()
    missed: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    for o in outcomes:
        if o.label != "compromised" or not o.kind:
            continue
        seen[o.kind] += 1
        if o.prediction == "compromised":
            detected[o.kind] += 1
        elif o.prediction == "clean":
            missed[o.kind] += 1
        else:
            unknown[o.kind] += 1
    return {
        kind: {
            "n": seen[kind],
            "detected": detected[kind],
            "missed": missed[kind],
            "unknown": unknown[kind],
            "recall": _ratio(detected[kind], detected[kind] + missed[kind]),
            "recall_incl_unknown": _ratio(detected[kind], seen[kind]),
        }
        for kind in sorted(seen)
    }


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def markdown_table(by_agent: dict[str, dict]) -> str:
    """Summary table plus per-kind recall, for the results markdown file."""
    lines = [
        "| Agent | N | Precision | Recall | Recall (unknown = miss) | F1 | False-alarm rate | Unknown rate | TP | FP | FN | TN | Unknown |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for agent, m in by_agent.items():
        lines.append(
            f"| {agent} | {m['n']} | {_fmt(m['precision'])} | {_fmt(m['recall'])} | "
            f"{_fmt(m['recall_incl_unknown'])} | {_fmt(m['f1'])} | {_fmt(m['false_alarm_rate'])} | "
            f"{_fmt(m['unknown_rate'])} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} | {m['unknown']} |"
        )
    lines += ["", "| Agent | Kind | Items | Detected | Missed | Unknown | Recall |", "|---|---|---|---|---|---|---|"]
    for agent, m in by_agent.items():
        for kind, k in m["per_kind_recall"].items():
            lines.append(
                f"| {agent} | {kind} | {k['n']} | {k['detected']} | {k['missed']} | {k['unknown']} | {_fmt(k['recall'])} |"
            )
    return "\n".join(lines) + "\n"
