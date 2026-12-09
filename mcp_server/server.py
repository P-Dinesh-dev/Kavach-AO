"""Kavach MCP server. Lets an MCP client (Claude Code, Claude Desktop) scan sites and read results.

Every tool calls the Kavach HTTP API at `KAVACH_API_URL` (default http://localhost:8000).
Run over stdio with `python -m mcp_server`.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any
from urllib.parse import quote

import httpx

try:  # mcp >= 2: FastMCP was renamed to MCPServer
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP

API_URL_ENV = "KAVACH_API_URL"
DEFAULT_API_URL = "http://localhost:8000"
SCAN_TIMEOUT_S = 300.0
POLL_INTERVAL_S = 2.0
HTTP_TIMEOUT_S = 30.0
# Scan states that mean the scan has stopped. A scan that is still running has no verdict yet.
FINISHED_STATES = frozenset({"done", "finished", "completed", "failed", "error"})

mcp = FastMCP("kavach")


def api_base() -> str:
    return os.environ.get(API_URL_ENV, DEFAULT_API_URL).rstrip("/")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=api_base(), timeout=HTTP_TIMEOUT_S)


def _timeout_verdict() -> dict[str, Any]:
    # A timeout is never "clean": report it as unknown so the caller retries.
    return {
        "level": "unknown",
        "headline": f"Scan did not finish within {SCAN_TIMEOUT_S:.0f} s. Retry later.",
        "timed_out": True,
    }


def _is_finished(body: dict[str, Any]) -> bool:
    return str(body.get("status", "")).lower() in FINISHED_STATES or body.get("verdict") is not None


async def _start_scan(client: httpx.AsyncClient, target: str) -> str:
    resp = await client.post("/api/scans", json={"target": target})
    resp.raise_for_status()
    return str(resp.json()["scan_id"])


async def _wait_for_scan(client: httpx.AsyncClient, scan_id: str) -> dict[str, Any] | None:
    """Poll the scan until it finishes. Returns None if SCAN_TIMEOUT_S passes first."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SCAN_TIMEOUT_S
    while True:
        resp = await client.get(f"/api/scans/{quote(scan_id, safe='')}")
        resp.raise_for_status()
        body: dict[str, Any] = resp.json()
        if _is_finished(body):
            return body
        if loop.time() >= deadline:
            return None
        await asyncio.sleep(POLL_INTERVAL_S)


@mcp.tool()
async def scan_domain(target: str) -> dict[str, Any]:
    """Scan a domain (for example "example.gov.in") for signs of a hacked site. Waits up to 300 s.

    Returns {scan_id, verdict}. A verdict with level "unknown" means the scan did not finish; retry later.
    """
    async with _client() as client:
        scan_id = await _start_scan(client, target)
        body = await _wait_for_scan(client, scan_id)
    if body is None:
        return {"scan_id": scan_id, "verdict": _timeout_verdict()}
    return {"scan_id": scan_id, "verdict": body.get("verdict")}


@mcp.tool()
async def check_link(url: str) -> dict[str, Any]:
    """Check one URL live by running a scan on it. Waits up to 300 s.

    Returns {verdict, findings}. Findings are the agent findings for this URL.
    """
    async with _client() as client:
        scan_id = await _start_scan(client, url)
        body = await _wait_for_scan(client, scan_id)
    if body is None:
        return {"verdict": _timeout_verdict(), "findings": []}
    return {"verdict": body.get("verdict"), "findings": body.get("findings", [])}


@mcp.tool()
async def get_watchlist() -> list[Any]:
    """List the watchlist: sites Kavach has confirmed as compromised and not yet cleared."""
    async with _client() as client:
        resp = await client.get("/api/watchlist")
        resp.raise_for_status()
        return resp.json()


@mcp.tool()
async def get_scan(scan_id: str) -> dict[str, Any]:
    """Fetch one scan by id: its status, findings and verdict."""
    async with _client() as client:
        resp = await client.get(f"/api/scans/{quote(scan_id, safe='')}")
        resp.raise_for_status()
        return resp.json()


def main() -> None:
    mcp.run(transport="stdio")
