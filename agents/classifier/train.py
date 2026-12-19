"""Train the distilled spam classifier.

    python -m agents.classifier.train                                   # seed set -> data_dir/models/kavach_clf.joblib
    python -m agents.classifier.train --data data/classifier/synthetic_train.jsonl
    python -m agents.classifier.train --data data/classifier/real_pages.jsonl --out some.joblib

Model: text is normalised (`features.model_texts`: NFKC, zero-width removed, plus a leet/homoglyph-folded
view). Features are the union of TF-IDF char_wb 2-5 grams (script-agnostic, catches obfuscation) and TF-IDF
word 1-2 grams. The classifier is LogisticRegression(class_weight="balanced") with C chosen by 3-fold CV,
wrapped in CalibratedClassifierCV(cv=5, method="sigmoid") so that p_spam is a probability.

The saved artifact is a dict: {"pipeline": Pipeline, "threshold": float, "metadata": {...}}.
`agents.classifier.predict` also accepts a bare pipeline (older files).

Evaluation with grouped splits lives in `agents.classifier.evaluate`. `train()` here is the quick
stratified hold-out used by the CLI; it does not guard against site leakage.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents.classifier.features import detect_script, model_texts

SEED_PATH = Path(__file__).with_name("seed_data.jsonl")
POSITIVE = "spam"
LABELS = ("spam", "clean")
ARTIFACT_VERSION = "phase2-1"
DEFAULT_THRESHOLD = 0.5
PRECISION_TARGET = 0.90
# Words: letters and digits plus whole Devanagari (U+0900-097F) and Telugu (U+0C00-0C7F) blocks. Python's \w does not
# match Indic vowel signs (matras), so the default pattern cut "परीक्षा" into "पर", "क", "ष" and the model learned
# single letters instead of Hindi and Telugu words (found 19 Dec 2026: a clean Hindi exam notice scored as spam).
WORD_TOKEN = r"(?u)[\w\u0900-\u097F\u0C00-\u0C7F]+"
C_GRID: tuple[float, ...] = (0.5, 2.0, 8.0)
DEFAULT_C = 2.0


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
            # seed_data.jsonl is synthetic (see its README); other files should carry their own "source".
            row.setdefault("source", "synthetic" if path == SEED_PATH else "unknown")
            rows.append(row)
    return rows


def build_pipeline(C: float = DEFAULT_C, cv: int = 5) -> Any:  # noqa: N803 - sklearn's own parameter name
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline
    from sklearn.preprocessing import FunctionTransformer

    features = FeatureUnion(
        [
            (
                "char",
                TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, lowercase=False),
            ),
            (
                "word",
                TfidfVectorizer(
                    analyzer="word", ngram_range=(1, 2), sublinear_tf=True, token_pattern=WORD_TOKEN
                ),
            ),
        ]
    )
    base = LogisticRegression(C=C, class_weight="balanced", max_iter=2000)
    return Pipeline(
        [
            ("normalise", FunctionTransformer(model_texts)),
            ("features", features),
            ("clf", CalibratedClassifierCV(base, cv=cv, method="sigmoid")),
        ]
    )


def _min_class_count(labels: list[str]) -> int:
    counts = Counter(labels)
    if set(counts) != set(LABELS):
        raise ValueError(f"training needs both labels {LABELS}, got {sorted(counts)}")
    return min(counts.values())


def tune_c(texts: list[str], labels: list[str], *, seed: int = 42) -> float:
    """Pick the logistic regression C by 3-fold CV on the training rows (log loss)."""
    from sklearn.model_selection import GridSearchCV, StratifiedKFold

    folds = min(3, _min_class_count(labels))
    if folds < 2:
        return DEFAULT_C
    search = GridSearchCV(
        build_pipeline(cv=min(5, folds)),
        {"clf__estimator__C": list(C_GRID)},
        scoring="neg_log_loss",
        cv=StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed),
    )
    search.fit(texts, labels)
    return float(search.best_params_["clf__estimator__C"])


def choose_threshold(
    y_true: list[str], p_spam: Any, *, min_precision: float = PRECISION_TARGET
) -> dict[str, Any]:
    """Lowest-recall-cost threshold that keeps precision(spam) >= min_precision, maximising recall.

    Ties in recall go to the higher threshold (fewer false positives). When no threshold reaches the target,
    returns DEFAULT_THRESHOLD with target_met=False so the caller can report it, not hide it."""
    from sklearn.metrics import precision_recall_curve

    y = [1 if label == POSITIVE else 0 for label in y_true]
    if sum(y) == 0 or len(y) == 0:
        return {"threshold": DEFAULT_THRESHOLD, "target_met": False, "precision": None, "recall": None}
    precision, recall, thresholds = precision_recall_curve(y, list(p_spam))
    best: int | None = None
    for i, threshold in enumerate(thresholds):
        if precision[i] >= min_precision and (
            best is None
            or recall[i] > recall[best]
            or (recall[i] == recall[best] and threshold > thresholds[best])
        ):
            best = i
    if best is None:
        return {"threshold": DEFAULT_THRESHOLD, "target_met": False, "precision": None, "recall": None}
    return {
        "threshold": float(thresholds[best]),
        "target_met": True,
        "precision": round(float(precision[best]), 4),
        "recall": round(float(recall[best]), 4),
    }


def _feature_counts(pipeline: Any) -> dict[str, int]:
    names = list(pipeline.named_steps["features"].get_feature_names_out())
    return {
        "char_wb_2_5": sum(1 for n in names if n.startswith("char__")),
        "word_1_2": sum(1 for n in names if n.startswith("word__")),
    }


def fit_artifact(
    rows: list[dict[str, Any]], *, tune: bool = True, seed: int = 42, threshold: float = DEFAULT_THRESHOLD
) -> dict[str, Any]:
    """Fit the pipeline on `rows` and wrap it with its threshold and metadata."""
    texts = [str(r["text"]) for r in rows]
    labels = [str(r["label"]) for r in rows]
    cv = min(5, _min_class_count(labels))
    if cv < 2:
        raise ValueError("calibration needs at least 2 rows per label")
    C = tune_c(texts, labels, seed=seed) if tune else DEFAULT_C  # noqa: N806
    pipeline = build_pipeline(C=C, cv=cv).fit(texts, labels)
    metadata = {
        "version": ARTIFACT_VERSION,
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "n_rows": len(rows),
        "n_per_label": dict(Counter(labels)),
        "n_per_language": _language_tally(texts),
        "sources": dict(Counter(str(r.get("source", "unknown")) for r in rows)),
        "feature_counts": _feature_counts(pipeline),
        "C": C,
        "calibration_cv": cv,
        "threshold": threshold,
        "precision_target": PRECISION_TARGET,
    }
    return {"pipeline": pipeline, "threshold": threshold, "metadata": metadata}


def _language_tally(texts: list[str]) -> dict[str, int]:
    tally: Counter[str] = Counter(detect_script(t) for t in texts)
    return {key: tally.get(key, 0) for key in ("en", "hi", "te", "mixed")}


def train(
    rows: list[dict[str, Any]], *, val_fraction: float = 0.25, seed: int = 42
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Hold out a stratified validation split: choose the threshold there, then fit the shipped model on all rows.

    Returns (artifact, metrics). Metrics are on the held-out split at the chosen threshold."""
    from sklearn.metrics import accuracy_score, precision_score, recall_score
    from sklearn.model_selection import train_test_split

    texts = [str(r["text"]) for r in rows]
    labels = [str(r["label"]) for r in rows]
    x_train, x_val, y_train, y_val = train_test_split(
        texts, labels, test_size=val_fraction, stratify=labels, random_state=seed
    )
    train_rows = [{"text": t, "label": y} for t, y in zip(x_train, y_train, strict=True)]
    held_out = fit_artifact(train_rows, tune=len(train_rows) >= 30, seed=seed)
    pipeline = held_out["pipeline"]
    spam_index = list(pipeline.classes_).index(POSITIVE)
    p_val = pipeline.predict_proba(x_val)[:, spam_index]
    choice = choose_threshold(y_val, p_val)
    threshold = float(choice["threshold"])
    predicted = [POSITIVE if p >= threshold else "clean" for p in p_val]
    metrics = {
        "n_train": len(x_train),
        "n_val": len(x_val),
        "threshold": round(threshold, 4),
        "threshold_target_met": choice["target_met"],
        "precision_spam": round(
            float(precision_score(y_val, predicted, pos_label=POSITIVE, zero_division=0)), 3
        ),
        "recall_spam": round(float(recall_score(y_val, predicted, pos_label=POSITIVE, zero_division=0)), 3),
        "accuracy": round(float(accuracy_score(y_val, predicted)), 3),
    }
    shipped = fit_artifact(rows, tune=len(rows) >= 30, seed=seed, threshold=threshold)
    return shipped, metrics


def save(artifact: dict[str, Any], path: Path) -> Path:
    import joblib

    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, path)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agents.classifier.train")
    parser.add_argument("--data", type=Path, action="append", help="extra JSONL rows (repeatable)")
    parser.add_argument("--out", type=Path, default=None, help="model path (default: data_dir/models)")
    parser.add_argument("--val-fraction", type=float, default=0.25)
    args = parser.parse_args(argv)

    rows = load_rows(SEED_PATH, *(args.data or []))
    artifact, metrics = train(rows, val_fraction=args.val_fraction)
    out = save(artifact, args.out or default_model_path())
    print(f"rows: {len(rows)} (seed + extra)")
    print(
        f"validation (held out, {metrics['n_val']} rows): precision(spam)={metrics['precision_spam']} "
        f"recall(spam)={metrics['recall_spam']} accuracy={metrics['accuracy']} "
        f"threshold={metrics['threshold']} (precision target met: {metrics['threshold_target_met']})"
    )
    print(f"saved model to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
