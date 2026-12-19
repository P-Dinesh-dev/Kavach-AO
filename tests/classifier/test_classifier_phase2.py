"""Phase 2 classifier: normalisation, synthetic data, grouped evaluation, threshold, cascade, dataset builder.

All offline. The dataset builder is tested with a mocked fetch; no network."""

from __future__ import annotations

import csv
import importlib.util
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents.classifier import evaluate as ev
from agents.classifier.augment import generate, script_agreement
from agents.classifier.features import canonical, detect_script, folded, model_text, script_counts
from agents.classifier.predict import SpamClassifier, classify_with_cascade, top_terms_for
from agents.classifier.train import choose_threshold, fit_artifact
from tools.models import FetchResult

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- features


def test_canonical_strips_zero_width_and_applies_nfkc_lowercase_and_whitespace():
    assert canonical("S\u200bl\u200co\u200dt\ufeff  GACOR\t\n today") == "slot gacor today"
    assert canonical("ＳＬＯＴ") == "slot"  # fullwidth letters fold under NFKC


def test_folded_maps_leetspeak_and_keeps_canonical_text_separate():
    assert folded("Sl0t G4c0r 5ATTA") == "slot gacor satta"
    assert canonical("Sl0t G4c0r") == "sl0t g4c0r"  # the readable view is not replaced


def test_folded_maps_latin_lookalikes_from_cyrillic_and_greek():
    # "ѕlоt" with Cyrillic ѕ (U+0455) and о (U+043E)
    assert folded("ѕlоt") == "slot"
    assert folded("ѕlоt") != canonical("ѕlоt")


def test_model_text_joins_both_views_only_when_they_differ():
    assert model_text("Plain notice") == "plain notice"
    combined = model_text("sl0t")
    assert combined == "sl0t slot"


def test_script_detection_english_hindi_telugu_and_mixed():
    assert detect_script("Play online casino bonus today") == "en"
    assert detect_script("सट्टा मटका रिजल्ट आज ऑनलाइन कैसीनो बोनस") == "hi"
    assert detect_script("తీన్ పత్తి ఆన్‌లైన్ గేమ్ రమ్మీ యాప్ డౌన్‌లోడ్ బోనస్") == "te"
    assert detect_script("Play satta matka सट्टा मटका और तीन पत्ती खेलें आज") == "mixed"
    assert detect_script("") == "en"
    assert script_counts("हिंदी abc")["hi"] > 0 and script_counts("हिंदी abc")["en"] == 3


# ---------------------------------------------------------------- synthetic data


def test_augment_is_deterministic_labelled_and_covers_three_languages():
    first = generate(per_language=20, hard_per_language=5, seed=3)
    second = generate(per_language=20, hard_per_language=5, seed=3)
    assert first == second
    assert all(r["source"] == "synthetic" for r in first)
    assert {r["lang"] for r in first} == {"en", "hi", "te"}
    assert {r["label"] for r in first} == {"spam", "clean"}
    assert any(r.get("hard_negative") for r in first)
    texts = [r["text"] for r in first]
    assert len(texts) == len(set(texts))


def test_augment_script_agreement_is_high():
    rows = generate(per_language=40, hard_per_language=10, seed=7)
    assert script_agreement(rows) >= 0.9


def test_synthetic_hard_negatives_are_clean_and_use_spam_words():
    rows = generate(per_language=20, hard_per_language=5, seed=3)
    hard = [r for r in rows if r.get("hard_negative")]
    assert hard and all(r["label"] == "clean" for r in hard)


# ---------------------------------------------------------------- train and predict


def _rows(n: int = 14) -> list[dict[str, Any]]:
    return generate(per_language=n, hard_per_language=4, seed=11)


