"""Campaign analyst: offline clustering, outbound merge, graph shape, DB sync (fake connection), CLI."""

from __future__ import annotations

import json

import pytest

import agents.campaign.analyst as analyst
from agents.campaign.__main__ import main as campaign_main
from agents.campaign.analyst import build_campaigns, cluster_pages, infra_graph, merge_by_outbound
from agents.core import FakeLLM

SPAM_TEXT = "Slot gacor maxwin hari ini, daftar situs slot88 terpercaya dan bonus cashback mingguan"
NEWS_TEXT = "Notice for students: the admission form for the 2026 session is available at the office"


def _page(url: str, domain: str, text: str, outbound: list[str], title: str = "") -> dict:
    return {
        "url": url,
        "domain": domain,
        "title": title or text[:20],
        "text_excerpt": text,
        "outbound_domains": outbound,
    }


class VectorLLM(FakeLLM):
    """Embeds by a lookup table keyed on the page text, so the test controls the geometry exactly."""

    def __init__(self, table: dict[str, list[float]]):
        super().__init__()
        self.table = table

    async def embed(self, texts):  # type: ignore[override]
        return [self.table[_key(t, self.table)] for t in texts]


def _key(text: str, table: dict[str, list[float]]) -> str:
    for key in table:
        if key in text:
            return key
    raise KeyError(text)


def _template_pages() -> list[dict]:
    """Template A: three hacked college sites with the same slot spam, linking to x-gacor and y-slot.
    Template B: two sites with a different spam template, linking to nothing shared with A."""
    return [
        _page("https://a1.example.edu.in/x", "a1.example.edu.in", SPAM_TEXT + " A1", ["x-gacor.com", "y-slot.net"]),
        _page("https://a2.example.edu.in/x", "a2.example.edu.in", SPAM_TEXT + " A2", ["x-gacor.com", "y-slot.net"]),
        _page("https://a3.example.edu.in/x", "a3.example.edu.in", SPAM_TEXT + " A3", ["x-gacor.com"]),
        _page("https://b1.example.ac.in/x", "b1.example.ac.in", "rummy real money bonus BX1", ["rummy-cash.top"]),
        _page("https://b2.example.ac.in/x", "b2.example.ac.in", "rummy real money bonus BX2", ["rummy-cash.top"]),
        _page("https://n1.example.ac.in/x", "n1.example.ac.in", NEWS_TEXT, []),
    ]


def _table() -> dict[str, list[float]]:
    # A pages nearly identical, B pages a different template, N orthogonal.
    return {
        "A1": [1.0, 0.0, 0.0], "A2": [0.99, 0.01, 0.0], "A3": [0.98, 0.0, 0.02],
        "BX1": [0.0, 1.0, 0.0], "BX2": [0.0, 0.99, 0.02],
        "Notice": [0.0, 0.0, 1.0],
    }


async def test_near_duplicate_templates_cluster_together_and_apart():
    pages = _template_pages()
    llm = VectorLLM(_table())
    campaigns = await build_campaigns(pages, llm, threshold=0.25)
    sizes = sorted(c["size"] for c in campaigns)
    assert sizes == [1, 2, 3]
    by_size = {c["size"]: c for c in campaigns}
    assert set(by_size[3]["page_urls"]) == {p["url"] for p in pages[:3]}
    assert set(by_size[2]["page_urls"]) == {p["url"] for p in pages[3:5]}


async def test_clusters_sharing_two_outbound_domains_are_merged():
    pages = _template_pages()
    # Make template B link to the same two spam domains as template A: they are one operator.
    pages[3]["outbound_domains"] = ["x-gacor.com", "y-slot.net"]
    pages[4]["outbound_domains"] = ["x-gacor.com", "y-slot.net", "rummy-cash.top"]
    campaigns = await build_campaigns(pages, VectorLLM(_table()), threshold=0.25)
    merged = [c for c in campaigns if c["size"] == 5]
    assert len(merged) == 1
    assert set(merged[0]["outbound_domains"]) >= {"x-gacor.com", "y-slot.net"}
    assert "links to x-gacor.com, y-slot.net" in merged[0]["label"]
    assert [c["size"] for c in campaigns] == [5, 1]


def test_one_shared_outbound_domain_is_not_enough_to_merge():
    groups = [[0, 1], [2, 3]]
    outbound = [{"x.com", "a.com"}, {"x.com", "a.com"}, {"x.com"}, {"x.com"}]
    assert merge_by_outbound(groups, outbound) == [[0, 1], [2, 3]]  # only 'x.com' is shared between groups

    outbound[2] = {"x.com", "a.com"}
    merged = merge_by_outbound(groups, outbound)
    assert merged == [[0, 1, 2, 3]]


