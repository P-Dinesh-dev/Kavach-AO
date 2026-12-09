"""CLI replay and printer, Telegram alerts, and STIX quoting. Offline (respx mocks Telegram)."""

from __future__ import annotations

import io
import json
import uuid

import pytest
import respx
import stix2
from httpx import Response

from agents.core import Finding
from agents.core.events import Event
from apps.api.kavach_api import alerts, cli
from apps.api.kavach_api.sinks import ReplayRecorder
from apps.api.kavach_api.stix import to_stix


@pytest.fixture
def cli_settings(settings, monkeypatch):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    return settings


def test_replay_prints_recorded_events_in_agent_format(cli_settings, capsys) -> None:
    sid = str(uuid.uuid4())
    rec = ReplayRecorder(cli_settings.replay_dir)
    events = [
        Event(scan_id=sid, agent="chameleon", type="step", message="Opening the page as Googlebot"),
        Event(scan_id=sid, agent="chameleon", type="cursor", message="", data={"x": 1, "y": 2}),
        Event(scan_id=sid, agent="chameleon", type="finding", message="Cloaking found", data={"severity": 90}),
        Event(scan_id=sid, agent="orchestrator", type="status", message="done", data={"state": "done"}),
    ]
    import asyncio

    async def write() -> None:
        for ev in events:
            await rec(ev)
        rec.close_all()

    asyncio.run(write())

    code = cli.main(["replay", sid, "--no-delay"])
    out = capsys.readouterr().out.splitlines()
    assert code == 0
    assert out[0] == "[chameleon] Opening the page as Googlebot"
    assert out[1] == "[chameleon] Cloaking found (severity 90)"
    assert out[2] == "[orchestrator] done"
    assert len(out) == 3  # cursor events are not printed


def test_replay_missing_file_and_bad_id(cli_settings, capsys) -> None:
    assert cli.main(["replay", str(uuid.uuid4()), "--no-delay"]) == 1
    assert cli.main(["replay", "not-a-uuid", "--no-delay"]) == 2


def test_console_printer_colours_per_agent_only_on_a_terminal() -> None:
    ev = Event(scan_id=str(uuid.uuid4()), agent="librarian", type="step", message="Searching")
    plain = cli.ConsolePrinter(stream=io.StringIO(), colour=False)
    coloured = cli.ConsolePrinter(stream=io.StringIO(), colour=True)
    assert plain.line(ev) == "[librarian] Searching"
    assert coloured.line(ev).startswith("\033[35m[librarian]")


def test_console_printer_skips_noisy_event_types() -> None:
    printer = cli.ConsolePrinter(stream=io.StringIO(), colour=False)
    assert printer.line(Event(scan_id="s", agent="a", type="click", message="x")) is None


async def test_notify_is_a_no_op_without_telegram_config(settings) -> None:
    assert await alerts.notify({"level": "red"}, {"domain": "x.gov.in"}, settings=settings) is False


async def test_notify_sends_one_telegram_message_when_configured(settings) -> None:
    configured = settings.model_copy(update={"telegram_bot_token": "T0KEN", "telegram_chat_id": "42"})
    with respx.mock(assert_all_called=True) as mock:
        route = mock.post("https://api.telegram.org/botT0KEN/sendMessage").mock(
            return_value=Response(200, json={"ok": True})
        )
        sent = await alerts.notify(
            {"level": "red", "risk_score": 88, "headline": "Casino spam"},
            {"id": "scan-1", "domain": "x.gov.in"},
            settings=configured,
        )
    assert sent is True
    body = route.calls[0].request.read().decode()
    assert "x.gov.in is red" in body and "Casino spam" in body


async def test_notify_failure_is_logged_not_raised(settings) -> None:
    configured = settings.model_copy(update={"telegram_bot_token": "T0KEN", "telegram_chat_id": "42"})
    with respx.mock as mock:
        mock.post("https://api.telegram.org/botT0KEN/sendMessage").mock(return_value=Response(500))
        assert await alerts.notify({"level": "red"}, {"domain": "x.gov.in"}, settings=configured) is False


def test_stix_bundle_escapes_quotes_and_validates() -> None:
    scan = {"id": str(uuid.uuid4()), "headline": "Hacked"}
    findings = [
        {"kind": "injected_spam", "url": "https://x.gov.in/a'b\\c", "created_at": None},
        {"kind": "clean", "url": "https://ok.gov.in/", "created_at": None},
    ]
    bundle = to_stix(scan, findings)
    parsed = stix2.parse(json.dumps(bundle), allow_custom=False)
    indicators = [o for o in parsed.objects if o.type == "indicator"]
    assert len(indicators) == 2  # one URL indicator and one domain indicator
    url_ind = next(o for o in indicators if "url:value" in o.pattern)
    assert url_ind.pattern == "[url:value = 'https://x.gov.in/a\\'b\\\\c']"
    assert not any("ok.gov.in" in o.pattern for o in indicators)  # clean findings are not indicators


def test_stix_bundle_for_a_scan_without_confirmed_findings_still_validates() -> None:
    bundle = to_stix({"id": str(uuid.uuid4()), "headline": "clean"}, [])
    parsed = stix2.parse(json.dumps(bundle), allow_custom=False)
    assert any(o.type == "report" for o in parsed.objects)


def test_stix_accepts_finding_objects_too() -> None:
    f = Finding(agent="chameleon", kind="redirect_hijack", severity=80, summary="x", url="https://h.gov.in/")
    bundle = to_stix({"id": str(uuid.uuid4())}, [f])
    assert any(
        o["type"] == "indicator" and "h.gov.in" in o["pattern"] for o in bundle["objects"]
    )
