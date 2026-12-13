"""Campaign grouping: pure functions, no network, no database."""

from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from apps.api.kavach_api.campaigns import build_campaigns, is_public_host, spam_hosts

KOHINOOR = "https://library.kohinoor.edu.in/"
UNITED = "https://uniteduniversity.edu.in/"
PUPEX = "https://www.pupexamination.ac.in/"
SPAM_A = "https://dh91t.inonline.games/"
SPAM_B = "https://rs9-in.rs9uniors.com/en/casino"


def _finding(url: str, kind: str = "redirect_hijack", chain: list[str] | None = None,
             summary: str = "Visitors from Google are sent to a casino site.") -> dict[str, Any]:
    hops = [{"url": url}, *({"url": hop} for hop in (chain or []))]
    return {
        "id": 1,
        "scan_id": "00000000-0000-0000-0000-000000000001",
        "agent": "chameleon",
        "kind": kind,
        "severity": 90,
        "summary": summary,
        "url": url,
        "data": {"profiles": {"mobile_google": {"redirect_chain": hops}}},
        "created_at": datetime(2026, 12, 10, tzinfo=UTC),
    }


def _three_victims() -> list[dict[str, Any]]:
    chain = [SPAM_A, SPAM_B]
    return [
        _finding(KOHINOOR, chain=chain),
        _finding(UNITED, chain=chain, summary="Redirects to https://rs9-in.rs9uniors.com/en/casino"),
        _finding(PUPEX, chain=chain),
    ]


def test_spam_hosts_finds_the_casino_hosts_only() -> None:
    assert spam_hosts(_finding(KOHINOOR, chain=[SPAM_A, SPAM_B])) == {
        "dh91t.inonline.games",
        "rs9-in.rs9uniors.com",
    }


def test_benign_official_and_own_hosts_are_excluded() -> None:
    finding = _finding(
        KOHINOOR,
        chain=[
            "https://www.googletagmanager.com/gtag/js?id=1",
            "https://fonts.googleapis.com/css",
            "https://cdnjs.cloudflare.com/ajax/libs/x.js",
            "https://www.mha.gov.in/notice",
            "https://library.kohinoor.edu.in/login",
            "https://www.kohinoor.edu.in/",
            SPAM_A,
        ],
        summary="Source: https://wa.me/919999999999 and https://www.youtube.com/watch",
    )
    assert spam_hosts(finding) == {"dh91t.inonline.games"}


def test_www_prefix_does_not_split_a_host() -> None:
    finding = _finding(KOHINOOR, chain=["https://www.rs9uniors.com/a", "https://rs9uniors.com/b"])
    assert spam_hosts(finding) == {"rs9uniors.com"}


def test_three_victims_on_the_same_spam_hosts_make_one_campaign() -> None:
    result = build_campaigns(_three_victims())

    assert len(result["campaigns"]) == 1
    campaign = result["campaigns"][0]
    assert campaign["id"] == 1
    assert campaign["victims"] == sorted([
        "library.kohinoor.edu.in", "uniteduniversity.edu.in", "www.pupexamination.ac.in",
    ])
    assert campaign["spam_hosts"] == ["dh91t.inonline.games", "rs9-in.rs9uniors.com"]
    assert campaign["findings"] == 3
    assert campaign["label"] == "dh91t.inonline.games network"  # tie on count, so the name breaks it


def test_graph_nodes_and_edges_for_the_campaign() -> None:
    graph = build_campaigns(_three_victims())["graph"]

    victims = [n for n in graph["nodes"] if n["type"] == "victim"]
    spams = [n for n in graph["nodes"] if n["type"] == "spam"]
    assert len(victims) == 3 and len(spams) == 2
    assert all(n["campaign"] == 1 for n in graph["nodes"])
    assert {n["id"]: n["count"] for n in spams} == {
        "spam:dh91t.inonline.games": 3,
        "spam:rs9-in.rs9uniors.com": 3,
    }

    assert len(graph["edges"]) == 6  # 3 victims x 2 spam hosts
    edge = next(e for e in graph["edges"] if e["id"] == "victim:library.kohinoor.edu.in->spam:dh91t.inonline.games")
    assert edge["source"] == "victim:library.kohinoor.edu.in"
    assert edge["target"] == "spam:dh91t.inonline.games"
    assert edge["kinds"] == ["redirect_hijack"]
    assert edge["weight"] == 1


