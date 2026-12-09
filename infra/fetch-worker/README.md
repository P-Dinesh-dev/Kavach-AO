# Kavach fetch worker

A small HTTP service that fetches one public page from wherever it runs and returns the result as JSON.
The multi-region scanner calls one worker per cloud region, so a site that behaves differently for
visitors in another country or data centre shows up.

It is passive: plain HTTP only, no JavaScript, binary downloads refused, bodies capped. It uses the same
`tools/http.py` as the main app.

## Endpoints

- `POST /fetch` with JSON `{"url": "https://...", "profile": "mobile_google" | "googlebot" | "desktop"}`
  and header `X-Kavach-Token: <FETCH_WORKER_TOKEN>`. Returns a `FetchResult`. Wrong or missing token: `401`.
- `GET /health` returns `{"region": "<WORKER_REGION>", "ok": true}`. No token needed.

## Configuration (environment variables)

| Variable | Meaning |
|---|---|
| `FETCH_WORKER_TOKEN` | Shared secret. Required; if empty, every `/fetch` call is refused. Use a long random value, e.g. `openssl rand -hex 32`. |
| `WORKER_REGION` | A label such as `eu-west` or `ap-south`. Shown in `/health`. |

Keep the token out of the image and out of git. Pass it at run time (or via your cloud's secret store).

## Run locally

From the repository root:

```
docker build -f infra/fetch-worker/Dockerfile -t kavach-fetch-worker .
docker run --rm -p 8080:8080 -e FETCH_WORKER_TOKEN=<token> -e WORKER_REGION=local kavach-fetch-worker
curl http://127.0.0.1:8080/health
```

Without Docker (from the repository root, using the project's own Python):

```
FETCH_WORKER_TOKEN=<token> WORKER_REGION=local scripts/py -m uvicorn --app-dir infra/fetch-worker app:app --port 8095
```

## Run in a cloud region

1. Build the image once and push it to a registry that the target region can pull from.
2. On any container host in the region (a VM with Docker, or a managed container service), run it with
   `FETCH_WORKER_TOKEN` and `WORKER_REGION` set, port 8080 exposed.
3. Put TLS in front of it (a reverse proxy or the platform's HTTPS endpoint). The token travels in a header,
   so do not expose the plain-HTTP port on the public internet.
4. Register the worker in the main app's `.env`, comma-separated, as `name=https://host`:
   `FETCH_WORKERS=eu=https://fw-eu.example:8443,ap=https://fw-ap.example:8443`
   and set the same `FETCH_WORKER_TOKEN` there.

The worker only needs outbound internet access. It holds no state and needs no database.

## Notes

- A worker answers for itself only. If it times out or refuses the token, the scanner reports that region
  as not checked. It never counts it as clean.
- The image runs as a non-root user and copies only `tools/`, `agents/core/` and `app.py`.
