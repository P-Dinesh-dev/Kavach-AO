"""Tests for scripts/requirements_check.py and scripts/make_submission.py (temp directories, offline)."""

from __future__ import annotations

import json
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import make_submission as ms  # noqa: E402
import requirements_check as rc  # noqa: E402


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_has_text_and_has_tests(tmp_path: Path) -> None:
    write(tmp_path, "tools/a.py", "def view_diff(): ...\n")
    write(tmp_path, "tests/t.py", "def test_one(): ...\nasync def test_two(): ...\n")
    assert rc.has_text(tmp_path, "tools/a.py", "def view_diff").status == rc.PASS
    assert rc.has_text(tmp_path, "tools/a.py", "def nope").status == rc.FAIL
    assert rc.has_text(tmp_path, "tools/missing.py", "x").status == rc.FAIL
    assert rc.has_tests(tmp_path, "tests/t.py", "test_one", "test_two", minimum=2).status == rc.PASS
    assert rc.has_tests(tmp_path, "tests/t.py", "test_three").status == rc.FAIL
    assert rc.has_tests(tmp_path, "tests/t.py", minimum=5).status == rc.FAIL


def _report(p: float, r: float, n_spam: int = 50, n_clean: int = 50, mode: str = "real") -> str:
    return json.dumps({
        "mode": mode,
        "split": {"site_overlap_dev_test": 0},
        "test_metrics": {"n_spam": n_spam, "n_clean": n_clean, "precision": p, "recall": r},
        "per_language": {"en": {"n": 100}, "hi": {"n": 0}, "te": {"n": 0}},
    })


def test_classifier_metrics_thresholds(tmp_path: Path) -> None:
    rel = "data/classifier/eval_report.json"
    write(tmp_path, rel, _report(0.92, 0.94))
    assert rc.classifier_metrics(tmp_path).status == rc.PASS
    write(tmp_path, rel, _report(0.89, 0.94))
    assert rc.classifier_metrics(tmp_path).status == rc.FAIL
    write(tmp_path, rel, _report(0.95, 0.84))
    assert rc.classifier_metrics(tmp_path).status == rc.FAIL
    write(tmp_path, rel, _report(0.95, 0.95, n_spam=40))
    assert rc.classifier_metrics(tmp_path).status == rc.FAIL
    write(tmp_path, rel, _report(0.95, 0.95, mode="synthetic"))
    assert rc.classifier_metrics(tmp_path).status == rc.FAIL
    assert rc.classifier_languages(tmp_path).status == rc.PARTIAL


def test_error_review_needs_a_reason_on_every_row(tmp_path: Path) -> None:
    rel = "data/classifier/error_review.csv"
    write(tmp_path, rel, "id,reason\na,because\nb,also\n")
    assert rc.error_review(tmp_path).status == rc.PASS
    write(tmp_path, rel, "id,reason\na,because\nb,\n")
    assert rc.error_review(tmp_path).status == rc.FAIL


def test_locale_parity_detects_a_missing_key(tmp_path: Path) -> None:
    for folder in ("apps/web/locales", "apps/web/locales/admin", "apps/web/locales/screens"):
        for lang in ("en", "te", "hi"):
            write(tmp_path, f"{folder}/{lang}.json", json.dumps({"a": {"b": "1", "c": "2"}, "d": "3"}))
    assert rc.locale_parity(tmp_path).status == rc.PASS
    write(tmp_path, "apps/web/locales/te.json", json.dumps({"a": {"b": "1"}, "d": "3"}))
    result = rc.locale_parity(tmp_path)
    assert result.status == rc.FAIL and "a.c" in result.reason


def test_onboarding_steps_limit(tmp_path: Path) -> None:
    def tsx(n: int) -> str:
        items = "\n".join(f'  {{ title: "t{i}", body: "b{i}" }},' for i in range(n))
        return f"const STEPS: readonly X[] = [\n{items}\n];\n"

    write(tmp_path, "apps/web/components/Onboarding.tsx", tsx(5))
    assert rc.onboarding_steps(tmp_path).status == rc.PASS
    write(tmp_path, "apps/web/components/Onboarding.tsx", tsx(6))
    assert rc.onboarding_steps(tmp_path).status == rc.FAIL


