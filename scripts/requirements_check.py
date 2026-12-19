"""Requirement scorecard: checks every hackathon requirement against the repo and its committed evidence.

Offline, standard library only, a few seconds. It never calls the network. The only subprocess is a
read-only `git ls-files` (used to list tracked files for the secret scan).

    bash scripts/py scripts/requirements_check.py
    bash scripts/py scripts/requirements_check.py --markdown docs/evidence/SCORECARD.md

Exit code 0 when no requirement is FAIL (PARTIAL is allowed and stated), 1 otherwise.

A check proves what it can prove from files: that code and tests exist and are named, and that committed reports
meet their numeric targets. It does not run the tests (use `bash scripts/test.sh` for that) and it does not
prove a behaviour works; each reason says what was looked at.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PASS, PARTIAL, FAIL = "PASS", "PARTIAL", "FAIL"
ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Check:
    status: str
    reason: str
    evidence: str = ""


def ok(reason: str, evidence: str = "") -> Check:
    return Check(PASS, reason, evidence)


def part(reason: str, evidence: str = "") -> Check:
    return Check(PARTIAL, reason, evidence)


def bad(reason: str, evidence: str = "") -> Check:
    return Check(FAIL, reason, evidence)


@dataclass
class Requirement:
    rid: str
    title: str
    checks: list[Check] = field(default_factory=list)

    @property
    def status(self) -> str:
        states = {c.status for c in self.checks}
        if not states or FAIL in states:
            return FAIL
        return PARTIAL if PARTIAL in states else PASS


# --------------------------------------------------------------------------- helpers


def read(root: Path, rel: str) -> str | None:
    path = root / rel
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def has_text(root: Path, rel: str, *needles: str, what: str = "") -> Check:
    """The file exists and contains every needle."""
    text = read(root, rel)
    label = what or f"{rel} contains " + ", ".join(repr(n) for n in needles)
    if text is None:
        return bad(f"{rel} is missing", rel)
    missing = [n for n in needles if n not in text]
    if missing:
        return bad(f"{rel} lacks " + ", ".join(repr(n) for n in missing), rel)
    return ok(label, rel)


def has_files(root: Path, *rels: str, what: str = "") -> Check:
    missing = [r for r in rels if not (root / r).exists()]
    if missing:
        return bad("missing: " + ", ".join(missing), ", ".join(rels))
    return ok(what or "present: " + ", ".join(rels), ", ".join(rels))


def has_tests(root: Path, rel: str, *names: str, minimum: int = 0) -> Check:
    """The test file defines every named test function (and at least `minimum` tests in all)."""
    text = read(root, rel)
    if text is None:
        return bad(f"{rel} is missing", rel)
    found = set(re.findall(r"^\s*(?:async\s+)?def (test_\w+)", text, re.M))
    missing = [n for n in names if n not in found]
    if missing:
        return bad(f"{rel} lacks tests " + ", ".join(missing), rel)
    if len(found) < minimum:
        return bad(f"{rel} has {len(found)} tests, expected at least {minimum}", rel)
    shown = f"tests named {', '.join(names[:2])}{'...' if len(names) > 2 else ''}; " if names else ""
    return ok(f"{shown}{len(found)} test functions in {rel}", rel)


def load_json(root: Path, rel: str) -> dict[str, Any] | None:
    text = read(root, rel)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


# --------------------------------------------------------------------------- numeric / data checks


def classifier_metrics(root: Path) -> Check:
    rel = "data/classifier/eval_report.json"
    rep = load_json(root, rel)
    if rep is None:
        return bad("eval_report.json missing or not JSON", rel)
    m = rep.get("test_metrics", {})
    n_spam, n_clean = m.get("n_spam"), m.get("n_clean")
    p, r = m.get("precision"), m.get("recall")
    if not isinstance(p, int | float) or not isinstance(r, int | float):
        return bad("precision/recall not found in test_metrics", rel)
    if rep.get("mode") != "real":
        return bad(f"report mode is {rep.get('mode')!r}, not 'real'", rel)
    if (n_spam, n_clean) != (50, 50):
        return bad(f"test set is {n_spam} spam / {n_clean} clean, expected 50 / 50", rel)
    overlap = rep.get("split", {}).get("site_overlap_dev_test")
    if p < 0.90 or r < 0.85:
        return bad(f"precision {p:.3f} (need >= 0.90), recall {r:.3f} (need >= 0.85)", rel)
    extra = f", site overlap train/test {overlap}" if overlap is not None else ""
    return ok(f"real pages 50 spam / 50 clean: precision {p:.3f} (>= 0.90), recall {r:.3f} (>= 0.85){extra}", rel)


def classifier_languages(root: Path) -> Check:
    rel = "data/classifier/eval_report.json"
    rep = load_json(root, rel)
    if rep is None:
        return bad("eval_report.json missing", rel)
    per = rep.get("per_language", {})

    def n(lang: str) -> int:
        v = per.get(lang, {})
        return int(v.get("n", 0)) if isinstance(v, dict) else 0

    if n("hi") == 0 or n("te") == 0:
        return part(
            f"real test pages: en {n('en')}, hi {n('hi')}, te {n('te')}; Hindi/Telugu measured on synthetic text only "
            "(stated in docs/MODEL_CARD.md)",
            rel,
        )
    return ok(f"real test pages per language: en {n('en')}, hi {n('hi')}, te {n('te')}", rel)


def error_review(root: Path) -> Check:
    rel = "data/classifier/error_review.csv"
    text = read(root, rel)
    if text is None:
        return bad("error_review.csv missing", rel)
    rows = list(csv.DictReader(text.splitlines()))
    if not rows:
        return bad("error_review.csv has no rows", rel)
    empty = [r.get("id", "?") for r in rows if not (r.get("reason") or "").strip()]
    if empty:
        return bad(f"{len(empty)} of {len(rows)} errors have no reason: {', '.join(empty[:3])}", rel)
    rep = load_json(root, "data/classifier/eval_report.json") or {}
    m = rep.get("test_metrics", {}).get("confusion", {})
    note = ""
    if isinstance(m, dict) and {"fp", "fn"} <= {k.lower() for k in m}:
        expect = sum(v for k, v in m.items() if k.lower() in ("fp", "fn"))
        if expect != len(rows):
            return bad(f"{len(rows)} rows but the confusion matrix has {expect} errors", rel)
        note = " (matches the confusion matrix)"
    return ok(f"all {len(rows)} reviewed errors have a written reason{note}", rel)


def flatten(obj: Any, prefix: str = "") -> set[str]:
    if isinstance(obj, dict):
        keys: set[str] = set()
        for k, v in obj.items():
            keys |= flatten(v, f"{prefix}.{k}" if prefix else str(k))
        return keys
    return {prefix}


def locale_parity(root: Path) -> Check:
    """Every locale group (main, admin, screens) has the same keys in en, te and hi."""
    groups = {"main": "apps/web/locales", "admin": "apps/web/locales/admin", "screens": "apps/web/locales/screens"}
    totals: list[str] = []
    for name, folder in groups.items():
        sets: dict[str, set[str]] = {}
        for lang in ("en", "te", "hi"):
            data = load_json(root, f"{folder}/{lang}.json")
            if data is None:
                return bad(f"{folder}/{lang}.json missing or invalid", folder)
            sets[lang] = flatten(data)
        for lang in ("te", "hi"):
            gone = sorted(sets["en"] - sets[lang])
            extra = sorted(sets[lang] - sets["en"])
            if gone or extra:
                return bad(
                    f"{name}/{lang}: {len(gone)} keys missing, {len(extra)} extra (e.g. {(gone or extra)[0]})", folder
                )
        totals.append(f"{name} {len(sets['en'])}")
    return ok("en/te/hi key parity computed from the JSON files: " + ", ".join(totals) + " keys each", "apps/web/locales/")


def onboarding_steps(root: Path) -> Check:
    rel = "apps/web/components/Onboarding.tsx"
    text = read(root, rel)
    if text is None:
        return bad("Onboarding.tsx missing", rel)
    m = re.search(r"const STEPS\b[^=]*=\s*\[(.*?)\n\];", text, re.S)
    if not m:
        return bad("STEPS array not found", rel)
    n = len(re.findall(r"\btitle\s*:", m.group(1)))
    if not 1 <= n <= 5:
        return bad(f"{n} onboarding steps (limit 5)", rel)
    return ok(f"{n} onboarding steps (limit 5)", rel)


def lighthouse(root: Path) -> Check:
    rel = "docs/evidence/LIGHTHOUSE.md"
    text = read(root, rel)
    if text is None:
        return bad("LIGHTHOUSE.md missing", rel)
    scores = [int(s) for s in re.findall(r"^\|\s*`[^`]+`\s*\|\s*\*{0,2}(\d{1,3})\*{0,2}\s*\|", text, re.M)]
    if not scores:
        return bad("no screen scores found in the table", rel)
    low = [s for s in scores if s < 90]
    if low:
        return bad(f"{len(low)} of {len(scores)} screens below 90 (lowest {min(scores)})", rel)
    return ok(f"all {len(scores)} screens >= 90 (lowest {min(scores)}, {scores.count(100)} at 100)", rel)


def scan_time(root: Path) -> Check:
    rel = "docs/evidence/SCAN_TIME.md"
    text = read(root, rel)
    if text is None:
        return bad("SCAN_TIME.md missing", rel)
    quick = [float(s) for s in re.findall(r"\|\s*quick\s*\|\s*([\d.]+)\s*s\b", text)]
    if not quick:
        return bad("no Quick-mode rows found", rel)
    if max(quick) >= 120:
        return bad(f"Quick max {max(quick):.2f} s is not under 120 s", rel)
    return ok(f"Quick mode: {len(quick)} measured scans, max {max(quick):.2f} s (< 120 s)", rel)


def coverage(root: Path) -> list[Check]:
    out: list[Check] = []
    text = read(root, "pyproject.toml")
    m = re.search(r"fail_under\s*=\s*(\d+(?:\.\d+)?)", text or "")
    if not m:
        out.append(bad("no coverage fail_under in pyproject.toml", "pyproject.toml"))
    elif float(m.group(1)) < 60:
        out.append(bad(f"fail_under = {m.group(1)} (need >= 60)", "pyproject.toml"))
    else:
        out.append(ok(f"coverage gate fail_under = {m.group(1)} (>= 60)", "pyproject.toml"))
    xml = read(root, "reports/coverage.xml")
    if xml is None:
        out.append(ok("reports/coverage.xml not present (git-ignored, generated by scripts/test.sh); gate checked above"))
    else:
        head = re.search(r'line-rate="([\d.]+)"', xml)
        if head:
            rate = float(head.group(1)) * 100
            out.append(ok(f"reports/coverage.xml line-rate {rate:.1f}%", "reports/coverage.xml")
                       if rate >= 60 else bad(f"coverage.xml line-rate {rate:.1f}% < 60", "reports/coverage.xml"))
    return out


# --------------------------------------------------------------------------- secrets


def _secret_patterns() -> list[tuple[str, re.Pattern[str]]]:
    names = r"(?:key|secret|token|passw(?:or)?d|api_?key)"
    return [
        ("Groq-style key", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
        ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
        ("sk- style key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
        ("JWT-like token", re.compile(r"eyJ[A-Za-z0-9_\-]{30,}")),
        ("private key block", re.compile(r"-{5}BEGIN [A-Z ]*PRIVATE KEY")),
        ("hex secret next to a key name", re.compile(rf"(?i){names}\w*[\"']?\s*[:=]\s*[\"']?[0-9a-f]{{32,}}\b")),
    ]


SECRET_PATTERNS = _secret_patterns()
_BINARY_HINT = re.compile(rb"\x00")
MAX_SCAN_BYTES = 2_000_000


def scan_text_for_secrets(text: str) -> list[str]:
    return [label for label, rx in SECRET_PATTERNS if rx.search(text)]


def tracked_files(root: Path) -> list[Path]:
    """Files tracked by git (read-only `git ls-files`); falls back to a directory walk without git."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True, timeout=60
        ).stdout
        names = [n for n in out.decode("utf-8", "replace").split("\0") if n]
        return [root / n for n in names if (root / n).is_file()]
    except (OSError, subprocess.SubprocessError):
        skip = {".git", "node_modules", ".venv", "venv", ".next", "__pycache__"}
        found: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip]
            found += [Path(dirpath) / f for f in filenames]
        return found