def test_train_small_in_memory_sample_then_predict_explains_spam(tmp_path):
    artifact = fit_artifact(_rows(), tune=False)
    assert set(artifact) == {"pipeline", "threshold", "metadata"}
    meta = artifact["metadata"]
    assert meta["version"] and meta["feature_counts"]["char_wb_2_5"] > 0
    assert meta["n_per_label"]["spam"] > 0 and set(meta["n_per_language"]) == {"en", "hi", "te", "mixed"}
    path = tmp_path / "m.joblib"
    import joblib

    joblib.dump(artifact, path)
    clf = SpamClassifier(path)
    spam = clf.predict("Best online casino bonus, withdraw instantly via UPI. Register today.")
    assert spam is not None
    assert set(spam) == {"p_spam", "label", "lang", "top_terms"}
    assert 0.0 <= spam["p_spam"] <= 1.0
    assert spam["label"] == "spam" and spam["lang"] == "en"
    assert spam["top_terms"] and all(isinstance(t, tuple) and t[1] > 0 for t in spam["top_terms"])
    clean = clf.predict(
        "Notice: the admission form for the 2026 session closes on 30-06-2026 at the college office."
    )
    assert clean is not None and clean["p_spam"] < spam["p_spam"]


def test_predict_is_none_safe_without_a_model(tmp_path):
    clf = SpamClassifier(tmp_path / "missing.joblib")
    assert clf.predict("anything") is None
    assert clf.predict_proba("anything") is None


def test_bare_pipeline_files_still_load(tmp_path):
    artifact = fit_artifact(_rows(), tune=False)
    import joblib

    path = tmp_path / "bare.joblib"
    joblib.dump(artifact["pipeline"], path)
    assert SpamClassifier(path).predict_proba("Satta matka result today") is not None


def test_top_terms_only_positive_contributions(tmp_path):
    artifact = fit_artifact(_rows(), tune=False)
    terms = top_terms_for(artifact["pipeline"], "Clean office notice about the college library renewal", k=5)
    assert all(weight > 0 for _, weight in terms)


# ---------------------------------------------------------------- thresholds


def test_choose_threshold_keeps_precision_target_and_maximises_recall():
    y = ["spam", "spam", "spam", "clean", "spam", "clean", "clean", "spam", "clean", "clean"]
    p = np.array([0.95, 0.9, 0.85, 0.8, 0.7, 0.4, 0.3, 0.6, 0.2, 0.1])
    choice = choose_threshold(y, p, min_precision=0.9)
    assert choice["target_met"] is True
    pred = p >= choice["threshold"]
    tp = sum(1 for yi, pi in zip(y, pred, strict=True) if pi and yi == "spam")
    fp = sum(1 for yi, pi in zip(y, pred, strict=True) if pi and yi == "clean")
    assert tp / (tp + fp) >= 0.9
    assert tp == 3  # the three top spam scores are the most recall we can have with no false positive


def test_choose_threshold_reports_when_target_is_unreachable():
    y = ["clean", "spam", "clean", "spam"]
    p = np.array([0.9, 0.8, 0.7, 0.6])  # every spam score is below a clean one
    choice = choose_threshold(y, p, min_precision=0.9)
    assert choice["target_met"] is False
    assert choice["threshold"] == 0.5


# ---------------------------------------------------------------- grouped split


def _fake_real(n_sites: int = 40, seed: int = 1) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    rows = []
    for s in range(n_sites):
        site = f"dept{s}.gov.in"
        for k in range(rng.randint(2, 5)):
            label = rng.choice(["spam", "clean"])
            rows.append(
                {"id": f"r{s}-{k}", "url": f"https://{site}/p{k}", "site": site, "label": label,
                 "text": f"page {k} of {site} {label}", "lang": "en", "source": "real"}
            )  # fmt: skip
    return rows


def test_split_real_never_puts_a_site_on_both_sides():
    real = _fake_real()
    test, dev = ev.split_real(real, spam_target=8, clean_target=8, seed=5)
    test_sites = {real[i]["site"] for i in test}
    dev_sites = {real[i]["site"] for i in dev}
    assert test and dev
    assert test_sites.isdisjoint(dev_sites)
    counts = Counter(real[i]["label"] for i in test)
    assert counts["spam"] <= 8 and counts["clean"] <= 8


