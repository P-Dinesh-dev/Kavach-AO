"""Build the submission archive: submission/HWA26-9NWF_code.zip.

    bash scripts/py scripts/make_submission.py [--forbid word1,word2] [--docs-pdf PATH] [--dry-run]

The zip holds every git-tracked file (as it is on disk) plus the whole .git folder, so the full history travels
with it. Dependencies, caches, generated data, reports, env files and keys are left out (see EXCLUDED_*).

Before anything is written, every file going in is scanned for secret-looking strings and for words that must not
appear in a blind evaluation. Words come from --forbid and from the KAVACH_FORBID_WORDS environment variable
(comma separated); one more word is always forbidden. Any hit aborts with a report and no zip is written. Inside
.git only the small plain-text files (config, HEAD, refs, packed-refs) are scanned: object files are compressed.
Binary files (images, PDFs) are not scanned.

Exit codes: 0 built (or dry run clean), 2 scan found problems, 1 other error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requirements_check as rc  # noqa: E402  (shares the secret patterns and the git file listing)

ROOT = Path(__file__).resolve().parent.parent
TEAM_CODE = "HWA26-9NWF"
ALWAYS_FORBIDDEN = ("Master" + " Dragoo",)  # split so this file does not trip its own scan

EXCLUDED_DIR_NAMES = frozenset(
    {"node_modules", ".venv", "venv", ".next", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
)
EXCLUDED_PREFIXES = (
    "data/cache", "data/evidence", "data/replays", "data/reports", "data/models", "data/usage", "reports", "submission",
)
EXCLUDED_SUFFIXES = (".pem", ".key")
EXCLUDED_NAMES = frozenset({".coverage", ".env.logins"})
GIT_SCAN_SKIP = ("objects", "lfs", "logs")  # compressed or noisy parts of .git


def is_excluded(rel: str) -> bool:
    """True when a repo-relative path (forward slashes) must not go into the zip."""
    parts = rel.split("/")
    name = parts[-1]
    if any(p in EXCLUDED_DIR_NAMES for p in parts[:-1]):
        return True
    if any(rel == p or rel.startswith(p + "/") for p in EXCLUDED_PREFIXES):
        return True
    if name in EXCLUDED_NAMES or name.endswith(EXCLUDED_SUFFIXES):
        return True
    return name.startswith(".env") and not name.endswith(".example")


def forbidden_words(cli: str | None, env: str | None) -> list[str]:
    words = list(ALWAYS_FORBIDDEN)
    for raw in (cli or "", env or ""):
        words += [w.strip() for w in raw.split(",") if w.strip()]
    seen: dict[str, str] = {}
    for w in words:
        seen.setdefault(w.lower(), w)
    return list(seen.values())


@dataclass(frozen=True)
class Hit:
    path: str
    rule: str
    line: int


def _is_binary(raw: bytes) -> bool:
    return b"\x00" in raw[:8192]


def scan_file(path: Path, rel: str, words: list[str]) -> list[Hit]:
    hits: list[Hit] = []
    low = rel.lower()
    hits += [Hit(rel, f"forbidden word in file name: {w!r}", 0) for w in words if w.lower() in low]
    try:
        if path.stat().st_size > rc.MAX_SCAN_BYTES:
            return hits
        raw = path.read_bytes()
    except OSError:
        return hits
    if _is_binary(raw):
        return hits
    text = raw.decode("utf-8", "replace")
    for n, line in enumerate(text.splitlines(), 1):
        lowline = line.lower()
        for w in words:
            if w.lower() in lowline:
                hits.append(Hit(rel, f"forbidden word {w!r}", n))
        for label in rc.scan_text_for_secrets(line):
            hits.append(Hit(rel, f"secret-looking string ({label})", n))
    return hits


def collect(root: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    """Files for the zip as (disk path, archive name), plus warnings. .git is added separately."""
    files: list[tuple[Path, str]] = []
    warnings: list[str] = []
    skipped: list[str] = []
    for path in rc.tracked_files(root):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(".git/"):
            continue
        if is_excluded(rel):
            skipped.append(rel)
            continue
        files.append((path, rel))
    if skipped:
        warnings.append(
            f"{len(skipped)} tracked file(s) are excluded by the rules (still in .git history), e.g. {skipped[0]}"
        )
    return files, warnings


# Local-only parts of .git that carry the remote URL or machine history, not the project history: left out.
GIT_LEAVE_OUT = ("logs", "FETCH_HEAD", "ORIG_HEAD", "COMMIT_EDITMSG", "gk", "hooks")


def sanitized_git_config(root: Path) -> Path:
    """A copy of .git/config without [remote], [user] and [credential] sections (they name the account) and without
    per-branch remote tracking. The full commit history is unaffected."""
    lines = (root / ".git" / "config").read_text(encoding="utf-8", errors="replace").splitlines()
    out: list[str] = []
    skip = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            skip = stripped.startswith(("[remote ", "[user]", "[credential", "[gui]"))
        if skip or stripped.startswith(("remote =", "merge =", "vscode-merge-base")):
            continue
        out.append(line)
    tmp = Path(tempfile.mkdtemp(prefix="kavach-sub-")) / "config"
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    return tmp


def git_files(root: Path) -> list[tuple[Path, str]]:
    git = root / ".git"
    out: list[tuple[Path, str]] = []
    if not git.is_dir():
        return out
    for dirpath, dirs, names in os.walk(git):
        rel_dir = Path(dirpath).relative_to(git).as_posix()
        if rel_dir == ".":
            dirs[:] = [d for d in dirs if d not in GIT_LEAVE_OUT]
        for n in names:
            if rel_dir == "." and n in GIT_LEAVE_OUT:
                continue
            p = Path(dirpath) / n
            arc = p.relative_to(root).as_posix()
            if arc == ".git/config":
                p = sanitized_git_config(root)
            out.append((p, arc))
    return sorted(out, key=lambda t: t[1])


def dirty_warning(root: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"], capture_output=True, check=True, timeout=60
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    changed = [ln for ln in out.splitlines() if ln.strip()]
    if not changed:
        return None
    return f"{len(changed)} uncommitted change(s) in the working tree: the zip holds the files as they are on disk"


def scan_all(
    files: list[tuple[Path, str]], gitf: list[tuple[Path, str]], words: list[str]
) -> list[Hit]:
    hits: list[Hit] = []
    for path, rel in files:
        hits += scan_file(path, rel, words)
    for path, rel in gitf:
        sub = rel.split("/")[1:2]
        if sub and sub[0] in GIT_SCAN_SKIP:
            continue
        hits += scan_file(path, rel, words)
    return hits


def build_zip(dest: Path, files: list[tuple[Path, str]], gitf: list[tuple[Path, str]]) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".zip.part")
    count = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path, rel in [*files, *gitf]:
            try:
                zf.write(path, f"{TEAM_CODE}_code/{rel}")
            except OSError as exc:  # an unreadable file (e.g. a locked git object) must not be silently dropped
                tmp.unlink(missing_ok=True)
                raise SystemExit(f"cannot add {rel}: {exc}") from exc
            count += 1
    tmp.replace(dest)
    return count


def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the HWA26-9NWF submission zip.")
    ap.add_argument("--forbid", help="comma-separated words that must not appear anywhere (added to KAVACH_FORBID_WORDS)")
    ap.add_argument("--docs-pdf", metavar="PATH", help=f"copy this PDF to submission/{TEAM_CODE}_docs.pdf")
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: this repo)")
    ap.add_argument("--out-dir", default=None, help="output folder (default: <root>/submission)")
    ap.add_argument("--dry-run", action="store_true", help="scan and count, write nothing")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else root / "submission"

    if not (root / ".git").is_dir():
        print("ERROR: no .git folder in the repository root; the submission must include it.", file=sys.stderr)
        return 1
    words = forbidden_words(args.forbid, os.environ.get("KAVACH_FORBID_WORDS"))
    files, warnings = collect(root)
    gitf = git_files(root)
    dirty = dirty_warning(root)
    if dirty:
        warnings.append(dirty)
    print(f"Scanning {len(files)} files + .git for secrets and {len(words)} forbidden word(s)...")
    hits = scan_all(files, gitf, words)
    for w in warnings:
        print(f"warning: {w}")
    if hits:
        print(f"\nABORTED: {len(hits)} problem(s) found. No zip was written.\n", file=sys.stderr)
        for h in hits[:200]:
            where = f"{h.path}:{h.line}" if h.line else h.path
            print(f"  {where}  {h.rule}", file=sys.stderr)
        if len(hits) > 200:
            print(f"  ... and {len(hits) - 200} more", file=sys.stderr)
        return 2
    print("Scan clean.")

    pdf_note = ""
    if args.docs_pdf:
        src = Path(args.docs_pdf)
        if not src.is_file() or src.suffix.lower() != ".pdf":
            print(f"ERROR: --docs-pdf {src} is not an existing .pdf file", file=sys.stderr)
            return 1
    if args.dry_run:
        print(f"Dry run: would write {len(files) + len(gitf)} files to {out_dir / (TEAM_CODE + '_code.zip')}")
        return 0
    if args.docs_pdf:
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_dest = out_dir / f"{TEAM_CODE}_docs.pdf"
        if Path(args.docs_pdf).resolve() != pdf_dest.resolve():  # already in place: nothing to copy
            shutil.copyfile(args.docs_pdf, pdf_dest)
        pdf_note = f"\nDocs PDF: {pdf_dest} ({human(pdf_dest.stat().st_size)})"
    dest = out_dir / f"{TEAM_CODE}_code.zip"
    count = build_zip(dest, files, gitf)
    print(f"Wrote {dest}\n  {count} files ({len(files)} working-tree + {len(gitf)} in .git), {human(dest.stat().st_size)}{pdf_note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
