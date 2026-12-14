"""tools.scoring: term matching, official-domain rules, suspicion and URL scores from real cases."""

from __future__ import annotations

import pytest

from tools.scoring import SPAM_TERMS, is_official, spam_terms, suspicion_score, url_score


def test_indonesian_and_indian_terms_are_in_the_list():
    for term in ("gacor", "togel", "maxwin", "situs slot", "slot88", "toto", "teen patti", "satta", "dpboss"):
        assert term in SPAM_TERMS


def test_spam_terms_match_whole_words_case_insensitively():
    found = spam_terms("SLOT TOTO gacor, Teen Patti & real money bonus")
    assert {"toto", "gacor", "teen patti", "real money", "bonus"} <= set(found)
    assert "rummy" not in found


def test_spam_terms_do_not_match_inside_longer_words():
    assert spam_terms("judiciary gacorous") == []
    assert "judi" not in spam_terms("district judiciary")


def test_is_official_accepts_indian_government_education_and_nic_domains():
    assert is_official("https://health.wb.gov.in/annual-report")
    assert is_official("online.ndmc.gov.in")
    assert is_official("https://klscollege.ac.in")
    assert is_official("kbpcoes.edu.in")
    assert is_official("https://cdac.res.in/")
    assert is_official("nic.in")
    assert is_official("gov.in")


def test_is_official_rejects_lookalikes_and_foreign_domains():
    assert not is_official("https://fakegov.in")
    assert not is_official("https://gov.in.example.com")
    assert not is_official("https://example.com")
    assert not is_official("")


def test_teen_patti_apk_on_wb_health_scores_at_least_70():
    score = suspicion_score(
        title="Teen Patti Real Money APK - Free · Android · Game",
        snippet="Download the latest version and earn money.",
        url="https://health.wb.gov.in/apps/teen-patti",
        extra={"rich_line": "Free · Android · Game"},
    )
    assert score.score >= 70
    assert "teen patti" in score.terms
    assert any("app-store style rating" in r for r in score.reasons)
    assert any("gambling or adult words" in r for r in score.reasons)


def test_official_page_with_only_app_store_line_still_scores_high():
    score = suspicion_score("Teen Patti - Free · Android · Game", "", "https://health.wb.gov.in/x")
    assert score.score >= 70


def test_annual_report_on_health_department_scores_at_most_10():
    score = suspicion_score(
        title="Annual report 2024 | Department of Health",
        snippet="The annual report of the Department of Health, West Bengal.",
        url="https://health.wb.gov.in/annual-report-2024",
    )
    assert score.score <= 10
    assert score.terms == []


def test_same_spam_on_a_commercial_domain_scores_lower_than_on_official():
    title = "Satta matka results"
    official = suspicion_score(title, "", "https://college.ac.in/results")
    commercial = suspicion_score(title, "", "https://results.example.com/")
    assert official.score > commercial.score
    assert commercial.score >= 35


def test_money_bait_alone_is_modest():
    score = suspicion_score("Withdraw your bonus today", "", "https://shop.example.com/")
    assert 0 < score.score <= 30


def test_suspicion_is_capped_at_100():
    score = suspicion_score(
        "gacor togel maxwin rummy satta teen patti aviator dpboss casino betting apk app store real money bonus",
        "earn money withdraw free spins porn",
        "https://health.wb.gov.in/apps-casino-gacor-apk",
        extra={"rich_line": "Free · Android · Game"},
    )
    assert score.score == 100


def test_url_score_flags_indonesian_slot_path_on_hacked_college_page():
    score = url_score("https://klscollege.ac.in/kls_admin/studymaterial/caritogel/")
    assert score.score >= 50
    assert "togel" in score.terms


def test_url_score_is_zero_for_clean_government_article():
    assert url_score("https://sujogportal.odisha.gov.in/banpur").score == 0
    assert url_score("https://health.wb.gov.in/annual-report-2024").score == 0


def test_url_score_flags_odd_apps_and_casino_paths():
    odd = url_score("https://online.ndmc.gov.in/apps-free-download")
    assert odd.score >= 20
    assert any("odd URL path" in r for r in odd.reasons)
    apk = url_score("https://online.ndmc.gov.in/matkas-suresh-raina-87-apk-788t5")
    assert apk.score >= 50
    assert "apk" in apk.terms


def test_judi_inside_judiciary_is_not_flagged_in_url():
    assert url_score("https://districtjudiciary.gov.in/notices").score == 0


# --- real false alarms from the first live eval (2026-12-10) ---------------------------------

def test_app_store_download_line_is_not_page_spam():
    """uidai.gov.in: "Download the Aadhaar app ... from the Play Store/App Store"."""
    from tools.scoring import page_spam_terms

    text = "Download the Aadhaar app on your Android/iOS device from the Play Store/App Store."
    assert page_spam_terms(text) == []


def test_scam_warning_mentioning_apk_is_not_page_spam():
    """digitalindia.gov.in: a public warning about fake KYC APK files."""
    from tools.scoring import page_spam_terms

    assert page_spam_terms("KYC update ke naam par APK file? That's your cue to stop.") == []


def test_context_terms_count_when_gambling_is_present():
    from tools.scoring import page_spam_terms

    assert set(page_spam_terms("Teen Patti real money APK bonus")) >= {"teen patti", "real money", "apk"}


@pytest.mark.parametrize("path", [
    "/gallery/2024/10/bathukamma-celebrations-at-tank-bund/",  # "...s-at-ta..." is not "satta"
    "/news/amara-raja-giga-corridor-divitipall/",  # "...ga-cor..." is not "gacor"
])
def test_url_words_never_straddle_separators(path: str) -> None:
    # Real false alarms from telangana.gov.in's sitemap (14 Dec 2026).
    assert url_score(path).score == 0


@pytest.mark.parametrize("path", [
    "/install/best-online-satta-matka-sites-1.html",
    "/update-satta-matka-r",
    "/lottery/Aviator-Hack-Apk-Daman.html",
    "/slotgacor-maxwin/",
    "/teen-patti-real-cash/",
])
def test_real_spam_paths_still_score(path: str) -> None:
    assert url_score(path).score >= 50
