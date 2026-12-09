"""Load and validate the labelled eval dataset (`evals/dataset.jsonl`)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal, get_args

Label = Literal["compromised", "clean"]
Kind = Literal["cloaking", "injected_spam", "indexed_spam", "redirect_hijack", "suspicious_subdomain"]

LABELS: frozenset[str] = frozenset(get_args(Label))
# Finding kinds that count as a confirmed compromise when an agent reports them.
CONFIRMING_KINDS: frozenset[str] = frozenset(get_args(Kind))
REQUIRED_FIELDS: tuple[str, ...] = ("id", "url", "domain", "label", "kind", "source", "checked", "notes")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

DATASET_PATH = Path(__file__).resolve().parent / "dataset.jsonl"


@dataclass(frozen=True)
class Item:
    id: str
    url: str
    domain: str
    label: str
    kind: str | None
    source: str
    checked: str
    notes: str


def validate_record(rec: Any, line_no: int = 0) -> list[str]:
    """Return a list of human-readable problems with one parsed record (empty list = valid)."""
    where = f"line {line_no}"
    if not isinstance(rec, dict):
        return [f"{where}: record is not a JSON object"]
    errors: list[str] = []
    missing = [f for f in REQUIRED_FIELDS if f not in rec]
    extra = sorted(set(rec) - set(REQUIRED_FIELDS))
    if missing:
        errors.append(f"{where}: missing fields {missing}")
    if extra:
        errors.append(f"{where}: unknown fields {extra}")
    if missing:
        return errors

    for field in ("id", "url", "domain", "source", "notes"):
        if not isinstance(rec[field], str) or not rec[field].strip():
            errors.append(f"{where}: '{field}' must be a non-empty string")
    if isinstance(rec["url"], str) and not rec["url"].startswith(("http://", "https://")):
        errors.append(f"{where}: 'url' must start with http:// or https://")

    label = rec["label"]
    kind = rec["kind"]
    if label not in LABELS:
        errors.append(f"{where}: label {label!r} not in {sorted(LABELS)}")
    elif label == "compromised":
        if kind not in CONFIRMING_KINDS:
            errors.append(f"{where}: compromised item needs kind in {sorted(CONFIRMING_KINDS)}, got {kind!r}")
    elif kind is not None:
        errors.append(f"{where}: clean item must have kind null, got {kind!r}")

    checked = rec["checked"]
    if not isinstance(checked, str) or not DATE_RE.match(checked):
        errors.append(f"{where}: 'checked' must be YYYY-MM-DD, got {checked!r}")
    else:
        try:
            date.fromisoformat(checked)
        except ValueError:
            errors.append(f"{where}: 'checked' is not a real date: {checked!r}")
    return errors


def load(path: Path = DATASET_PATH) -> list[Item]:
    """Parse and validate the whole dataset. Raises ValueError listing every problem found."""
    errors: list[str] = []
    records: list[tuple[int, dict]] = []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError as e:
            errors.append(f"line {line_no}: invalid JSON ({e.msg})")
            continue
        errors.extend(validate_record(rec, line_no))
        if isinstance(rec, dict):
            records.append((line_no, rec))

    seen: set[str] = set()
    for line_no, rec in records:
        item_id = rec.get("id")
        if isinstance(item_id, str):
            if item_id in seen:
                errors.append(f"line {line_no}: duplicate id {item_id!r}")
            seen.add(item_id)
    if errors:
        raise ValueError("invalid dataset:\n" + "\n".join(errors))
    return [Item(**{f: rec[f] for f in REQUIRED_FIELDS}) for _, rec in records]
