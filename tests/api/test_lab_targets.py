import pytest

from agents.core.settings import get_settings
from apps.api.kavach_api.orchestrator import normalize_target


@pytest.fixture
def lab_mode(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("ALLOW_LAB_TARGETS", "true")
    yield
    get_settings.cache_clear()


def test_ip_rejected_by_default(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("ALLOW_LAB_TARGETS", "false")
    with pytest.raises(ValueError):
        normalize_target("http://127.0.0.1:8088/")
    get_settings.cache_clear()


def test_lab_targets_allowed_in_lab_mode(lab_mode):
    assert normalize_target("http://127.0.0.1:8088/") == ("http://127.0.0.1:8088/", "127.0.0.1")
    assert normalize_target("http://lab.kavach.test:8088/")[1] == "lab.kavach.test"


def test_public_ip_still_rejected_in_lab_mode(lab_mode):
    with pytest.raises(ValueError):
        normalize_target("http://8.8.8.8/")
