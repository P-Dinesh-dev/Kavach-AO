"""Kavach classifier: offline training on the synthetic seed set, prediction, and LLM labelling."""

from __future__ import annotations

import pytest

from agents.classifier.label import llm_label, page_text
from agents.classifier.predict import SpamClassifier
from agents.classifier.train import SEED_PATH, load_rows, main, train
from agents.core import FakeLLM, LLMError

SPAM_SAMPLE = "Slot gacor maxwin hari ini, daftar situs slot88 terpercaya, jackpot dan bonus cashback setiap hari"
CLEAN_SAMPLE = "Notice: the admission form for the 2026 session must be submitted at the college office by 30 June"


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    rows = load_rows(SEED_PATH)
    model, metrics = train(rows, val_fraction=0.25)
    path = tmp_path_factory.mktemp("models") / "kavach_clf.joblib"
    import joblib

    joblib.dump(model, path)
    return path, metrics


def test_seed_set_is_balanced_and_synthetic_text_only():
    rows = load_rows(SEED_PATH)
    labels = [r["label"] for r in rows]
    assert len(rows) >= 60
    assert labels.count("spam") == labels.count("clean") == 30
    assert not any("http" in r["text"] or ".in/" in r["text"] for r in rows)


def test_training_reports_validation_metrics(trained):
    _, metrics = trained
    assert metrics["n_train"] + metrics["n_val"] == 60
    for key in ("precision_spam", "recall_spam", "accuracy"):
        assert 0.0 <= metrics[key] <= 1.0
    assert metrics["accuracy"] >= 0.8


def test_classifier_separates_obvious_spam_from_clean_notice(trained):
    path, _ = trained
    clf = SpamClassifier(path)
    assert clf.predict_proba(SPAM_SAMPLE) > 0.5
    assert clf.predict_proba(CLEAN_SAMPLE) < 0.5


def test_predict_returns_none_without_a_model(tmp_path):
    clf = SpamClassifier(tmp_path / "missing.joblib")
    assert clf.load() is False
    assert clf.predict_proba(SPAM_SAMPLE) is None


def test_predict_loads_a_model_that_appears_later(trained, tmp_path):
    path, _ = trained
    later = tmp_path / "later.joblib"
    clf = SpamClassifier(later)
    assert clf.predict_proba(SPAM_SAMPLE) is None
    later.write_bytes(path.read_bytes())
    assert clf.predict_proba(SPAM_SAMPLE) > 0.5


def test_cli_writes_model_to_requested_path(tmp_path, capsys):
    out = tmp_path / "cli.joblib"
    assert main(["--out", str(out)]) == 0
    assert out.is_file()
    assert "validation (held out" in capsys.readouterr().out


def test_load_rows_rejects_bad_labels(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"text": "hello", "label": "maybe"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_rows(bad)


async def test_llm_label_uses_schema_and_skips_llm_errors():
    class PartlyFailingLLM(FakeLLM):
        def __init__(self):
            super().__init__(answers={"LabelVerdict": {"label": "spam"}})
            self.seen = 0

        async def judge(self, system, user, schema, **kw):  # type: ignore[override]
            self.seen += 1
            if self.seen == 2:
                raise LLMError("rate limited")
            return await super().judge(system, user, schema, **kw)

    pages = [
        {"text": SPAM_SAMPLE},
        {"title": "Notice", "text_excerpt": "Admission form"},  # title + excerpt is also accepted
        {"text": "   "},  # empty pages are never sent to the model
    ]
    llm = PartlyFailingLLM()
    labelled = await llm_label(pages, llm)
    assert labelled == [{"text": SPAM_SAMPLE, "label": "spam"}]
    assert llm.seen == 2


def test_page_text_prefers_text_then_title_and_excerpt():
    assert page_text({"text": "body", "title": "t"}) == "body"
    assert page_text({"title": "Notice", "text_excerpt": "Form"}) == "Notice\nForm"