def secret_hits(files: Iterable[Path], root: Path) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for path in files:
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if _BINARY_HINT.search(raw[:8192]):
            continue
        for label in scan_text_for_secrets(raw.decode("utf-8", "replace")):
            hits.append((path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path), label))
    return hits


def no_secrets(root: Path) -> Check:
    files = tracked_files(root)
    hits = secret_hits(files, root)
    if hits:
        shown = "; ".join(f"{p} ({lbl})" for p, lbl in hits[:5])
        return bad(f"{len(hits)} secret-looking string(s) in tracked text: {shown}", hits[0][0])
    return ok(f"no secret-looking strings in {len(files)} tracked files (6 patterns)", "git ls-files")


def admin_routes_exist(root: Path) -> Check:
    """Every literal /api/... path named in auth.py ADMIN_ROUTES has a route in main.py."""
    auth = read(root, "apps/api/kavach_api/auth.py") or ""
    main_py = read(root, "apps/api/kavach_api/main.py") or ""
    block = re.search(r"ADMIN_ROUTES\b.*?\n\)", auth, re.S)
    paths = sorted(set(re.findall(r"/api/[a-z]+(?:/[a-z]+)?", block.group(0)))) if block else []
    absent = [p for p in paths if p not in main_py]
    if not paths:
        return bad("could not read ADMIN_ROUTES paths", "apps/api/kavach_api/auth.py")
    if absent:
        return part(f"admin-only path(s) listed in ADMIN_ROUTES with no route in main.py yet: {', '.join(absent)}",
                    "apps/api/kavach_api/main.py")
    return ok(f"all {len(paths)} admin route prefixes in ADMIN_ROUTES exist in main.py", "apps/api/kavach_api/main.py")


