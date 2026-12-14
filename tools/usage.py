"""Call ledger for model and search APIs: how many calls, failures and tokens per provider and model.

Each call is one JSON line in `settings.data_dir / "usage" / "YYYY-MM-DD.jsonl"` (UTC date). The file is
append-only. Only counts, token numbers, success flags, the model id and rate-limit response headers are
stored. Prompts, outputs, URLs and keys never reach the file. `summary()` aggregates the lines for the
owner's usage page (GET /api/usage).

Callers wrap `record()` in try/except, so logging can never break a model or search call.
"""

from __future__ import annotations

import functools
import json
import logging
import re
import threading
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agents.core.settings import ROOT, get_settings

log = logging.getLogger("kavach.tools.usage")
MODEL_PRICES_PATH = ROOT / "config" / "model_prices.json"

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
    cost_usd: float | None = None,
    scan_id: str | None = None,
    pii_redactions: int = 0,
) -> None:
    """Append one call to today's (UTC) ledger file. Never raises for file problems.

    `cost_usd` is the list-price cost (see model_price). `scan_id` ties the call to a scan. `pii_redactions` is
    the number of personal details masked before the call. Each is left out of the line when empty.
    """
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
    if cost_usd is not None:
        entry["cost_usd"] = round(float(cost_usd), 10)
    if scan_id:
        entry["scan_id"] = scan_id
    if pii_redactions:
        entry["pii_redactions"] = int(pii_redactions)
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


def _empty() -> dict[str, Any]:
    return {"requests": 0, "failures": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "pii_redactions": 0}


def _add(bucket: dict[str, Any], row: dict[str, Any]) -> None:
    bucket["requests"] += 1
    if not row.get("ok", True):
        bucket["failures"] += 1
    bucket["tokens_in"] += _as_int(row.get("tokens_in"))
    bucket["tokens_out"] += _as_int(row.get("tokens_out"))
    cost = row.get("cost_usd")
    if isinstance(cost, int | float) and not isinstance(cost, bool):
        bucket["cost_usd"] = round(bucket["cost_usd"] + float(cost), 10)
    bucket["pii_redactions"] += _as_int(row.get("pii_redactions"))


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
    totals = {"today": _empty(), "last_7_days": _empty(), "this_month": _empty()}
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
            _add(totals["today"], row)
        if row_day >= week_start:
            _add(stats["last_7_days"], row)
            _add(model_stats["last_7_days"], row)
            _add(totals["last_7_days"], row)
        if row_day >= month_start:
            _add(stats["this_month"], row)
            _add(model_stats["this_month"], row)
            _add(totals["this_month"], row)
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
        "totals": totals,
        "providers": dict(sorted(providers.items())),
    }


# --- list prices and per-scan cost ----------------------------------------------------------------


def _as_rate(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and value >= 0:
        return float(value)
    return None


@functools.lru_cache(maxsize=4)
def _file_prices(path: str) -> dict[str, tuple[float, float]]:
    """Prices from config/model_prices.json: model id -> (USD per million input, USD per million output)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    table: dict[str, tuple[float, float]] = {}
    for model, entry in (data.get("models") or {}).items():
        if not isinstance(entry, dict):
            continue
        inp, out = _as_rate(entry.get("input_per_m")), _as_rate(entry.get("output_per_m"))
        if inp is not None and out is not None:
            table[str(model)] = (inp, out)
    return table


def _litellm_prices(candidates: tuple[str, ...]) -> tuple[float, float] | None:
    """Per-million prices from litellm.model_cost for the first candidate id it knows. Imported lazily (big dict)."""
    try:
        import litellm
    except ImportError:
        return None
    table = getattr(litellm, "model_cost", None) or {}
    for name in candidates:
        entry = table.get(name)
        if not isinstance(entry, dict):
            continue
        inp = _as_rate(entry.get("input_cost_per_token"))
        out = _as_rate(entry.get("output_cost_per_token"))
        if inp is not None and out is not None:
            return inp * 1_000_000, out * 1_000_000
    return None


def model_rates(model: str, *, prices_path: Path | None = None) -> tuple[float, float] | None:
    """List price per million tokens (input, output) for a LiteLLM model id, or None when unknown.

    Order: config/model_prices.json, then litellm.model_cost. The full id is tried first, then the id without its
    provider prefix. OpenRouter ':free' models are list price 0 by rule.
    """
    text = (model or "").strip()
    if not text:
        return None
    bare = text.partition("/")[2] if "/" in text else ""
    candidates = tuple(c for c in (text, bare) if c)
    table = _file_prices(str(prices_path or MODEL_PRICES_PATH))
    for name in candidates:
        if name in table:
            return table[name]
    found = _litellm_prices(candidates)
    if found is not None:
        return found
    if text.lower().startswith("openrouter/") and text.endswith(":free"):
        return 0.0, 0.0
    return None


def model_price(model: str, tokens_in: int, tokens_out: int) -> float | None:
    """List-price cost in USD of one call, or None when the model has no known price. Never raises."""
    rates = model_rates(model)
    if rates is None:
        return None
    in_m, out_m = rates
    tin = max(_as_int(tokens_in), 0)
    tout = max(_as_int(tokens_out), 0)
    return round((tin * in_m + tout * out_m) / 1_000_000, 10)


def scan_cost(
    scan_id: str,
    *,
    data_dir: Path | None = None,
    days: int = 31,
    usd_inr_rate: float = 85.0,
) -> dict[str, Any]:
    """What one scan cost, from the ledger lines tagged with its scan id. Costs are LIST PRICES: free tiers bill
    nothing. Calls without a known price are counted in unpriced_calls and add nothing to cost_usd."""
    today = datetime.now(UTC).date()
    start = today - timedelta(days=max(1, min(int(days), 366)) - 1)
    total: dict[str, Any] = {
        "calls": 0, "failures": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "pii_redactions": 0,
        "priced_calls": 0, "unpriced_calls": 0,
    }
    by_model: dict[tuple[str, str], dict[str, Any]] = {}
    if scan_id:
        for row in _iter_records(usage_dir(data_dir), start, today):
            if row.get("scan_id") != scan_id:
                continue
            provider = str(row.get("provider") or "other").lower()
            model = str(row.get("model") or "")
            entry = by_model.setdefault((provider, model), {
                "model": model, "provider": provider, "calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0,
            })
            cost = _as_rate(row.get("cost_usd"))  # None when the call had no known price
            for bucket in (total, entry):
                bucket["calls"] += 1
                bucket["tokens_in"] += _as_int(row.get("tokens_in"))
                bucket["tokens_out"] += _as_int(row.get("tokens_out"))
                if cost is not None:
                    bucket["cost_usd"] = round(bucket["cost_usd"] + cost, 10)
            total["failures"] += 0 if row.get("ok", True) else 1
            total["pii_redactions"] += _as_int(row.get("pii_redactions"))
            total["priced_calls" if cost is not None else "unpriced_calls"] += 1
    total["cost_usd"] = round(total["cost_usd"], 6)
    total["cost_inr"] = round(total["cost_usd"] * usd_inr_rate, 2)
    rows = sorted(by_model.values(), key=lambda e: (-e["cost_usd"], -e["calls"], e["model"]))
    for entry in rows:
        entry["cost_usd"] = round(entry["cost_usd"], 6)
    return {"scan_id": scan_id, **total, "by_model": rows}
