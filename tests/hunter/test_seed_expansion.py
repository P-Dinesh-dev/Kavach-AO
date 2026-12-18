"""Hunt seeds narrow the hunt instead of replacing it (the "iit" hunt, Dec 2026)."""

from agents.hunter.seeds import KEYWORD_GROUPS, expand_seed, expand_seeds


def test_a_plain_name_becomes_spam_searches_on_official_suffixes():
    qs = expand_seed("iit", 6)
    assert len(qs) == 6
    assert all(q.startswith("iit site:") for q in qs)
    assert qs[0] == f"iit site:ac.in {KEYWORD_GROUPS[0]}"
    assert len({q.split()[1] for q in qs}) >= 4  # several suffixes, not one


def test_a_domain_seed_searches_that_domain_for_each_keyword():
    assert expand_seed("iitb.ac.in", 3) == [f"site:iitb.ac.in {kw}" for kw in KEYWORD_GROUPS[:3]]


def test_a_full_query_runs_as_typed():
    assert expand_seed("site:ac.in casino", 6) == ["site:ac.in casino"]
    assert expand_seed('"iit" rummy', 6) == ['"iit" rummy']


def test_several_seeds_share_the_budget_round_robin():
    qs = expand_seeds(["iit", "nit"], 4)
    assert [q.split()[0] for q in qs] == ["iit", "nit", "iit", "nit"]
    assert expand_seeds([], 4) == []
    assert expand_seed("iit", 0) == []