def test_lighthouse_and_scan_time(tmp_path: Path) -> None:
    write(tmp_path, "docs/evidence/LIGHTHOUSE.md", "| `/a` | **100** | x |\n| `/b` | 96 | x |\n")
    assert rc.lighthouse(tmp_path).status == rc.PASS
    write(tmp_path, "docs/evidence/LIGHTHOUSE.md", "| `/a` | **100** | x |\n| `/b` | **89** | x |\n")
    assert rc.lighthouse(tmp_path).status == rc.FAIL
    write(tmp_path, "docs/evidence/SCAN_TIME.md", "| u | quick | 107.03 s | yes |\n| u | deep | 174.66 s | no |\n")
    assert rc.scan_time(tmp_path).status == rc.PASS
    write(tmp_path, "docs/evidence/SCAN_TIME.md", "| u | quick | 121.00 s | no |\n")
    assert rc.scan_time(tmp_path).status == rc.FAIL


def test_coverage_gate(tmp_path: Path) -> None:
    write(tmp_path, "pyproject.toml", "[tool.coverage.report]\nfail_under = 60\n")
    assert all(c.status == rc.PASS for c in rc.coverage(tmp_path))
    write(tmp_path, "pyproject.toml", "[tool.coverage.report]\nfail_under = 40\n")
    assert rc.coverage(tmp_path)[0].status == rc.FAIL
    write(tmp_path, "pyproject.toml", "[tool.coverage.report]\nfail_under = 60\n")
    write(tmp_path, "reports/coverage.xml", '<coverage line-rate="0.5">')
    assert any(c.status == rc.FAIL for c in rc.coverage(tmp_path))


def fake_key() -> str:
    return "gsk_" + "a1B2c3D4e5F6g7H8i9J0k1L2"


def test_secret_patterns_find_planted_secrets_only() -> None:
    assert rc.scan_text_for_secrets(f'KEY = "{fake_key()}"')
    assert rc.scan_text_for_secrets("x = 'AIza" + "A" * 35 + "'")
    assert rc.scan_text_for_secrets("-----" + "BEGIN RSA PRIVATE KEY-----")
    assert rc.scan_text_for_secrets('api_key: "' + "0123456789abcdef" * 2 + '"')
    assert not rc.scan_text_for_secrets("a normal sentence about keys and tokens, commit " + "ab12" * 10)


def test_no_secrets_and_gitignore_on_a_temp_repo(tmp_path: Path) -> None:
    write(tmp_path, ".gitignore", ".env\n.env.*\n")
    write(tmp_path, "src/a.py", "print('hi')\n")
    assert rc.no_secrets(tmp_path).status == rc.PASS
    assert rc.gitignore_env(tmp_path).status == rc.PASS
    write(tmp_path, "src/leak.py", f"K = '{fake_key()}'\n")
    assert rc.no_secrets(tmp_path).status == rc.FAIL
    write(tmp_path, ".gitignore", "*.log\n")
    assert rc.gitignore_env(tmp_path).status == rc.FAIL


def test_requirement_status_aggregation() -> None:
    r = rc.Requirement("X", "t", [rc.ok("a"), rc.part("b")])
    assert r.status == rc.PARTIAL
    r.checks.append(rc.bad("c"))
    assert r.status == rc.FAIL
    assert rc.Requirement("Y", "t", []).status == rc.FAIL


def test_empty_repo_fails_and_markdown_has_a_timestamp(tmp_path: Path) -> None:
    out = tmp_path / "SCORECARD.md"
    fixed = datetime(2026, 12, 19, 10, 30, tzinfo=UTC)
    code = rc.main(["--root", str(tmp_path), "--markdown", str(out), "--no-colour"], now=lambda: fixed)
    assert code == 1
    text = out.read_text(encoding="utf-8")
    assert "2026-12-19 10:30 UTC" in text and "| **R1.1**" in text and "FAIL" in text


def test_every_requirement_id_is_present() -> None:
    ids = [r.rid for r in rc.build(Path("."))]
    assert ids[:2] == ["R1.1", "R1.2"] and "R5.5" in ids and ids[-4:] == ["NFR.1", "NFR.2", "NFR.3", "NFR.4"]
    assert len(ids) == len(set(ids)) == 32


# ---- make_submission