def gitignore_env(root: Path) -> Check:
    text = read(root, ".gitignore")
    if text is None:
        return bad(".gitignore missing", ".gitignore")
    lines = {ln.strip() for ln in text.splitlines()}
    if ".env" not in lines and ".env*" not in lines:
        return bad(".gitignore does not exclude .env", ".gitignore")
    tracked = [p for p in tracked_files(root) if p.name.startswith(".env") and not p.name.endswith(".example")]
    if tracked:
        return bad("tracked env file: " + tracked[0].name, tracked[0].name)
    return ok(".gitignore excludes .env and .env.*; only *.example files are tracked", ".gitignore")


# --------------------------------------------------------------------------- the requirement table

T = "tests/"


def build(root: Path) -> list[Requirement]:
    def req(rid: str, title: str, *checks: Check | list[Check]) -> Requirement:
        flat: list[Check] = []
        for c in checks:
            flat += c if isinstance(c, list) else [c]
        return Requirement(rid, title, flat)

    chameleon = "agents/chameleon/agent.py"
    rbac = "tests/api/test_rbac_ratelimit_audit.py"
    return [
        req(
            "R1.1", "Fetch as a normal user, Googlebot and a mobile user",
            has_text(root, "tools/http.py", "PROFILES", "googlebot", "mobile_google", what="tools/http.py defines the 3 profiles"),
            has_text(root, chameleon, 'PROFILE_ORDER = ("desktop", "googlebot", "mobile_google")',
                     what="Chameleon fetches all 3 profiles"),
            has_tests(root, "tests/chameleon/test_chameleon.py", "test_cloaking_googlebot_sees_spam_desktop_does_not"),
        ),
        req(
            "R1.2", "Differences highlighted",
            has_text(root, "tools/textdiff.py", "def view_diff", what="tools/textdiff.py has view_diff"),
            has_text(root, chameleon, "_view_diffs", what="Chameleon attaches view diffs"),
            has_files(root, "apps/web/components/DiffView.tsx", "apps/web/components/ThreeTruths.tsx"),
            has_tests(root, "tests/tools/test_textdiff_phase2.py", minimum=10),
        ),
        req(
            "R1.3", "Check search results for spam keywords",
            has_text(root, "agents/librarian/agent.py", "site:", what="Librarian builds site: queries"),
            has_files(root, "tools/search.py"),
            has_tests(root, "tests/librarian/test_librarian.py",
                      "test_spam_results_become_indexed_spam_with_next_victims", minimum=10),
        ),
        req(
            "R1.4", "Check sitemaps and common hidden paths",
            has_text(root, "tools/sitemap.py", "def read_site", "def robots_sitemaps", "def parse_sitemap",
                     what="tools/sitemap.py has read_site, robots_sitemaps, parse_sitemap"),
            has_text(root, "agents/locksmith/agent.py", "sitemap_tool", what="Locksmith uses the sitemap tool"),
            has_tests(root, "tests/sweeper/test_sweeper.py", "test_gambling_urls_are_never_requested"),
            part("guessed unlinked paths are deliberately not probed (passive-only rule, stated in docs/TRACEABILITY.md)",
                 "docs/TRACEABILITY.md"),
        ),
        req(
            "R1.5", "Live progress",
            has_files(root, "agents/core/events.py", "apps/api/kavach_api/sinks.py", "apps/web/components/AgentTheatre.tsx",
                      "apps/web/components/LiveFeed.tsx"),
            has_text(root, "apps/api/kavach_api/main.py", "scan_socket", what="WebSocket route scan_socket exists"),
            has_tests(root, "tests/api/test_app.py", "test_websocket_live_subscription_sees_every_event_once"),
        ),
        req(
            "R1.6", "Scan under 2 minutes",
            scan_time(root),
            has_text(root, "apps/api/kavach_api/orchestrator.py", "mode", what="orchestrator has scan modes"),
            has_files(root, "scripts/perf_scan.py"),
        ),
        req(
            "R1.7", "Demo with a cloaking test site",
            has_files(root, "lab/server.py", what="lab/server.py (the cloaking test site) present"),
            has_tests(root, "tests/e2e/test_main_flow_e2e.py", "test_analyst_scans_a_cloaked_site_and_admin_finds_it_in_the_audit_log"),
        ),
        req(
            "R2.1", "Detect betting/spam in English, Hindi, Telugu",
            has_text(root, "agents/classifier/augment.py", "hi", "te", what="augmentation covers Hindi and Telugu"),
            has_tests(root, "tests/classifier/test_classifier_phase2.py",
                      "test_script_detection_english_hindi_telugu_and_mixed"),
            has_text(root, chameleon, "_classify", what="classifier runs in every scan (Chameleon _classify)"),
            classifier_languages(root),
        ),
        req(
            "R2.2", "On 50 compromised + 50 clean pages: precision >= 90 %, recall >= 85 %",
            classifier_metrics(root),
            has_tests(root, "tests/classifier/test_classifier_phase2.py", minimum=25),
            has_files(root, "docs/EVALUATION_CLASSIFIER.md", "docs/MODEL_CARD.md", "docs/DATA_CARD.md"),
        ),
        req(
            "R2.3", "Every finding has a screenshot and a diff",
            has_text(root, chameleon, "screenshot", "_evidence", what="Chameleon attaches screenshots as evidence"),
            has_tests(root, "tests/tools/test_textdiff_phase2.py", "test_chameleon_diffs_attach_to_spam_kinds_only"),
            part("page-level cloaking/spam findings carry screenshot + diff; DNS, certificate and search findings are text "
                 "evidence (stated in docs/TRACEABILITY.md)", "docs/TRACEABILITY.md"),
        ),
        req(
            "R2.4", "False positives reviewed and listed",
            error_review(root),
            has_text(root, "docs/EVALUATION_CLASSIFIER.md", "Error review", what="error review section in the evaluation doc"),
        ),
        req(
            "R3.1", "CERT-In format report",
            has_text(root, "agents/translator/pdf.py", "1. Reporter and organisation", "6. Evidence",
                     "7. Indicators of compromise", "9. Remediation steps", "10. Status and re-scan note",
                     what="pdf.py builds the 10 CERT-In sections"),
            has_text(root, "agents/translator/pdf.py", "def build_certin_pdf"),
            has_files(root, "agents/translator/certin.py"),
            has_tests(root, "tests/translator/test_pdf_certin_phase2.py",
                      "test_builds_a_pdf_with_the_draft_header_and_all_sections", minimum=15),
        ),
        req(
            "R3.2", "Step-by-step remediation for the site admin",
            has_text(root, "agents/translator/fallback.py", "def fix_steps", what="fix_steps builds numbered remediation"),
            has_files(root, "apps/web/app/guide/page.tsx"),
            has_tests(root, "tests/translator/test_pdf_certin_phase2.py",
                      "test_remediation_uses_the_root_cause_checklist_or_the_default"),
        ),
        req(
            "R3.3", "Re-scans track whether fixed",
            has_text(root, "apps/api/kavach_api/orchestrator.py", "_clear_on_recheck", what="re-check clears the flag on a green scan"),
            has_files(root, "apps/api/kavach_api/scheduler.py"),
            has_tests(root, "tests/api/test_graph.py", "test_recheck_clears_a_site_that_is_now_green",
                      "test_recheck_keeps_inconclusive_sites_unchanged"),
        ),
        req(
            "R3.4", "Dashboard lists all domains and status",
            has_files(root, "apps/web/app/page.tsx", "apps/web/app/watchlist/page.tsx"),
            has_text(root, "apps/api/kavach_api/main.py", "/api/watchlist", "/api/scans", "/api/stats",
                     what="API routes /api/scans, /api/watchlist, /api/stats exist"),
            has_files(root, "tests/api/test_stats.py"),
        ),
        req(
            "R4.1", "Login as analyst or admin, 403 for the wrong role",
            has_text(root, "apps/api/kavach_api/auth.py", "ADMIN_ROUTES", "This action needs the admin role",
                     what="auth.py has ADMIN_ROUTES and the 403 message"),
            has_text(root, "apps/api/kavach_api/main.py", "/api/audit", what="admin route /api/audit exists"),
            admin_routes_exist(root),
            has_tests(root, rbac, "test_analyst_is_refused_admin_routes", "test_analyst_is_admitted_to_normal_routes",
                      "test_admin_passes_admin_routes"),
        ),
        req(
            "R4.2", "Inputs validated",
            has_text(root, "apps/api/kavach_api/main.py", "_validation_failed", "normalize_target"
                     , what="input validation handler and normalize_target are wired"),
            has_tests(root, rbac, "test_bad_input_is_rejected_and_secrets_are_not_echoed"),
        ),
        req(
            "R4.3", "Rate limits (429)",
            has_text(root, "apps/api/kavach_api/ratelimit.py", "429", "Retry-After", what="ratelimit.py returns 429 with Retry-After"),
            has_tests(root, rbac, "test_heavy_route_returns_429_with_retry_after", "test_login_attempts_are_limited_per_ip"),
        ),
        req(
            "R4.4", "Errors never crash",
            has_text(root, "apps/api/kavach_api/main.py", "ErrorBoundary", "Internal error", what="error boundary returns a plain 500"),
            has_tests(root, rbac, "test_unexpected_error_is_500_json_and_the_app_survives"),
        ),
        req(
            "R4.5", "Passwords hashed",
            has_text(root, "apps/api/kavach_api/users.py", "bcrypt", what="users.py hashes with bcrypt"),
            has_tests(root, rbac, "test_password_hashing_and_verification",
                      "test_wrong_password_and_unknown_user_are_401_with_the_same_message"),
        ),
        req(
            "R4.6", "Secrets only in .env",
            gitignore_env(root),
            no_secrets(root),
            has_files(root, ".env.example"),
        ),
        req(
            "R4.7", "Sensitive fields not exposed",
            has_text(root, "apps/api/kavach_api/audit.py", "def scrub", what="audit.py scrubs secret-looking keys"),
            has_files(root, "agents/core/pii.py", "tests/core/test_pii.py"),
            has_tests(root, rbac, "test_users_list_never_contains_a_password_hash",
                      "test_audit_scrub_removes_secret_looking_keys_and_limits_length"),
        ),
        req(
            "R4.8", "Audit log (user, time, action) viewable by admin",
            has_text(root, "supabase/migrations/0003_users_audit.sql", "revoke update, delete, truncate on public.audit_log",
                     what="migration 0003 revokes update/delete/truncate on audit_log"),
            has_files(root, "apps/api/kavach_api/audit.py", "apps/web/app/admin/page.tsx"),
            has_tests(root, rbac, "test_audit_records_logins_refusals_and_actions_and_is_admin_only"),
        ),
        req(
            "R5.1", "All screens in EN / TE / HI with a switch",
            locale_parity(root),
            has_files(root, "apps/web/components/LanguageSwitch.tsx", "apps/web/lib/i18n.tsx"),
            part("translations are not reviewed by a native speaker; no Hindi report (docs/TRACEABILITY.md)",
                 "docs/TRACEABILITY.md"),
        ),
        req(
            "R5.2", "Alerts with icon, colour and buzzer or voice",
            has_text(root, "apps/web/lib/alerts.ts", "speechSynthesis", what="alerts.ts speaks with the Web Speech API"),
            has_files(root, "apps/web/components/AlertBanner.tsx"),
            has_text(root, "docs/evidence/UI_CHECKS.md", "| RESULT ALERTS | PASS |",
                     what="scripts/ui_checks.py: role=alert banner with icon, colour and speaker button (browser run)"),
        ),
        req(
            "R5.3", "360 px phone without horizontal scroll",
            has_files(root, "apps/web/components/Nav.tsx", "apps/web/app/globals.css"),
            has_files(root, "scripts/ui_checks.py"),
            has_text(root, "docs/evidence/UI_CHECKS.md", "| RESULT 360PX | PASS |",
                     what="scripts/ui_checks.py: every screen at 360 px has no horizontal scroll (browser run)"),
        ),
        req(
            "R5.4", "Lighthouse accessibility >= 90",
            lighthouse(root),
        ),
        req(
            "R5.5", "First-run onboarding in at most 5 steps, replayable",
            onboarding_steps(root),
            has_text(root, "apps/web/components/Onboarding.tsx", "replayTour", "kavach.onboarded",
                     what="Onboarding has a seen-flag and replayTour"),
        ),
        req(
            "NFR.1", "Scan under 2 minutes",
            scan_time(root),
            has_files(root, "scripts/perf_scan.py"),
        ),
        req(
            "NFR.2", "Coverage >= 60 % and tests with one command",
            coverage(root),
            has_files(root, "scripts/test.sh", "scripts/test.ps1", ".github/workflows/ci.yml"),
            has_text(root, "scripts/test.sh", "pytest", what="scripts/test.sh runs pytest"),
        ),
        req(
            "NFR.3", "End-to-end test of the main flow",
            has_files(root, "tests/e2e"),
            has_tests(root, "tests/e2e/test_main_flow_e2e.py",
                      "test_analyst_scans_a_cloaked_site_and_admin_finds_it_in_the_audit_log"),
        ),
        req(
            "NFR.4", "One-command setup and README",
            has_files(root, "scripts/setup.sh", "scripts/setup.ps1"),
            has_text(root, "README.md", "## Quick start", "## Environment variables", "## Tests", "## Layout",
                     what="README has Quick start, Environment variables, Tests and Layout sections"),
        ),
    ]


