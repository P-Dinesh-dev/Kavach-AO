# fastfetch (Go batch fetcher)

High-throughput batch HTTP fetcher for Kavach. It does the same job as `tools/http.py` (passive
fetch, crawler profiles, redirect hop recording, binary refusal, per-host politeness) for many URLs
at once. Standard library only, no third-party modules.

Python callers use `tools.fastfetch.fetch_batch`. When `FASTFETCH_URL` is empty or the service is
down, the Python fetcher takes over.

## API

`POST /fetch-batch`

```json
{"urls": ["https://example.gov.in/"], "profile": "googlebot", "max_body": 3145728}
```

- `profile`: `googlebot` (default), `mobile_google` or `desktop`. The User-Agent and headers match `PROFILES` in `tools/http.py`.
- `max_body`: optional. Defaults to 3 MB and is clamped to 3 MB.
- Limits: at most 200 URLs per batch, and 1 MB of request JSON.

Response: `{"results": [...]}`, one entry per input URL in the same order. Each entry has the same
keys as `FetchResult` in `tools/models.py`: `url`, `profile`, `final_url`, `status`, `headers`,
`content_type`, `html`, `title`, `redirect_chain` (`[{url, status, location, via}]`), `elapsed_ms`,
`error`, `timed_out`, `blocked_download`.

Errors per URL (bad URL, timeout, connection refused) are reported in that URL's `error` field. The
batch still returns 200. Batch-level problems return 4xx with `{"detail": "..."}`.

`GET /health` returns `{"status": "ok"}`.

## Behaviour

- **Redirects:** followed manually, up to 10. Every 3xx is recorded as a hop with `via: "http"`.
- **Client-side redirects:** the first `<meta http-equiv="refresh">` and up to 3 simple
  `location = "..."` / `location.replace("...")` targets are recorded as hops (`via: "meta"` / `"js"`) and never followed.
- **Binary refusal:** URLs ending in `.apk .apks .xapk .aab .exe .msi .zip .rar .7z .gz .tgz .tar .dmg .iso .bin .pdf .jar .deb .rpm` are refused without a request. Responses with binary content types are refused before the body is read.
- **Body cap:** the body is read up to `max_body` and then cut off. The HTML is decoded as UTF-8 with invalid bytes replaced.
- **Retries:** up to 2 retries (1 s, then 2 s) on 5xx and connection errors. Timeouts are not retried.
- **TLS:** on a certificate error, one retry with verification off. The result gets `x-kavach-tls: invalid` in its headers.
- **Politeness:** at least 2 s between requests to the same registrable host (`wb.gov.in`, `nic.in`, ...). Timers are reserved under a lock, so concurrent requests queue in order.
- **Concurrency:** a global limit of 32 concurrent requests. Each URL in a batch runs in its own goroutine.

## Configuration (environment)

| Variable | Default | Meaning |
|---|---|---|
| `FASTFETCH_ADDR` | `:8090` | listen address |
| `FASTFETCH_CONCURRENCY` | `32` | global concurrent requests |
| `FASTFETCH_MIN_INTERVAL` | `2s` | gap per registrable host |
| `FASTFETCH_TIMEOUT` | `20s` | per-request timeout (includes body read) |

## Build and test

Go is not installed on the Windows PC. The build runs in Docker, and the Dockerfile's build stage
runs `gofmt -l`, `go vet` and `go test ./...`, so a failing test fails the image build.

```sh
docker build -t kavach-fastfetch services/fetcher-go
```

The image is multi-stage: `golang:1.24-alpine` builds a static binary, which runs on
`gcr.io/distroless/static:nonroot` as a non-root user.

Run it on the Kavach compose network, bound to localhost on the host:

```sh
docker run -d --name kavach-fastfetch --network kavach_default -p 127.0.0.1:8090:8090 --restart unless-stopped kavach-fastfetch
```

From another container on that network, the lab is `http://lab.kavach.test:8088/`. Set
`FASTFETCH_URL=http://kavach-fastfetch:8090` for the Python side when it runs inside the network.

## Known limits

- Only UTF-8 is decoded. Pages in windows-1252 or other legacy charsets get replacement characters where they are non-ASCII.
- Timeouts cover the whole request, including the body read, not each read separately as `httpx` does.
- No proxy support. Environment proxies are ignored.
- Per-host throttle state is kept in memory and not pruned.
