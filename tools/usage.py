"""Call ledger for model and search APIs: how many calls, failures and tokens per provider and model.

Each call is one JSON line in `settings.data_dir / "usage" / "YYYY-MM-DD.jsonl"` (UTC date). The file is
append-only. Only counts, token numbers, success flags, the model id and rate-limit response headers are
stored. Prompts, outputs, URLs and keys never reach the file. `summary()` aggregates the lines for the
owner's usage page (GET /api/usage).

Callers wrap `record()` in try/except, so logging can never break a model or search call.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agents.core.settings import get_settings

log = logging.getLogger("kavach.tools.usage")

RATE_LIMIT_PREFIXES = ("x-ratelimit-", "ratelimit-")
# LiteLLM prefixes provider response headers with this string, e.g. "llm_provider-x-ratelimit-remaining-requests".
LITELLM_HEADER_PREFIX = "llm_provider-"
MAX_HEADER_VALUE_LEN = 80
ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
_write_lock = threading.Lock()


def _data_dir(data_dir: Path | None) -> Path:
    return Path(data_dir) if data_dir is not None else get_settings().data_dir


def usage_dir(data_dir: Path | None = None) -> Path:
    folder = _data_dir(data_dir) / "usage"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def parse_model(model: str) -> tuple[str, str]:
    """LiteLLM model id -> (provider, model name). "groq/openai/gpt-oss-20b" -> ("groq", "openai/gpt-oss-20b")."""
    text = (model or "").strip()
    if "/" not in text:
        return "other", text
    provider, _, name = text.partition("/")
    return provider.lower(), name


def rate_limit_headers(headers: Mapping[str, Any] | None) -> dict[str, str]:
    """Keep only rate-limit headers. Everything else (cookies, ids, keys) is dropped."""
    kept: dict[str, str] = {}
    if not headers:
        return kept
    try:
        items = list(headers.items())
    except (AttributeError, TypeError):
        return kept
    for raw_name, raw_value in items:
        name = str(raw_name).lower()
        if name.startswith(LITELLM_HEADER_PREFIX):
            name = name[len(LITELLM_HEADER_PREFIX) :]
        if name.startswith(RATE_LIMIT_PREFIXES):
            kept[name] = str(raw_value)[:MAX_HEADER_VALUE_LEN]
    return kept


def record(
    provider: str,
    *,
    model: str = "",
    kind: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
    ok: bool = True,
    headers: dict | None = None,
    data_dir: Path | None = None,
) -> None:
    """Append one call to today's (UTC) ledger file. Never raises for file problems."""
    now = datetime.now(UTC)
    entry: dict[str, Any] = {
        "ts": now.strftime(ISO_FORMAT),
        "provider": (provider or "other").lower(),
        "model": model or "",
        "kind": kind,
        "tokens_in": int(tokens_in or 0),
        "tokens_out": int(tokens_out or 0),
        "ok": bool(ok),
    }
    limits = rate_limit_headers(headers)
    if limits:
        entry["rate_limit"] = limits
    line = json.dumps(entry, separators=(",", ":")) + "\n"
    try:
        path = usage_dir(data_dir) / f"{now:%Y-%m-%d}.jsonl"
        with _write_lock, path.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError as exc:
        log.warning("usage record not written (%s)", type(exc).__name__)


def _iter_records(folder: Path, start: date, end: date) -> Iterator[dict[str, Any]]:
    for path in sorted(folder.glob("*.jsonl")):
        match = _FILE_RE.match(path.name)
        if not match:
            continue
        try:
            file_day = date.fromisoformat(match.group(1))
        except ValueError:
            continue
        if file_day < start or file_day > end:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("ts"), str):
                yield row


def _empty() -> dict[str, int]:
    return {"requests": 0, "failures": 0, "tokens_in": 0, "tokens_out": 0}


def _add(bucket: dict[str, int], row: dict[str, Any]) -> None:
    bucket["requests"] += 1
    if not row.get("ok", True):
        bucket["failures"] += 1
    bucket["tokens_in"] += _as_int(row.get("tokens_in"))
    bucket["tokens_out"] += _as_int(row.get("tokens_out"))


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _new_provider() -> dict[str, Any]:
    return {
        "today": _empty(),
        "last_7_days": _empty(),
        "this_month": _empty(),
        "models": {},
        "daily": {},
        "rate_limit": None,
    }


def summary(days: int = 31, *, data_dir: Path | None = None) -> dict[str, Any]:
    """Aggregate the ledger. Windows are UTC: today, the last 7 days (today included) and this calendar month.

    `days` sets the length of the daily history per provider (oldest first). Rate-limit headers are the
    latest seen in that history, with the timestamp of the call that carried them.
    """
    days = max(1, min(int(days), 366))
    today = datetime.now(UTC).date()
    month_start = today.replace(day=1)
    week_start = today - timedelta(days=6)
    history_start = today - timedelta(days=days - 1)
    start = min(history_start, month_start, week_start)

    providers: dict[str, dict[str, Any]] = {}
    for row in _iter_records(usage_dir(data_dir), start, today):
        day = row["ts"][:10]
        try:
            row_day = date.fromisoformat(day)
        except ValueError:
            continue
        name = str(row.get("provider") or "other").lower()
        stats = providers.setdefault(name, _new_provider())
        model = str(row.get("model") or "")
        model_stats = stats["models"].setdefault(model, {"today": _empty(), "last_7_days": _empty(), "this_month": _empty()})

        if row_day == today:
            _add(stats["today"], row)
            _add(model_stats["today"], row)
        if row_day >= week_start:
            _add(stats["last_7_days"], row)
            _add(model_stats["last_7_days"], row)
        if row_day >= month_start:
            _add(stats["this_month"], row)
            _add(model_stats["this_month"], row)
        if row_day >= history_start:
            _add(stats["daily"].setdefault(day, _empty()), row)

        headers = row.get("rate_limit")
        if isinstance(headers, dict) and headers:
            seen = stats["rate_limit"]
            if seen is None or row["ts"] >= seen["seen_at"]:
                stats["rate_limit"] = {"seen_at": row["ts"], "headers": headers}

    for stats in providers.values():
        history = []
        for offset in range(days - 1, -1, -1):
            day = (today - timedelta(days=offset)).isoformat()
            history.append({"date": day, **stats["daily"].get(day, _empty())})
        stats["daily"] = history

    return {
        "generated_at": datetime.now(UTC).strftime(ISO_FORMAT),
        "days": days,
        "providers": dict(sorted(providers.items())),
    }
