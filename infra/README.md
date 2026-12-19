# Kavach infrastructure: live browser desktops, lab, API

## Architecture

```
 this PC                                  remote Docker host (remote Docker host, `friend` context, ssh docker-host)
 ─────────                                ─────────────────────────────────────────────────────────────
 API / orchestrator (later: compose "full")
   tools/browser.py  ──ws──► 127.0.0.1:3001 ──┐   desktop1  (Xvfb :99, fluxbox, x11vnc, noVNC, playwright run-server)
                     ──ws──► 127.0.0.1:3002 ──┼─► desktop2  ...
                     ──ws──► 127.0.0.1:3003 ──┘   desktop3
 dashboard (iframe) ──────► 127.0.0.1:6081-6083 ──► noVNC, view-only
 tools/http.py (plain HTTP, no browser)            lab  (python stdlib, lab.kavach.test alias) :8088
 redis  ──────────────────► 127.0.0.1:6379         redis:7-alpine
                                                    All published ports bind 127.0.0.1 on the remote host.
                     SSH tunnel: scripts/tunnel.ps1 (or tunnel.sh) forwards them to this PC.
```

Each desktop is one container built from `infra/desktop/`. Inside it, `entrypoint.sh` starts:

1. Xvfb on `:99`, 1366x768x24
2. fluxbox (window manager)
3. x11vnc on `localhost:5900` only, view-only, no password (reachable only inside the container)
4. websockify serving noVNC on `:6080`
5. `playwright run-server --port 3000 --host 0.0.0.0` (Playwright 1.50.0). Each client connection launches a **headed** Chromium on `:99`.

Clients send launch options in the `x-playwright-launch-options` header (`tools/browser.py` does this). The
container runs as `pwuser`. If any of the five processes exits, the container exits and the restart policy brings
it back.

## Ports

| Service  | Container port | Host (remote, 127.0.0.1) | Tunnel to this PC | Purpose                      |
|----------|----------------|--------------------------|-------------------|------------------------------|
| desktop1 | 3000 / 6080    | 3001 / 6081              | 3001 / 6081       | Playwright ws / noVNC        |
| desktop2 | 3000 / 6080    | 3002 / 6082              | 3002 / 6082       |                              |
| desktop3 | 3000 / 6080    | 3003 / 6083              | 3003 / 6083       |                              |
| lab      | 8088           | 8088                     | 8088              | fictional college replica    |
| redis    | 6379           | 6379                     | 6379              |                              |
| api      | 8000           | not published            | not forwarded     | profile `full` only          |

The desktops reach the lab as `http://lab:8088/`. The lab's JavaScript redirect goes to `lab.kavach.test`, which is
a network alias for the lab service on the compose network.

## Start and stop

Run from this PC (uses the `friend` docker context; override with `KAVACH_DOCKER_CONTEXT`):

```powershell
.\scripts\desktops-up.ps1      # build + up: desktop1..3, lab, redis
.\scripts\tunnel.ps1           # keep open while the backend runs (or: scripts/tunnel.sh)
.\scripts\desktops-down.ps1    # stop + remove those containers (images and volumes stay)
```

The full stack, API included (profile `full`, needs `uv.lock` and `.env` on this PC):

```bash
docker --context friend compose --profile full up -d --build
```

Health and logs:

```bash
docker --context friend ps
docker --context friend logs -f kavach-desktop1-1    # compose names it <project>-<service>-1
```

## Dashboard embeds noVNC

`GET /api/desktops` returns `[{id, novnc_url, busy}]`. Each `novnc_url` is the tunnel URL
(`http://127.0.0.1:608n/vnc.html?autoconnect=1&view_only=1&resize=scale`). The Agent theatre puts it in an
`<iframe>`. The view is view-only, so the operator watches and cannot drive the browser.

## RAM and capacity

The remote host has 8 GB and 12 CPUs. Each desktop is capped at `mem_limit: 1500m` with `shm_size: 1gb`. Chromium
plus Xvfb and fluxbox typically needs 600-900 MB per desktop while a page is open. **Plan for 3 to 5 live desktops**
with other apps running, not more. Each extra desktop is an extra SSH tunnel pair and one more compose service.

## Verify

```bash
# noVNC answers inside a desktop
docker --context friend exec <desktop1-container> curl -s localhost:6080/vnc.html | head

# lab cloaking, by User-Agent and Referer
curl -s -A "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" http://127.0.0.1:8088/ | head
curl -s -A "Mozilla/5.0 (Linux; Android 14; Pixel 7) Mobile" -e https://www.google.com/ http://127.0.0.1:8088/
```

The integration test (needs the remote desktops reachable from the test machine):

```bash
uv run pytest tests/browser -q -m docker
```

## Security notes

- Nothing is published on the LAN. All ports bind 127.0.0.1 on the remote host.
- VNC is `-localhost`, view-only, with no password. It is reachable only inside the desktop container.
- Playwright run-server has no auth. Anyone who can reach its port can drive a browser. Keep it loopback-only.
- Downloads are blocked (`accept_downloads=False`, and `.apk`/`.exe`/`.zip` requests are aborted).
- The lab contains no real gambling domains. Spam links use `*.example`.
