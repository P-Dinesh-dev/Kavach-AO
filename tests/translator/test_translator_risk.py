"""Risk score: red / amber / green / unknown combinations. Offline and deterministic."""

from agents.core import Finding
from agents.translator.risk import risk_score


def F(agent: str, kind: str, severity: int = 0, **kw) -> Finding:
    return Finding(agent=agent, kind=kind, severity=severity, summary=kw.pop("summary", f"{kind} by {agent}"), **kw)


def test_single_confirming_finding_is_red_at_its_severity():
    v = risk_score("https://x.gov.in", [F("chameleon", "cloaking", 80)])
    assert (v.level, v.risk_score) == ("red", 80)


def test_each_extra_independent_confirming_agent_adds_five():
    v = risk_score(
        "https://x.gov.in",
        [F("chameleon", "cloaking", 70), F("librarian", "injected_spam", 60)],
    )
    assert (v.level, v.risk_score) == ("red", 75)


def test_same_agent_twice_does_not_add_a_bonus():
    v = risk_score(
        "https://x.gov.in",
        [F("chameleon", "cloaking", 50), F("chameleon", "injected_spam", 60)],
    )
    assert v.risk_score == 60
    assert v.level == "amber"


def test_agent_bonus_is_capped_at_100():
    findings = [F(a, "injected_spam", 95) for a in ("chameleon", "librarian", "locksmith", "hunter")]
    v = risk_score("https://x.gov.in", findings)
    assert v.risk_score == 100
    assert v.level == "red"


def test_confirming_finding_in_amber_band():
    v = risk_score("https://x.gov.in", [F("chameleon", "redirect_hijack", 40)])
    assert (v.level, v.risk_score) == ("amber", 40)


def test_weak_kinds_alone_are_capped_at_amber():
    v = risk_score("https://x.gov.in", [F("librarian", "ownership_token", 90)])
    assert (v.level, v.risk_score) == ("amber", 69)


def test_outdated_software_alone_is_amber():
    v = risk_score("https://x.gov.in", [F("locksmith", "outdated_software", 60)])
    assert (v.level, v.risk_score) == ("amber", 60)


def test_weak_kind_combined_with_confirming_can_raise_the_score():
    v = risk_score(
        "https://x.gov.in",
        [F("chameleon", "cloaking", 40), F("librarian", "ownership_token", 90)],
    )
    assert (v.level, v.risk_score) == ("red", 90)


def test_green_requires_a_clean_checker():
    v = risk_score("https://x.gov.in", [F("chameleon", "clean", 0)])
    assert (v.level, v.risk_score) == ("green", 0)


def test_unscored_kinds_do_not_block_green():
    v = risk_score(
        "https://x.gov.in",
        [
            F("chameleon", "clean", 0),
            F("hunter", "suspect_url", 90),
            F("translator", "report", 50),
            F("librarian", "retry_later", 0),
        ],
    )
    assert (v.level, v.risk_score) == ("green", 0)


def test_all_checkers_retry_later_is_unknown():
    v = risk_score(
        "https://x.gov.in",
        [F("chameleon", "retry_later", 0), F("librarian", "retry_later", 0)],
    )
    assert (v.level, v.risk_score) == ("unknown", 0)


def test_no_findings_is_unknown():
    v = risk_score("https://x.gov.in", [])
    assert (v.level, v.risk_score) == ("unknown", 0)


def test_suspect_url_alone_is_unknown_not_green():
    v = risk_score("https://x.gov.in", [F("hunter", "suspect_url", 85)])
    assert (v.level, v.risk_score) == ("unknown", 0)


def test_stale_indexed_spam_is_not_scored():
    v = risk_score(
        "https://x.gov.in",
        [F("librarian", "indexed_spam", 80, data={"live": False}), F("chameleon", "clean", 0)],
    )
    assert (v.level, v.risk_score) == ("green", 0)


def test_live_indexed_spam_is_scored():
    v = risk_score("https://x.gov.in", [F("librarian", "indexed_spam", 80, data={"live": True})])
    assert (v.level, v.risk_score) == ("red", 80)


def test_verdict_keeps_findings_and_has_a_headline():
    findings = [F("chameleon", "cloaking", 80), F("chameleon", "clean", 0)]
    v = risk_score("https://x.gov.in", findings)
    assert v.findings == findings
    assert v.target == "https://x.gov.in"
    assert "x.gov.in" in v.headline
    assert v.headline.endswith(".") and "\n" not in v.headline  # one plain sentence


def test_librarian_per_page_live_flag_counts_as_confirmation():
    from agents.core import Finding
    from agents.translator.risk import risk_score

    cham = Finding(agent="chameleon", kind="injected_spam", severity=82, summary="spam")
    lib = Finding(agent="librarian", kind="indexed_spam", severity=68, summary="indexed",
                  data={"pages": [{"url": "https://x.edu.in/fee.php", "live": True}]})
    v = risk_score("x.edu.in", [cham, lib])
    assert v.level == "red" and v.risk_score == 87  # 82 + 5 for a second independent agent


def test_weak_only_amber_does_not_claim_hacking():
    from agents.core import Finding
    from agents.translator.risk import risk_score

    v = risk_score("uni.ac.in", [
        Finding(agent="locksmith", kind="outdated_software", severity=70, summary="old wp"),
        Finding(agent="chameleon", kind="clean", severity=0, summary="clean"),
    ])
    assert v.level == "amber" and "No hacked content" in v.headline