# --------------------------------------------------------------------------- output

COLOURS = {PASS: "\033[32m", PARTIAL: "\033[33m", FAIL: "\033[31m"}
RESET, DIM, BOLD = "\033[0m", "\033[2m", "\033[1m"
MARK = {PASS: "+", PARTIAL: "~", FAIL: "x"}


def render_terminal(reqs: list[Requirement], colour: bool) -> str:
    def c(code: str, text: str) -> str:
        return f"{code}{text}{RESET}" if colour else text

    lines = [c(BOLD, "Kavach requirement scorecard"), ""]
    for r in reqs:
        lines.append(f"{c(COLOURS[r.status], f'{r.status:<7}')} {r.rid:<6} {r.title}")
        for ch in r.checks:
            ev = f"  [{ch.evidence}]" if ch.evidence else ""
            lines.append(f"    {c(COLOURS[ch.status], MARK[ch.status])} {ch.reason}{c(DIM, ev)}")
    lines += ["", summary_line(reqs)]
    return "\n".join(lines)


def summary_line(reqs: list[Requirement]) -> str:
    n = {s: sum(1 for r in reqs if r.status == s) for s in (PASS, PARTIAL, FAIL)}
    return f"{len(reqs)} requirements: {n[PASS]} PASS, {n[PARTIAL]} PARTIAL, {n[FAIL]} FAIL"


