"""Distillation step 2: train the TF-IDF + logistic regression spam classifier.

    python -m agents.classifier.train                 # trains on the seed set, writes data/models/kavach_clf.joblib
    python -m agents.classifier.train --out some.joblib --val-fraction 0.25

The seed set is synthetic (agents/classifier/seed_data.jsonl). Labels produced by `llm_label` can be
appended to the same JSONL format with --data.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

SEED_PATH = Path(__file__).with_name("seed_data.jsonl")
POSITIVE = "spam"
LABELS = ("spam", "clean")


def default_model_path() -> Path:
    from agents.core import get_settings

    return get_settings().data_dir / "models" / "kavach_clf.joblib"


def load_rows(*paths: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("label") not in LABELS or not str(row.get("text", "")).strip():
                raise ValueError(f"{path}:{number}: needs non-empty 'text' and label in {LABELS}")
            rows.append(row)
    return rows


def build_pipeline() -> Any:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    features = make_union(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, lowercase=True),
        TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True),
    )
    return make_pipeline(features, LogisticRegression(max_iter=1000, class_weight="balanced"))


def train(rows: list[dict[str, Any]], *, val_fraction: float = 0.25, seed: int = 42) -> tuple[Any, dict[str, Any]]:
    """Hold out a stratified validation split for metrics, then fit the shipped model on all rows."""
    from sklearn.metrics import accuracy_score, precision_score, recall_score
    from sklearn.model_selection import train_test_split

    texts = [str(r["text"]) for r in rows]
    labels = [str(r["label"]) for r in rows]
    x_train, x_val, y_train, y_val = train_test_split(
        texts, labels, test_size=val_fraction, stratify=labels, random_state=seed
    )
    held_out = build_pipeline().fit(x_train, y_train)
    predicted = held_out.predict(x_val)
    metrics = {
        "n_train": len(x_train),
        "n_val": len(x_val),
        "precision_spam": round(float(precision_score(y_val, predicted, pos_label=POSITIVE, zero_division=0)), 3),
        "recall_spam": round(float(recall_score(y_val, predicted, pos_label=POSITIVE, zero_division=0)), 3),
        "accuracy": round(float(accuracy_score(y_val, predicted)), 3),
    }
    shipped = build_pipeline().fit(texts, labels)
    return shipped, metrics


def save(model: Any, path: Path) -> Path:
    import joblib

    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agents.classifier.train")
    parser.add_argument("--data", type=Path, action="append", help="extra JSONL rows (repeatable)")
    parser.add_argument("--out", type=Path, default=None, help="model path (default: data_dir/models)")
    parser.add_argument("--val-fraction", type=float, default=0.25)
    args = parser.parse_args(argv)

    rows = load_rows(SEED_PATH, *(args.data or []))
    model, metrics = train(rows, val_fraction=args.val_fraction)
    out = save(model, args.out or default_model_path())
    print(f"rows: {len(rows)} (seed + extra)")
    print(
        f"validation (held out, {metrics['n_val']} rows): precision(spam)={metrics['precision_spam']} "
        f"recall(spam)={metrics['recall_spam']} accuracy={metrics['accuracy']}"
    )
    print(f"saved model to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
