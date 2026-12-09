import json

import pytest

from evals.dataset import DATASET_PATH, REQUIRED_FIELDS, load, validate_record


def _valid(**overrides):
    rec = {
        "id": "x-1",
        "url": "https://example.gov.in/",
        "domain": "example.gov.in",
        "label": "compromised",
        "kind": "injected_spam",
        "source": "test",
        "checked": "2026-12-09",
        "notes": "n",
    }
    rec.update(overrides)
    return rec


def test_shipped_dataset_is_valid_and_covers_the_brief():
    items = load(DATASET_PATH)
    ids = [i.id for i in items]
    assert len(ids) == len(set(ids))
    assert len(items) >= 15
    labels = {i.label for i in items}
    assert labels == {"compromised", "clean"}
    # The four live cases from HANDOVER.md section 5 are present as compromised.
    live = {i.domain for i in items if i.label == "compromised" and i.source.startswith("HANDOVER")}
    assert live == {"sujogportal.odisha.gov.in", "online.ndmc.gov.in", "klscollege.ac.in", "kbpcoes.edu.in"}
    # Lab cases use the compose-network hostname.
    assert any(i.url.startswith("http://127.0.0.1:8088/") and i.label == "compromised" for i in items)


def test_every_raw_line_parses_as_json():
    for raw in DATASET_PATH.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            json.loads(raw)


def test_valid_record_has_no_errors():
    assert validate_record(_valid()) == []
    assert validate_record(_valid(label="clean", kind=None)) == []


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"label": "suspicious"}, "label"),
        ({"label": "compromised", "kind": None}, "needs kind"),
        ({"label": "compromised", "kind": "dangling_subdomain"}, "needs kind"),
        ({"label": "clean", "kind": "cloaking"}, "clean item must have kind null"),
        ({"checked": "2026-13-01"}, "not a real date"),
        ({"checked": "06/12/2026"}, "YYYY-MM-DD"),
        ({"url": "ftp://example.gov.in/"}, "http"),
        ({"notes": ""}, "notes"),
    ],
)
def test_invalid_values_are_reported(overrides, fragment):
    errors = validate_record(_valid(**overrides))
    assert errors, overrides
    assert any(fragment in e for e in errors), errors


def test_missing_and_unknown_fields_are_reported():
    rec = _valid()
    del rec["source"]
    rec["surprise"] = 1
    errors = validate_record(rec)
    assert any("missing" in e and "source" in e for e in errors)
    assert any("unknown fields" in e for e in errors)


def test_non_object_record_is_reported():
    assert validate_record(["not", "a", "dict"], 3) == ["line 3: record is not a JSON object"]


def test_load_reports_every_problem_at_once(tmp_path):
    path = tmp_path / "bad.jsonl"
    lines = [
        json.dumps(_valid()),
        json.dumps(_valid(label="nope")),  # bad label
        "{not json",  # parse error
        json.dumps(_valid()),  # duplicate id of line 1
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        load(path)
    msg = str(exc.value)
    assert "line 2" in msg and "label" in msg
    assert "line 3" in msg and "invalid JSON" in msg
    assert "duplicate id 'x-1'" in msg


def test_load_accepts_a_clean_file(tmp_path):
    path = tmp_path / "ok.jsonl"
    path.write_text(json.dumps(_valid()) + "\n\n" + json.dumps(_valid(id="x-2", label="clean", kind=None)) + "\n", encoding="utf-8")
    items = load(path)
    assert [i.id for i in items] == ["x-1", "x-2"]
    assert all(set(REQUIRED_FIELDS) <= set(vars(i)) for i in items)
