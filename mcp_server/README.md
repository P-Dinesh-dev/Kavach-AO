# Kavach MCP server

Exposes Kavach to MCP clients (Claude Code, Claude Desktop). It calls the Kavach HTTP API, so the API must be running (`kavach serve`, port 8001 by default).

## Tools

| Tool | Returns |
|---|---|
| `scan_domain(target)` | `{scan_id, verdict}`. Starts a scan, polls until it finishes (up to 300 s). |
| `check_link(url)` | `{verdict, findings}`. Runs a scan on one URL. |
| `get_watchlist()` | List of confirmed-compromised sites not yet cleared. |
| `get_scan(scan_id)` | One scan: status, findings, verdict. |

If a scan does not finish within 300 s, the verdict has `level: "unknown"` and `timed_out: true`. That means retry later. It is never reported as clean.

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `KAVACH_API_URL` | `http://localhost:8001` | Base URL of the Kavach API |

The server reads only this environment variable. It never reads `.env`.

## Run

```
<repo>/.venv/Scripts/python.exe -m mcp_server      # stdio transport
```

`uv sync` installs the project in editable mode, so the command works from any working directory.

## Claude Code

```
claude mcp add --transport stdio kavach --env KAVACH_API_URL=http://localhost:8001 -- "<repo>/.venv/Scripts/python.exe" -m mcp_server
```

Or add it to `.mcp.json` / `~/.claude.json`:

```json
{
  "mcpServers": {
    "kavach": {
      "type": "stdio",
      "command": "<repo>/.venv/Scripts/python.exe",
      "args": ["-m", "mcp_server"],
      "env": { "KAVACH_API_URL": "http://localhost:8001" }
    }
  }
}
```

## Claude Desktop

Add this to `claude_desktop_config.json` under `mcpServers`, then restart Claude Desktop:

```json
"kavach": {
  "command": "<repo>/.venv/Scripts/python.exe",
  "args": ["-m", "mcp_server"],
  "env": { "KAVACH_API_URL": "http://localhost:8001" }
}
```

Replace `<repo>` with the path to the Kavach checkout.