def test_split_synthetic_keeps_vocabulary_groups_apart():
    rows = generate(per_language=20, hard_per_language=5, seed=9)
    test, dev = ev.split_synthetic(rows, seed=1)
    assert set(rows[i]["group"] for i in test).isdisjoint(rows[i]["group"] for i in dev)


def test_run_synthetic_only_reports_label_and_no_real_targets():
    rows = generate(per_language=40, hard_per_language=10, seed=7)
    result = ev.run(real=[], synthetic=rows, synthetic_only=True, seed=3)
    report = result["report"]
    assert report["mode"] == "synthetic_only"
    assert report["label"].startswith("SYNTHETIC ONLY - NOT THE REAL TEST")
    assert report["targets"]["assessed_on_real_pages"] is False
    assert report["split"]["synthetic_in_test"] is False


def test_run_real_mode_refuses_empty_test_side():
    real = [
        {
            "id": "a",
            "url": "https://x.gov.in/a",
            "site": "x.gov.in",
            "label": "spam",
            "text": "t",
            "lang": "en",
        }
    ]
    with pytest.raises(ValueError):
        ev.run(real=real, synthetic=[], synthetic_only=False)


# ---------------------------------------------------------------- metrics and robustness


def test_classification_metrics_and_bootstrap_on_toy_set():
    y = np.array([1, 1, 1, 0, 0, 0, 1, 0])
    p = np.array([0.9, 0.8, 0.4, 0.2, 0.7, 0.1, 0.6, 0.3])
    m = ev.classification_metrics(y, p, 0.5)
    assert m["confusion"] == {"tp": 3, "fp": 1, "fn": 1, "tn": 3}
    assert m["precision"] == 0.75 and m["recall"] == 0.75
    assert m["roc_auc"] is not None and m["pr_auc"] is not None
    ci = ev.bootstrap_ci(y, p, 0.5, seed=0)
    assert ci["resamples"] == 1000
    assert ci["precision"]["low"] <= ci["precision"]["high"]


def test_perturbations_leet_zero_width_homoglyph():
    text = "satta matka gacor"
    assert ev.perturb_leet(text) != text and "5" in ev.perturb_leet(text)
    zw = ev.perturb_zero_width(text)
    assert zw != text and canonical(zw) == canonical(text)  # canonical view removes the inserted characters
    hg = ev.perturb_homoglyph("slot online")
    assert hg != "slot online" and folded(hg) == folded("slot online")
    sep = ev.perturb_separator("slot online")
    assert "." in sep


def test_error_rows_and_review_csv(tmp_path, monkeypatch):
    import agents.classifier.predict as predict_mod

    rows = [
        {"id": "a", "url": "https://a.gov.in/x", "site": "a.gov.in", "label": "clean", "text": "notice"},
        {"id": "b", "url": "https://b.gov.in/x", "site": "b.gov.in", "label": "spam", "text": "casino"},
    ]
    y = np.array([0, 1])
    p = np.array([0.95, 0.05])
    monkeypatch.setattr(predict_mod, "top_terms_for", lambda model, text, k=5: [("casino", 1.0)])
    review = ev.error_rows(rows, y, p, 0.5, object())
    assert [r["error"] for r in review] == ["false_positive", "false_negative"]
    assert all(r["reason"] == "" for r in review)
    out = tmp_path / "review.csv"
    ev.write_review(out, review)
    with out.open(encoding="utf-8") as handle:
        read = list(csv.DictReader(handle))
    assert read[0]["reason"] == "" and read[0]["top_terms"] == "casino:1.0"