def test_common_hosts_do_not_link_unrelated_campaigns():
    pages = [
        _page("https://p1.example.in/", "p1.example.in", "alpha", ["google.com", "youtube.com"]),
        _page("https://p2.example.in/", "p2.example.in", "beta", ["google.com", "youtube.com"]),
    ]
    # Both share only common hosts (ignored), so they stay separate clusters when embeddings differ.
    groups = cluster_pages([[1.0, 0.0], [0.0, 1.0]], threshold=0.25)
    assert len(groups) == 2
    merged = merge_by_outbound(groups, [set(), set()])
    assert len(merged) == 2
    assert infra_graph(pages)["edges"] == []


async def test_empty_input_and_single_page():
    assert await build_campaigns([], FakeLLM()) == []
    one = await build_campaigns([_page("https://a.gov.in/", "a.gov.in", SPAM_TEXT, [])], FakeLLM())
    assert len(one) == 1 and one[0]["size"] == 1


def test_infra_graph_is_react_flow_shaped():
    pages = _template_pages()
    graph = infra_graph(pages)
    assert set(graph) == {"nodes", "edges"}
    node_ids = {n["id"] for n in graph["nodes"]}
    assert {p["domain"] for p in pages} <= node_ids
    assert {"x-gacor.com", "y-slot.net", "rummy-cash.top"} <= node_ids
    for node in graph["nodes"]:
        assert set(node) >= {"id", "type", "position", "data"}
        assert set(node["position"]) == {"x", "y"}
    victim = next(n for n in graph["nodes"] if n["id"] == "a1.example.edu.in")
    assert victim["type"] == "victim"
    spam = next(n for n in graph["nodes"] if n["id"] == "x-gacor.com")
    assert spam["type"] == "spam"
    edge = next(e for e in graph["edges"] if e["id"] == "a1.example.edu.in->x-gacor.com")
    assert edge["source"] == "a1.example.edu.in" and edge["target"] == "x-gacor.com"
    assert edge["data"]["count"] == 1
    assert all(e["source"] in node_ids and e["target"] in node_ids for e in graph["edges"])


class FakeConn:
    """Records SQL; returns canned rows. Enough for sync_from_db."""

    def __init__(self, rows):
        self.rows = rows
        self.statements: list[tuple[str, tuple]] = []
        self.closed = False
        self._ids = iter(range(1, 100))

    async def fetch(self, sql, *args):
        self.statements.append((sql, args))
        return self.rows

    async def execute(self, sql, *args):
        self.statements.append((sql, args))

    async def fetchval(self, sql, *args):
        self.statements.append((sql, args))
        return next(self._ids)

    def transaction(self):
        conn = self

        class _Tx:
            async def __aenter__(self):
                conn.statements.append(("BEGIN", ()))

            async def __aexit__(self, *exc):
                conn.statements.append(("COMMIT", ()))

        return _Tx()

    async def close(self):
        self.closed = True


async def test_sync_from_db_embeds_missing_rows_and_writes_campaigns(monkeypatch):
    pages = _template_pages()
    rows = []
    for i, p in enumerate(pages, start=1):
        vector = _table()[_key(p["text_excerpt"], _table())]
        embedding = None if i == 1 else "[" + ",".join(str(v) for v in vector) + "]"
        rows.append({"id": i, **p, "embedding": embedding})
    conn = FakeConn(rows)

    async def fake_connect(url):
        assert url == "postgresql://example"
        return conn

    monkeypatch.setattr(analyst, "_connect", fake_connect)
    llm = VectorLLM(_table())

    campaigns = await analyst.sync_from_db("postgresql://example", llm)

    assert conn.closed
    sqls = [s for s, _ in conn.statements]
    assert any("set embedding = $1::vector" in s for s in sqls)  # the null embedding was computed and stored
    assert "delete from campaigns" in sqls
    assert any("insert into campaigns" in s for s in sqls)
    assert any("set campaign_id = $1" in s for s in sqls)
    assert sqls.index("BEGIN") < sqls.index("COMMIT")
    assert sorted(c["size"] for c in campaigns) == [1, 2, 3]


def test_cli_dry_run_prints_clusters_from_json(tmp_path, capsys):
    pages = _template_pages()
    table = _table()
    for p in pages:
        p["embedding"] = table[_key(p["text_excerpt"], table)]
    path = tmp_path / "pages.json"
    path.write_text(json.dumps(pages), encoding="utf-8")

    code = campaign_main(["--dry-run", "--pages", str(path)])

    out = capsys.readouterr().out
    assert code == 0
    assert "[3 page(s)]" in out
    assert "a1.example.edu.in" in out
    assert "3 campaign(s)" in out


def test_cli_without_database_url_refuses(monkeypatch, capsys):
    from agents.core import Settings

    monkeypatch.setattr("agents.core.get_settings", lambda: Settings(database_url=""))
    assert campaign_main([]) == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err


@pytest.mark.parametrize("threshold", [0.05, 0.5])
async def test_threshold_is_configurable(threshold):
    pages = _template_pages()
    campaigns = await build_campaigns(pages, VectorLLM(_table()), threshold=threshold)
    assert sum(c["size"] for c in campaigns) == len(pages)
