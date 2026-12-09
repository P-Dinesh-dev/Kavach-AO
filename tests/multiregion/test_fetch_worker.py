"""Fetch worker tests: token auth (401 / 200), health, URL check. Offline: tools.http.fetch is patched.

Run with:  scripts/py -m pytest tests/multiregion -q
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tools.models import FetchResult

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "worker-test-token"


def load_app():
    spec = importlib.util.spec_from_file_location("fetch_worker_app", ROOT / "infra" / "fetch-worker" / "app.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FETCH_WORKER_TOKEN", TOKEN)
    monkeypatch.setenv("WORKER_REGION", "test-region")

    async def fake_fetch(url: str, profile: str = "desktop", **kw) -> FetchResult:
        return FetchResult(url=url, profile=profile, final_url=url, status=200, html="<html>ok</html>", title="ok")

    monkeypatch.setattr("tools.http.fetch", fake_fetch)
    return TestClient(load_app())


BODY = {"url": "https://example.gov.in/", "profile": "mobile_google"}


def test_fetch_without_token_is_401(client):
    assert client.post("/fetch", json=BODY).status_code == 401


def test_fetch_with_wrong_token_is_401(client):
    r = client.post("/fetch", json=BODY, headers={"X-Kavach-Token": "nope"})
    assert r.status_code == 401


def test_fetch_with_empty_token_header_is_401(client):
    assert client.post("/fetch", json=BODY, headers={"X-Kavach-Token": ""}).status_code == 401


def test_fetch_with_right_token_returns_fetch_result(client):
    r = client.post("/fetch", json=BODY, headers={"X-Kavach-Token": TOKEN})
    assert r.status_code == 200
    data = r.json()
    assert data["url"] == BODY["url"]
    assert data["profile"] == "mobile_google"
    assert data["status"] == 200


def test_no_configured_token_refuses_everything(monkeypatch):
    monkeypatch.delenv("FETCH_WORKER_TOKEN", raising=False)
    client = TestClient(load_app())
    assert client.post("/fetch", json=BODY, headers={"X-Kavach-Token": ""}).status_code == 401


def test_non_http_url_is_rejected_even_with_token(client):
    r = client.post("/fetch", json={"url": "file:///etc/passwd"}, headers={"X-Kavach-Token": TOKEN})
    assert r.status_code == 400


def test_health_reports_region_without_token(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"region": "test-region", "ok": True}