def test_write_model_card_fills_only_the_marked_block(tmp_path, monkeypatch):
    card = tmp_path / "MODEL_CARD.md"
    card.write_text(f"head\n{ev.MODEL_CARD_BEGIN}\nold\n{ev.MODEL_CARD_END}\ntail\n", encoding="utf-8")
    monkeypatch.setattr(ev, "MODEL_CARD_PATH", card)
    report = {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "mode": "real",
        "test_metrics": {"precision": 0.91, "recall": 0.86, "n_spam": 50, "n_clean": 50, "threshold": 0.7},
        "confidence_intervals_95": {
            "precision": {"low": 0.85, "high": 0.95},
            "recall": {"low": 0.8, "high": 0.9},
        },
        "targets": {"precision_ge_0.90": True, "recall_ge_0.85": True, "test_size_50_spam_50_clean": True},
    }
    assert ev.write_model_card(report) is True
    text = card.read_text(encoding="utf-8")
    assert text.startswith("head\n") and text.endswith("tail\n") and "\nold\n" not in text
    assert "0.910" in text


# ---------------------------------------------------------------- cascade


class _StubClassifier:
    def __init__(self, p: float | None):
        self.p = p

    def predict(self, text: str) -> dict[str, Any] | None:
        if self.p is None:
            return None
        return {
            "p_spam": self.p,
            "label": "spam" if self.p >= 0.5 else "clean",
            "lang": "en",
            "top_terms": [],
        }


async def _judge_spam(text: str) -> str:
    return "spam"


async def _judge_broken(text: str) -> str:
    raise RuntimeError("provider down")


async def test_cascade_high_score_is_spam_without_judge():
    calls = []

    async def judge(text: str) -> str:
        calls.append(text)
        return "clean"

    result = await classify_with_cascade("x", judge, classifier=_StubClassifier(0.9))  # type: ignore[arg-type]
    assert result["label"] == "spam" and result["stage"] == "classifier"
    assert calls == []


async def test_cascade_low_score_is_clean_without_judge():
    result = await classify_with_cascade("x", _judge_spam, classifier=_StubClassifier(0.05))  # type: ignore[arg-type]
    assert result["label"] == "clean" and result["stage"] == "classifier"


async def test_cascade_middle_band_defers_to_judge():
    result = await classify_with_cascade("x", _judge_spam, classifier=_StubClassifier(0.5))  # type: ignore[arg-type]
    assert result["label"] == "spam" and result["stage"] == "llm"
    assert result["p_spam"] == 0.5


async def test_cascade_middle_band_without_judge_is_undecided_not_clean():
    result = await classify_with_cascade("x", None, classifier=_StubClassifier(0.5))  # type: ignore[arg-type]
    assert result["label"] == "unknown" and result["stage"] == "undecided"


async def test_cascade_without_model_uses_judge_or_says_no_model():
    none = await classify_with_cascade("x", None, classifier=_StubClassifier(None))  # type: ignore[arg-type]
    assert none == {"label": "unknown", "p_spam": None, "stage": "no_model", "lang": "en"}
    judged = await classify_with_cascade("x", _judge_spam, classifier=_StubClassifier(None))  # type: ignore[arg-type]
    assert judged["label"] == "spam" and judged["stage"] == "llm"


async def test_cascade_judge_failure_is_unknown_never_clean():
    result = await classify_with_cascade("x", _judge_broken, classifier=_StubClassifier(0.5))  # type: ignore[arg-type]
    assert result["label"] == "unknown" and result["stage"] == "llm_error"


# ---------------------------------------------------------------- dataset builder (mocked fetch)


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_classifier_dataset", REPO / "scripts" / "build_classifier_dataset.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _page(url: str, body: str, status: int = 200) -> FetchResult:
    html = f"<html><head><title>t</title></head><body><p>{body}</p></body></html>"
    return FetchResult(url=url, profile="googlebot", final_url=url, status=status, html=html, title="t")


SPAM_BODY = (
    "Satta matka result today, fast kalyan and main bazar jodi chart. Play online casino and win big now. "
    * 2
)
CLEAN_BODY = (
    "Notice: the admission form for the 2026 session must be submitted at the college office by 30 June. " * 2
)


