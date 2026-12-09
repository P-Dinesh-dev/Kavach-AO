import pytest

from evals.metrics import Outcome, markdown_table, per_kind_recall, predict, score


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        (["cloaking"], "compromised"),
        (["injected_spam", "clean"], "compromised"),
        (["retry_later"], "unknown"),
        (["retry_later", "cloaking"], "compromised"),  # a confirmed hit beats a timeout
        (["retry_later", "clean"], "unknown"),  # a timeout is never clean, even beside a clean
        (["clean"], "clean"),
        ([], "unknown"),  # nothing usable is not clean
        (["suspect_url"], "unknown"),  # hunter leads are not verdicts
        (["outdated_software"], "unknown"),  # not a confirming kind
    ],
)
def test_predict_maps_finding_kinds(kinds, expected):
    assert predict(kinds) == expected


def _o(item_id, label, prediction, kind=None):
    return Outcome(item_id=item_id, label=label, kind=kind, prediction=prediction)


def test_precision_recall_exclude_unknowns_from_decided_metrics():
    outcomes = [
        _o("a", "compromised", "compromised", "cloaking"),  # TP
        _o("b", "compromised", "unknown", "injected_spam"),  # undecided positive
        _o("c", "clean", "compromised"),  # FP
        _o("d", "clean", "clean"),  # TN
    ]
    m = score(outcomes)
    assert (m["tp"], m["fp"], m["fn"], m["tn"], m["unknown"]) == (1, 1, 0, 1, 1)
    assert m["precision"] == pytest.approx(0.5)  # 1 / (1 + 1)
    assert m["recall"] == pytest.approx(1.0)  # undecided positive not counted as a miss
    assert m["recall_incl_unknown"] == pytest.approx(0.5)  # 1 / (1 + 0 + 1)
    assert m["f1"] == pytest.approx(2 * 0.5 * 1.0 / 1.5)
    assert m["false_alarm_rate"] == pytest.approx(0.5)  # 1 / (1 + 1)
    assert m["unknown_rate"] == pytest.approx(0.25)


def test_unknown_clean_item_does_not_count_as_true_negative():
    m = score([_o("x", "clean", "unknown"), _o("y", "clean", "clean")])
    assert m["tn"] == 1
    assert m["unknown"] == 1
    assert m["false_alarm_rate"] == pytest.approx(0.0)  # only the decided clean item counts


def test_abstaining_agent_cannot_look_perfect_on_recall_incl_unknown():
    outcomes = [_o(str(i), "compromised", "unknown", "cloaking") for i in range(4)]
    m = score(outcomes)
    assert m["recall"] is None  # nothing decided
    assert m["recall_incl_unknown"] == pytest.approx(0.0)
    assert m["precision"] is None
    assert m["f1"] is None


def test_empty_outcomes_give_none_not_zero_division():
    m = score([])
    assert m["n"] == 0
    assert m["precision"] is None and m["recall"] is None and m["unknown_rate"] is None


def test_per_kind_recall_counts_each_kind_separately():
    outcomes = [
        _o("1", "compromised", "compromised", "cloaking"),
        _o("2", "compromised", "clean", "cloaking"),
        _o("3", "compromised", "unknown", "cloaking"),
        _o("4", "compromised", "compromised", "injected_spam"),
        _o("5", "clean", "clean"),
    ]
    kinds = per_kind_recall(outcomes)
    assert set(kinds) == {"cloaking", "injected_spam"}
    assert kinds["cloaking"] == {
        "n": 3,
        "detected": 1,
        "missed": 1,
        "unknown": 1,
        "recall": pytest.approx(0.5),
        "recall_incl_unknown": pytest.approx(1 / 3),
    }
    assert kinds["injected_spam"]["recall"] == pytest.approx(1.0)


def test_markdown_table_has_header_and_rows():
    m = score([_o("a", "compromised", "compromised", "cloaking"), _o("b", "clean", "clean")])
    md = markdown_table({"chameleon": m})
    assert "| Agent | N | Precision |" in md
    assert "| chameleon | 2 | 1.000 | 1.000 |" in md
    assert "| chameleon | cloaking | 1 | 1 | 0 | 0 | 1.000 |" in md