@pytest.mark.parametrize(
    ("rel", "excluded"),
    [
        ("apps/web/node_modules/x/index.js", True),
        ("apps/web/.next/cache/a", True),
        ("agents/__pycache__/a.pyc", True),
        ("data/cache/a.json", True),
        ("data/classifier/eval_report.json", False),
        ("data/models/m.joblib", True),
        ("reports/coverage.xml", True),
        ("submission/a.zip", True),
        (".env", True),
        (".env.cloud", True),
        (".env.logins", True),
        (".env.example", False),
        (".env.cloud.example", False),
        ("certs/server.pem", True),
        ("secrets/id.key", True),
        (".coverage", True),
        ("docs/reports_overview.md", False),
        ("src/venv_notes.md", False),
        ("a/.venv/lib/x.py", True),
    ],
)
def test_exclusion_rules(rel: str, excluded: bool) -> None:
    assert ms.is_excluded(rel) is excluded


def test_forbidden_words_always_include_the_owner_name(monkeypatch: pytest.MonkeyPatch) -> None:
    words = ms.forbidden_words("Alpha, beta", "gamma,ALPHA")
    assert ms.ALWAYS_FORBIDDEN[0] in words
    assert [w.lower() for w in words].count("alpha") == 1 and "gamma" in words


def make_repo(root: Path) -> None:
    write(root, "README.md", "hello\n")
    write(root, "src/a.py", "x = 1\n")
    write(root, ".env", "SECRET=1\n")
    write(root, "data/cache/c.json", "{}\n")
    write(root, ".git/HEAD", "ref: refs/heads/main\n")
    write(root, ".git/config", "[core]\n")
    write(root, ".git/objects/ab/cdef", "compressed " + fake_key())


def test_zip_includes_git_and_excludes_junk_and_scans_clean(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    make_repo(repo)
    out = tmp_path / "out"
    assert ms.main(["--root", str(repo), "--out-dir", str(out)]) == 0
    names = zipfile.ZipFile(out / "HWA26-9NWF_code.zip").namelist()
    prefix = "HWA26-9NWF_code/"
    assert prefix + "README.md" in names and prefix + ".git/HEAD" in names
    assert prefix + ".git/objects/ab/cdef" in names  # included, but not content-scanned
    assert prefix + ".env" not in names and prefix + "data/cache/c.json" not in names


def test_secret_aborts_with_no_zip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "repo"
    make_repo(repo)
    write(repo, "src/leak.py", f"K = '{fake_key()}'\n")
    out = tmp_path / "out"
    assert ms.main(["--root", str(repo), "--out-dir", str(out)]) == 2
    assert not (out / "HWA26-9NWF_code.zip").exists()
    err = capsys.readouterr().err
    assert "src/leak.py:1" in err and fake_key() not in err


def test_forbidden_word_in_content_and_name_aborts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    make_repo(repo)
    write(repo, "docs/note.md", "written by Zorblax\n")
    monkeypatch.setenv("KAVACH_FORBID_WORDS", "zorblax")
    assert ms.main(["--root", str(repo), "--out-dir", str(tmp_path / "o1")]) == 2
    monkeypatch.delenv("KAVACH_FORBID_WORDS")
    assert ms.main(["--root", str(repo), "--out-dir", str(tmp_path / "o2")]) == 0
    write(repo, "src/" + ms.ALWAYS_FORBIDDEN[0] + ".txt", "x\n")
    assert ms.main(["--root", str(repo), "--out-dir", str(tmp_path / "o3")]) == 2


def test_docs_pdf_is_copied_and_dry_run_writes_nothing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    make_repo(repo)
    pdf = tmp_path / "mine.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    out = tmp_path / "out"
    assert ms.main(["--root", str(repo), "--out-dir", str(out), "--dry-run", "--docs-pdf", str(pdf)]) == 0
    assert not out.exists()
    assert ms.main(["--root", str(repo), "--out-dir", str(out), "--docs-pdf", str(pdf)]) == 0
    assert (out / "HWA26-9NWF_docs.pdf").read_bytes() == pdf.read_bytes()
    assert ms.main(["--root", str(repo), "--out-dir", str(out), "--docs-pdf", str(tmp_path / "no.pdf")]) == 1


def test_missing_git_folder_is_an_error(tmp_path: Path) -> None:
    write(tmp_path, "a.txt", "x\n")
    assert ms.main(["--root", str(tmp_path), "--out-dir", str(tmp_path / "o")]) == 1
