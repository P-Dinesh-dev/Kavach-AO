"""Measure how long full scans take against a running Kavach API (the requirement: a scan finishes in under 2 minutes).

Usage:
  KAVACH_API=http://127.0.0.1:8001 KAVACH_TOKEN=<session token> python scripts/perf_scan.py example.gov.in other.ac.in
  python scripts/perf_scan.py --targets-file targets.txt --budget 120 --out reports/perf.json

Scans run one after another, so each time is the scan on its own. The clock starts at POST /api/scans and stops
when the scan leaves "running". A scan passes when it finished with status "done" in under the budget (120 s).
Prints p50, p95 and max over all scans, and writes the JSON report (reports/perf.json by default). The token is
read from the environment and is never printed or written to the report.

Every scan spends search quota and model calls, so point this at a local API you run yourself. Do not run it
against the cloud deployment without the user's say-so.

Exit status: 0 when every scan passed, 1 when any scan was slow or failed, 2 for a usage or connection error.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUDGET_S = 120.0
DEFAULT_OUT = ROOT / "reports" / "perf.json"


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile. None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return round(ordered[rank - 1], 2)


def time_one_scan(
    client: httpx.Client, target: str, *, poll_s: float, timeout_s: float, mode: str = "quick"
) -> dict[str, Any]:
    """Start one scan and wait for it. Returns the timing and outcome. Never prints the token."""
    started = time.monotonic()
    record: dict[str, Any] = {"target": target, "mode": mode, "scan_id": None, "status": "error", "level": None}
    resp = client.post("/api/scans", json={"target": target, "mode": mode})
    if resp.status_code != 200:
        record["error"] = f"POST /api/scans answered {resp.status_code}"
        record["seconds"] = round(time.monotonic() - started, 2)
        return record
    scan_id = str(resp.json()["scan_id"])
    record["scan_id"] = scan_id
    while True:
        elapsed = time.monotonic() - started
        if elapsed > timeout_s:
            record.update(status="timeout", seconds=round(elapsed, 2))
            return record
        body = client.get(f"/api/scans/{scan_id}").json()
        state = body["scan"]["status"]
        if state != "running":
            record.update(
                status=state,
                level=body["scan"].get("level"),
                seconds=round(time.monotonic() - started, 2),
            )
            return record
        time.sleep(poll_s)


def read_targets(args: argparse.Namespace) -> list[str]:
    targets = [t.strip() for t in args.targets if t.strip()]
    if args.targets_file:
        for line in Path(args.targets_file).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                targets.append(line)
    return targets


def build_report(results: list[dict[str, Any]], budget: float, api: str) -> dict[str, Any]:
    times = [float(r["seconds"]) for r in results if r.get("seconds") is not None]
    for r in results:
        r["under_budget"] = r.get("seconds") is not None and float(r["seconds"]) < budget
        r["passed"] = r["under_budget"] and r.get("status") == "done"
    summary = {
        "scans": len(results),
        "p50_s": percentile(times, 50),
        "p95_s": percentile(times, 95),
        "max_s": round(max(times), 2) if times else None,
        "passed": sum(1 for r in results if r["passed"]),
        "failed": sum(1 for r in results if not r["passed"]),
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "api": api,
        "budget_s": budget,
        "summary": summary,
        "all_passed": bool(results) and summary["failed"] == 0,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time full Kavach scans against the API (budget 120 s).")
    parser.add_argument("targets", nargs="*", help="URLs or domains to scan")
    parser.add_argument("--targets-file", help="a text file with one target per line (# starts a comment)")
    parser.add_argument(
        "--budget", type=float, default=DEFAULT_BUDGET_S, help="seconds per scan (default 120)"
    )
    parser.add_argument("--timeout", type=float, default=600.0, help="give up waiting on one scan after this")
    parser.add_argument("--poll", type=float, default=2.0, help="seconds between status checks")
    parser.add_argument("--mode", choices=("quick", "deep"), default="quick",
                        help="scan mode to time (the 2-minute requirement applies to quick)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="JSON report path")
    args = parser.parse_args(argv)

    targets = read_targets(args)
    if not targets:
        print("no targets given (pass domains or --targets-file)", file=sys.stderr)
        return 2
    api = os.environ.get("KAVACH_API", "http://127.0.0.1:8001").rstrip("/")
    token = os.environ.get("KAVACH_TOKEN", "")
    if not token:
        print(
            "set KAVACH_TOKEN to a session token (from /api/auth/login); it is never printed", file=sys.stderr
        )
        return 2

    results: list[dict[str, Any]] = []
    with httpx.Client(base_url=api, headers={"Authorization": f"Bearer {token}"}, timeout=30.0) as client:
        try:
            for target in targets:
                print(f"scanning {target} ...", flush=True)
                results.append(time_one_scan(client, target, poll_s=args.poll, timeout_s=args.timeout, mode=args.mode))
                last = results[-1]
                print(f"  {last['status']} in {last.get('seconds')} s", flush=True)
        except httpx.HTTPError as e:  # the message names the URL only, never the token
            print(f"could not reach the API at {api}: {type(e).__name__}", file=sys.stderr)
            return 2

    report = build_report(results, args.budget, api)
    s = report["summary"]
    print()
    print(f"{'target':40} {'status':10} {'seconds':>9}  under {args.budget:.0f} s")
    for r in results:
        print(
            f"{r['target'][:40]:40} {r['status']:10} {str(r.get('seconds')):>9}  {'yes' if r['under_budget'] else 'NO'}"
        )
    print()
    print(
        f"scans={s['scans']} p50={s['p50_s']} s  p95={s['p95_s']} s  max={s['max_s']} s  "
        f"passed={s['passed']} failed={s['failed']}"
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"report written to {args.out}")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