def test_one_victim_is_not_a_campaign() -> None:
    result = build_campaigns([_finding(KOHINOOR, chain=[SPAM_A])])

    assert result["campaigns"] == []
    spam = next(n for n in result["graph"]["nodes"] if n["type"] == "spam")
    assert spam["campaign"] is None
    assert spam["count"] == 1


def test_victim_with_only_benign_links_has_no_spam_nodes() -> None:
    result = build_campaigns([_finding(KOHINOOR, chain=["https://www.googletagmanager.com/x"], summary="")])

    assert result["campaigns"] == []
    assert [n["type"] for n in result["graph"]["nodes"]] == ["victim"]
    assert result["graph"]["edges"] == []


def test_two_campaigns_are_numbered_largest_first() -> None:
    other = "https://other.example.gov.in/"  # official victim, so it is a victim node
    findings = _three_victims() + [
        _finding("https://college-a.ac.in/", chain=["https://slots.example-bet.org/"]),
        _finding("https://college-b.ac.in/", chain=["https://slots.example-bet.org/"]),
        _finding(other, chain=["https://lone.example-lone.net/"]),  # single victim: no campaign
    ]
    result = build_campaigns(findings)

    assert [c["id"] for c in result["campaigns"]] == [1, 2]
    assert len(result["campaigns"][0]["victims"]) == 3
    assert len(result["campaigns"][1]["victims"]) == 2
    campaign_of = {n["id"]: n["campaign"] for n in result["graph"]["nodes"]}
    assert campaign_of["victim:college-a.ac.in"] == 2
    assert campaign_of["spam:slots.example-bet.org"] == 2
    assert campaign_of["victim:other.example.gov.in"] is None
    assert campaign_of["spam:lone.example-lone.net"] is None


def test_grouping_does_not_depend_on_input_order() -> None:
    findings = _three_victims() + [_finding("https://college-a.ac.in/", chain=["https://slots.example-bet.org/"]),
                                   _finding("https://college-b.ac.in/", chain=["https://slots.example-bet.org/"])]
    first = build_campaigns(findings)
    shuffled = findings[:]
    random.Random(7).shuffle(shuffled)
    second = build_campaigns(shuffled)

    first.pop("generated_at")
    second.pop("generated_at")
    assert first == second


def test_empty_input_gives_an_empty_response_with_a_timestamp() -> None:
    result = build_campaigns([])

    assert result["campaigns"] == []
    assert result["graph"] == {"nodes": [], "edges": []}
    assert datetime.fromisoformat(result["generated_at"]).tzinfo is not None


def test_finding_without_a_url_is_skipped() -> None:
    finding = _finding(KOHINOOR, chain=[SPAM_A])
    finding["url"] = None
    result = build_campaigns([finding])

    assert result["graph"] == {"nodes": [], "edges": []}


def test_lab_targets_ip_addresses_and_url_fragments_are_left_out() -> None:
    lab = _finding("http://127.0.0.1:8088/cloak", chain=["http://lab.kavach.test:8088/casino"])
    cut = _finding(KOHINOOR, chain=[SPAM_A], summary="Sent to https://ww")
    result = build_campaigns([lab, cut])
    labels = {n["label"] for n in result["graph"]["nodes"]}
    assert "127.0.0.1" not in labels
    assert "lab.kavach.test" not in labels
    assert "ww" not in labels
    assert spam_hosts(cut) == {"dh91t.inonline.games"}


def test_is_public_host() -> None:
    assert is_public_host("rs9-in.rs9uniors.com")
    assert is_public_host("www.telangana.gov.in")
    for bad in ("ww", "127.0.0.1", "localhost", "lab.kavach.test", "", None, "x.local"):
        assert not is_public_host(bad)
