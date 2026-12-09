"""Twin Hunter candidate generation: offline, pure functions."""

from __future__ import annotations

from agents.twin_hunter.candidates import (
    brand_token,
    candidate_domains,
    filter_cert_names,
    generate,
    registrable,
)
from agents.twin_hunter.crt import crt_url, parse_crt_json

OFFICIAL = "indiapost.gov.in"


def test_brand_token_handles_official_suffixes():
    assert brand_token("incometax.gov.in") == "incometax"
    assert brand_token("online.ndmc.gov.in") == "ndmc"
    assert brand_token("https://IndiaPost.gov.in/track") == "indiapost"


def test_homoglyph_variants_are_generated():
    names = candidate_domains(OFFICIAL)
    assert "indiap0st.in" in names  # o -> 0
    kinds = {c.label: c.kind for c in generate(OFFICIAL)}
    assert kinds["indiap0st"] == "homoglyph"


def test_rn_for_m_and_1_for_l_homoglyphs():
    assert "rnail" in {c.label for c in generate("mail.gov.in")}  # m -> rn
    labels = {c.label for c in generate("login.gov.in")}
    assert "1ogin" in labels  # l -> 1
    assert "l0gin" in labels  # o -> 0


def test_suffix_words_with_hyphen_and_joined():
    names = set(candidate_domains(OFFICIAL))
    assert "indiapost-refund.in" in names
    assert "indiapostkyc.com" in names
    assert "indiapost-gds.xyz" in names


def test_all_tlds_are_used():
    names = set(candidate_domains(OFFICIAL))
    for tld in (".in", ".com", ".org", ".net", ".online", ".site", ".co.in", ".xyz", ".top"):
        assert f"indiapost{tld}" in names


def test_official_domain_and_subdomains_are_never_candidates():
    names = candidate_domains(OFFICIAL)
    assert OFFICIAL not in names
    assert not any(n.endswith(".gov.in") for n in names)


def test_candidates_are_valid_dns_labels_and_unique():
    names = candidate_domains(OFFICIAL)
    assert len(names) == len(set(names))
    for name in names:
        label = name.split(".")[0]
        assert not label.startswith("-") and not label.endswith("-")
        assert all(ch.isalnum() or ch == "-" for ch in label)


def test_order_is_tld_major_and_limit_caps_the_list():
    names = candidate_domains(OFFICIAL)
    assert names[0] == "indiapost.in"  # exact brand on the most likely TLD comes first
    assert candidate_domains(OFFICIAL, limit=60) == names[:60]
    assert len(candidate_domains(OFFICIAL, limit=5)) == 5


def test_filter_cert_names_drops_official_and_wildcards_and_keeps_lookalikes():
    names = [
        "indiapost.gov.in",
        "*.indiapost.gov.in",
        "track.indiapost.gov.in",
        "indiapost-refund.xyz",
        "login.indiapost-gds.in",
        "www.indiapost-gds.in",
        "other.gov.in",  # official sites that do not contain the brand are dropped
        "unrelated.in",
    ]

    def is_official(domain: str) -> bool:
        return domain.endswith("gov.in")

    kept = filter_cert_names(names, OFFICIAL, is_official)
    assert kept == ["indiapost-refund.xyz", "indiapost-gds.in"]


def test_filter_cert_names_drops_other_official_domains_containing_the_brand():
    kept = filter_cert_names(["indiapost.nic.in", "indiapost-help.in"], OFFICIAL, lambda d: d.endswith("nic.in"))
    assert kept == ["indiapost-help.in"]


def test_registrable_handles_indian_multi_label_suffixes():
    assert registrable("login.indiapost-gds.co.in") == "indiapost-gds.co.in"
    assert registrable("*.a.b.example.com") == "example.com"
    assert registrable("nic.in") == "nic.in"


def test_crt_url_and_json_parsing():
    assert crt_url("incometax") == "https://crt.sh/?q=%25incometax%25&output=json"
    payload = '[{"common_name": "a.in", "name_value": "a.in\\nwww.a.in"}, {"common_name": "a.in", "name_value": "a.in"}]'
    assert parse_crt_json(payload) == ["a.in", "www.a.in"]
    assert parse_crt_json("") == []