async def test_builder_labels_by_content_dedupes_and_fetches_once(tmp_path):
    builder = _load_builder()
    export = {
        "findings": [
            {"kind": "cloaking", "url": "https://spam.example.in/a"},
            {"kind": "injected_spam", "url": "https://spam.example.in/b"},
            {"kind": "injected_spam", "url": "https://spam.example.in/a"},  # duplicate URL
            {"kind": "cloaking", "url": "https://clean-looking.example.in/c"},  # content says clean: skipped
            {"kind": "clean", "url": "https://dept.gov.in/notice"},
            {"kind": "clean", "url": "https://dept.gov.in/contaminated"},
            {"kind": "clean", "url": "not-a-url"},
        ],
        "indexed_pages": [
            {"url": "https://idx.example.in/p", "title": "Teen patti real money", "snippet": ""}
        ],
    }
    path = tmp_path / "export.json"
    path.write_text(json.dumps(export), encoding="utf-8")
    pages = {
        "https://spam.example.in/a": _page("https://spam.example.in/a", SPAM_BODY),
        "https://spam.example.in/b": _page("https://spam.example.in/b", SPAM_BODY + " b"),
        "https://clean-looking.example.in/c": _page("https://clean-looking.example.in/c", CLEAN_BODY),
        "https://dept.gov.in/notice": _page("https://dept.gov.in/notice", CLEAN_BODY),
        "https://dept.gov.in/contaminated": _page("https://dept.gov.in/contaminated", SPAM_BODY),
        "https://idx.example.in/p": _page("https://idx.example.in/p", SPAM_BODY + " idx"),
    }
    calls: list[tuple[str, str]] = []

    async def fake_fetch(url: str, profile: str = "desktop", **_: Any) -> FetchResult:
        calls.append((url, profile))
        return pages[url]

    result = await builder.build(path, fetch=fake_fetch)
    rows = result["rows"]
    by_url = {r["url"]: r for r in rows}
    assert set(by_url) == {
        "https://spam.example.in/a",
        "https://spam.example.in/b",
        "https://dept.gov.in/notice",
        "https://idx.example.in/p",
    }
    assert by_url["https://spam.example.in/a"]["label"] == "spam"
    assert by_url["https://dept.gov.in/notice"]["label"] == "clean"
    assert by_url["https://dept.gov.in/notice"]["site"] == "dept.gov.in"
    assert all(r["source"] == "real" and len(r["text"]) <= 4000 for r in rows)
    fetched = Counter(url for url, _ in calls)
    assert max(fetched.values()) == 1  # every URL is fetched once
    profiles = {url: profile for url, profile in calls}
    assert profiles["https://spam.example.in/a"] == "googlebot"
    assert profiles["https://dept.gov.in/notice"] == "desktop"
    assert result["summary"]["skipped"]["clean_candidate_with_spam_terms"] == 1
    assert result["summary"]["skipped"]["spam_candidate_without_spam_terms"] == 1


async def test_builder_skips_blocked_and_failing_fetches(tmp_path):
    builder = _load_builder()
    path = tmp_path / "export.json"
    path.write_text(
        json.dumps(
            [
                {"kind": "cloaking", "url": "https://blocked.example.in/"},
                {"kind": "cloaking", "url": "https://err.example.in/"},
            ]
        ),
        encoding="utf-8",
    )

    async def fake_fetch(url: str, profile: str = "googlebot", **_: Any) -> FetchResult:
        if url.startswith("https://err"):
            raise ConnectionError("boom")
        return _page(url, SPAM_BODY, status=403)

    result = await builder.build(path, fetch=fake_fetch)
    assert result["rows"] == []
    assert result["summary"]["skipped"]["unreadable_or_blocked"] == 1
    assert result["summary"]["skipped"]["fetch_error"] == 1


def test_builder_rejects_unknown_export_shape(tmp_path):
    builder = _load_builder()
    path = tmp_path / "bad.json"
    path.write_text(json.dumps("nope"), encoding="utf-8")
    with pytest.raises(ValueError):
        builder.load_export(path)