def render_markdown(reqs: list[Requirement], stamp: str) -> str:
    def esc(s: str) -> str:
        return s.replace("|", "\\|")

    out = [
        "# Requirement scorecard",
        "",
        f"Generated {stamp} by `scripts/requirements_check.py` (offline, standard library only). "
        "Re-create it with `bash scripts/py scripts/requirements_check.py --markdown docs/evidence/SCORECARD.md`.",
        "",
        "Each check looks at files: that code paths exist, that tests are named, and that committed reports meet their "
        "numeric targets. It does not run the tests (`bash scripts/test.sh` does) and PARTIAL rows state the known gap.",
        "",
        f"**{summary_line(reqs)}**",
        "",
        "| Requirement | Status | What was checked | Evidence |",
        "|---|---|---|---|",
    ]
    for r in reqs:
        reasons = "<br>".join(f"{MARK[c.status]} {esc(c.reason)}" for c in r.checks)
        ev = ", ".join(dict.fromkeys(f"`{c.evidence}`" for c in r.checks if c.evidence))
        out.append(f"| **{r.rid}** {esc(r.title)} | {r.status} | {reasons} | {ev} |")
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None, now: Callable[[], datetime] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Kavach requirement scorecard (offline).")
    ap.add_argument("--markdown", metavar="PATH", help="also write a Markdown scorecard to PATH")
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: this repo)")
    ap.add_argument("--no-colour", action="store_true", help="plain text output")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    reqs = build(root)
    colour = sys.stdout.isatty() and not args.no_colour and "NO_COLOR" not in os.environ
    if colour and os.name == "nt":
        os.system("")  # turns on ANSI escapes in the Windows console
    print(render_terminal(reqs, colour))
    if args.markdown:
        stamp = (now or (lambda: datetime.now(UTC)))().strftime("%Y-%m-%d %H:%M UTC")
        target = Path(args.markdown)
        target = target if target.is_absolute() else root / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_markdown(reqs, stamp), encoding="utf-8")
        print(f"\nWrote {args.markdown}")
    return 1 if any(r.status == FAIL for r in reqs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
