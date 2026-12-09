"""Remote fetch worker: a passive page fetch from wherever this container runs (one cloud region).

POST /fetch   {url, profile}  -> FetchResult JSON. Needs header X-Kavach-Token == FETCH_WORKER_TOKEN.
GET  /health                  -> {region, ok}. No token: it reveals only the region name.

It reuses tools.http, so the same rules apply as in the main app: binaries are refused, bodies are capped,
redirects are recorded, and no JavaScript runs. The token is compared in constant time; if no token is
configured, every /fetch request is refused.
"""

import hmac
import os
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from tools import http as fetcher

app = FastAPI(title="Kavach fetch worker", version="0.1.0")


def _token_ok(presented: str | None) -> bool:
    expected = os.environ.get("FETCH_WORKER_TOKEN", "")
    if not expected or not presented:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))


async def require_token(x_kavach_token: str | None = Header(default=None)) -> None:
    if not _token_ok(x_kavach_token):
        raise HTTPException(status_code=401, detail="missing or wrong X-Kavach-Token")


class FetchRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    profile: Literal["googlebot", "mobile_google", "desktop"] = "mobile_google"


@app.get("/health")
async def health() -> dict[str, object]:
    return {"region": os.environ.get("WORKER_REGION", "unknown"), "ok": True}


@app.post("/fetch", dependencies=[Depends(require_token)])
async def fetch_page(req: FetchRequest) -> dict:
    if not req.url.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="url must start with http:// or https://")
    result = await fetcher.fetch(req.url, req.profile)
    return result.model_dump(mode="json")
