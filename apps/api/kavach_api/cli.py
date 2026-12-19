"""`kavach` command line.

  kavach scan <target>                  scan one URL or domain, printing events live
  kavach hunt [--max-queries N] [seed ...]
  kavach twins <domain>
  kavach serve [--host 127.0.0.1] [--port 8001]
  kavach replay <scan_id> [--no-delay]  replay a finished scan from its JSONL file
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
import uuid
from typing import Any, TextIO

from agents.core import LLM, Settings, get_settings
from agents.core.events import Event

from .orchestrator import (
    create_scan_row,
    load_browser_pool,
    make_context,
    normalize_target,
    run_hunt,
    run_scan,
    run_twins,
)
from .sinks import ReplayRecorder, StoreSink
from .store import Store, open_store

RESET = "\033[0m"
DIM = "\033[2m"
RED = "\033[31m"
AGENT_COLOURS = {
    "orchestrator": "37",
    "chameleon": "36",
    "librarian": "35",
    "locksmith": "33",
    "translator": "32",
    "pathfinder": "35",
    "hunter": "34",
    "twin_hunter": "91",
}
SILENT_TYPES = {"cursor", "click", "type", "tool_call", "tool_result", "navigate", "report_chunk"}


class ConsolePrinter:
    """Prints events as `[agent] message`, coloured per agent when the terminal supports it."""

    def __init__(self, stream: TextIO | None = None, colour: bool | None = None) -> None:
        self.stream = stream or sys.stdout
        if colour is None:
            colour = self.stream.isatty() and "NO_COLOR" not in os.environ
        self.colour = colour

    def line(self, ev: Event) -> str | None:
        if ev.type in SILENT_TYPES:
            return None
        if ev.type == "finding":
            sev = ev.data.get("severity")
            text = f"{ev.message} (severity {sev})" if sev is not None else ev.message
        elif ev.type == "error":
            text = f"error: {ev.message}"
        else:
            text = ev.message
        if not text:
            return None
        prefix = f"[{ev.agent}]"
        if not self.colour:
            return f"{prefix} {text}"
        code = AGENT_COLOURS.get(ev.agent, "37")
        body = f"{RED}{text}{RESET}" if ev.type == "error" else text
        return f"\033[{code}m{prefix}{RESET} {body}"

    def show(self, ev: Event) -> None:
        line = self.line(ev)
        if line is not None:
            print(line, file=self.stream, flush=True)

    async def __call__(self, ev: Event) -> None:
        self.show(ev)


def _valid_scan_id(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


async def _run_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    store: Store = await open_store(settings)
    ctx = make_context(settings, LLM(settings), load_browser_pool(settings))
    recorder = ReplayRecorder(settings.replay_dir)
    sinks: list[Any] = [ConsolePrinter(), recorder, StoreSink(store)]
    try:
        if args.cmd == "scan":
            _, domain = normalize_target(args.target)
            sid = await create_scan_row(store, target=args.target.strip(), domain=domain, kind="scan")
            print(f"scan {sid}  (replay later: kavach replay {sid})", flush=True)
            await run_scan(args.target, store=store, sinks=sinks, ctx=ctx, scan_id=sid)
        elif args.cmd == "hunt":
            label = "hunt: " + (", ".join(args.seeds) or "default seeds")
            sid = await create_scan_row(store, target=label, domain="hunt", kind="hunt")
            print(f"hunt {sid}  (replay later: kavach replay {sid})", flush=True)
            await run_hunt(
                args.seeds, store=store, sinks=sinks, ctx=ctx, max_queries=args.max_queries, scan_id=sid
            )
        else:  # twins
            _, host = normalize_target(args.domain)
            sid = await create_scan_row(store, target=host, domain=host, kind="twins")
            print(f"twins {sid}  (replay later: kavach replay {sid})", flush=True)
            await run_twins(host, store=store, sinks=sinks, ctx=ctx, scan_id=sid)
        scan = await store.get_scan(sid)
        if scan and scan.get("headline"):
            print(f"\n{scan.get('level') or 'unknown'}: {scan['headline']}", flush=True)
        return 0
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    finally:
        recorder.close_all()
        await store.close()


def _replay(args: argparse.Namespace, settings: Settings) -> int:
    sid = _valid_scan_id(args.scan_id)
    if sid is None:
        print("error: scan id must be a UUID", file=sys.stderr)
        return 2
    path = ReplayRecorder(settings.replay_dir).path_for(sid)
    if not path.is_file():
        print(f"no replay file for {sid} in {settings.replay_dir}", file=sys.stderr)
        return 1
    printer = ConsolePrinter()
    previous = None
    for ev in ReplayRecorder.read(path):
        if previous is not None and not args.no_delay:
            time.sleep(min(1.0, max(0.0, (ev.ts - previous).total_seconds())))
        previous = ev.ts
        printer.show(ev)
    return 0


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "apps.api.kavach_api.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        log_level="info",
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kavach", description="Kavach: detect hacked official websites")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="scan one URL or domain")
    p.add_argument("target")

    p = sub.add_parser("hunt", help="hunt for spam suspects, then confirm the top official ones")
    p.add_argument("--max-queries", type=int, default=8)
    p.add_argument("seeds", nargs="*")

    p = sub.add_parser("twins", help="look for lookalike domains")
    p.add_argument("domain")

    p = sub.add_parser("serve", help="run the API")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8001)

    p = sub.add_parser("replay", help="replay a finished scan from its JSONL file")
    p.add_argument("scan_id")
    p.add_argument("--no-delay", action="store_true", help="print without the original timing")
    return parser


def main(argv: list[str] | None = None) -> int:
    if os.name == "nt":
        os.system("")  # enables ANSI colour codes in the Windows console
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # Telugu and other text must never crash the printer
    args = build_parser().parse_args(argv)
    if args.cmd == "serve":
        return _serve(args)
    if args.cmd == "replay":
        return _replay(args, get_settings())
    return asyncio.run(_run_async(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
