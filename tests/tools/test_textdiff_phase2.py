"""Sentence diffs of two views of one page (tools/textdiff.py) and the Chameleon wiring that attaches them.
Pure and offline."""

from __future__ import annotations

from agents.chameleon.agent import DIFF_KINDS, MAX_DIFF_HUNKS, _view_diffs
from tools import diff as page_diff
from tools.models import FetchResult
from tools.textdiff import MAX_STR_CHARS, view_diff

PLAIN = "Notices and tenders. The office is open on working days. Contact the registrar for details."
SPAM = PLAIN + " Slot gacor maxwin togel. Teen Patti real money bonus apk."


def _d(a: str, b: str, **kw):
    return view_diff(a, b, a_label="Desktop", b_label="Googlebot", **kw)


def test_identical_text_is_similarity_one_with_no_changes():
    out = _d(PLAIN, PLAIN)
    assert out["similarity"] == 1.0
    assert out["added"] == [] and out["removed"] == []
    assert out["spam_terms_added"] == []
    assert {h["op"] for h in out["hunks"]} == {"equal"}
    assert out["a"] == "Desktop" and out["b"] == "Googlebot"


def test_added_spam_sentences_are_listed_and_scored():
    out = _d(PLAIN, SPAM)
    assert out["similarity"] < 1.0
    assert out["removed"] == []
    assert any("gacor" in line for line in out["added"])
    assert {"slot gacor", "togel", "teen patti", "real money"} & set(out["spam_terms_added"])


def test_removed_sentences_are_only_in_a():
    out = _d(SPAM, PLAIN)
    assert out["added"] == []
    assert any("gacor" in line for line in out["removed"])
    assert out["spam_terms_added"] == []


def test_both_empty_is_identical_and_one_empty_is_zero():
    assert _d("", "")["similarity"] == 1.0
    assert _d("", PLAIN)["similarity"] == 0.0
    assert _d(PLAIN, "")["similarity"] == 0.0


def test_hunks_have_known_ops_and_replace_pairs_both_sides():
    out = _d(
        "First line here. Old sentence about rent. Last one.",
        "First line here. New sentence about slots. Last one.",
    )
    ops = [h["op"] for h in out["hunks"]]
    assert set(ops) <= {"equal", "insert", "delete", "replace"}
    replaced = [h for h in out["hunks"] if h["op"] == "replace"]
    assert replaced and "rent" in replaced[0]["a"] and "slots" in replaced[0]["b"]


def test_output_is_bounded_by_max_lines_and_string_size():
    a = " ".join(f"Sentence number {i} about the office." for i in range(300))
    b = " ".join(f"Entirely different line {i} with casino words." for i in range(300))
    out = _d(a, b, max_lines=60)
    assert len(out["hunks"]) <= 60
    assert len(out["added"]) <= 60 and len(out["removed"]) <= 60
    assert len(out["spam_terms_added"]) <= 60
    for h in out["hunks"]:
        assert len(h["a"]) <= MAX_STR_CHARS and len(h["b"]) <= MAX_STR_CHARS
    for line in out["added"] + out["removed"]:
        assert len(line) <= MAX_STR_CHARS


def test_long_run_without_punctuation_is_split_so_one_change_stays_small():
    base = " ".join(f"word{i}" for i in range(400))
    out = _d(base, base + " slot gacor", max_lines=60)
    assert out["added"] and len(out["added"]) <= 3
    assert all(len(line) <= 200 for line in out["added"])


def test_telugu_danda_and_pipes_split_sentences():
    out = _d("మొదటి వాక్యం\u0964 రెండవ వాక్యం | మూడవది", "మొదటి వాక్యం\u0964 రెండవ వాక్యం | మూడవది")
    assert out["similarity"] == 1.0


def test_view_diff_is_pure_and_repeatable():
    assert _d(PLAIN, SPAM) == _d(PLAIN, SPAM)


def _fetch(url: str, html: str, profile: str = "desktop") -> FetchResult:
    return FetchResult(url=url, profile=profile, final_url=url, status=200, html=html, title="Portal")  # type: ignore[arg-type]


def test_chameleon_view_diffs_compare_each_view_against_desktop():
    desktop = _fetch("https://portal.gov.in/", f"<html><body><p>{PLAIN}</p></body></html>")
    googlebot = _fetch("https://portal.gov.in/", f"<html><body><p>{SPAM}</p></body></html>", "googlebot")
    mobile = _fetch("https://portal.gov.in/", f"<html><body><p>{PLAIN}</p></body></html>", "mobile_google")
    results = {"desktop": desktop, "googlebot": googlebot, "mobile_google": mobile}

    diffs = _view_diffs(results, page_diff)

    assert [d["b"] for d in diffs] == ["Googlebot", "Mobile-Google"]
    assert all(d["a"] == "Desktop" for d in diffs)
    assert diffs[0]["similarity"] < 1.0 and diffs[0]["spam_terms_added"]
    assert diffs[1]["similarity"] == 1.0
    assert all(len(d["hunks"]) <= MAX_DIFF_HUNKS for d in diffs)


def test_chameleon_view_diffs_empty_without_desktop_html():
    results = {
        "desktop": None,
        "googlebot": _fetch("https://x.gov.in/", "<p>hi</p>", "googlebot"),
        "mobile_google": None,
    }
    assert _view_diffs(results, page_diff) == []


def test_chameleon_diffs_attach_to_spam_kinds_only():
    assert DIFF_KINDS == {"cloaking", "injected_spam", "redirect_hijack"}
    assert "clean" not in DIFF_KINDS and "suspect_url" not in DIFF_KINDS
