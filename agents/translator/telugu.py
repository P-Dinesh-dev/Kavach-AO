"""Telugu translation: Sarvam's translate API when a key is set, otherwise the LLM."""

from __future__ import annotations

import re

import httpx

from agents.core import LLM, Emitter

from .prompts import TELUGU_SYSTEM

SARVAM_URL = "https://api.sarvam.ai/translate"
SARVAM_CHUNK = 900  # Sarvam's input limit per request is 1000 characters; stay under it
LLM_CHUNK = 3000


class TeluguError(RuntimeError):
    pass


def split_text(text: str, limit: int) -> list[str]:
    """Split on blank lines and sentence/word boundaries; each chunk is at most `limit` characters."""
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text.strip()):
        para = para.strip()
        while len(para) > limit:
            cut = para.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit
            pieces.append(para[:cut].rstrip())
            para = para[cut:].lstrip()
        if para:
            pieces.append(para)

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if current and len(current) + 2 + len(piece) <= limit:
            current = f"{current}\n\n{piece}"
        else:
            if current:
                chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


async def sarvam_translate(text: str, api_key: str, *, timeout_s: float) -> str:
    """English to Telugu through Sarvam. Raises TeluguError; never includes the key in messages."""
    parts: list[str] = []
    headers = {"api-subscription-key": api_key, "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        for chunk in split_text(text, SARVAM_CHUNK):
            body = {
                "input": chunk,
                "source_language_code": "en-IN",
                "target_language_code": "te-IN",
                "mode": "formal",
                "model": "mayura:v1",
                "enable_preprocessing": False,
            }
            try:
                resp = await client.post(SARVAM_URL, headers=headers, json=body)
            except httpx.HTTPError as e:
                raise TeluguError(f"Sarvam request failed ({type(e).__name__})") from e
            if resp.status_code != 200:
                raise TeluguError(f"Sarvam returned HTTP {resp.status_code}")
            try:
                parts.append(str(resp.json()["translated_text"]).strip())
            except (ValueError, KeyError, TypeError) as e:
                raise TeluguError("Sarvam returned an unexpected answer") from e
    result = "\n\n".join(p for p in parts if p)
    if not result:
        raise TeluguError("Sarvam returned no text")
    return result


async def llm_translate(llm: LLM, text: str, *, emit: Emitter | None = None) -> str:
    """English to Telugu through the strong model. Raises TeluguError or LLMError."""
    parts: list[str] = []
    for chunk in split_text(text, LLM_CHUNK):
        out = await llm.complete(
            [{"role": "system", "content": TELUGU_SYSTEM}, {"role": "user", "content": chunk}],
            tier="strong",
            purpose="translator-telugu",
            max_tokens=4000,
            emit=emit,
        )
        parts.append(out.strip())
    result = "\n\n".join(p for p in parts if p)
    if not result:
        raise TeluguError("model returned no Telugu text")
    return result

