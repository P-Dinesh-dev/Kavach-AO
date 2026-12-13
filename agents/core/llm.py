"""Model gateway. One call shape for every agent: ask for JSON matching a Pydantic schema.

- Two tiers: "fast" (bulk triage) and "strong" (final judgments, reports).
- Automatic fallback: primary -> settings.fallback_models, in order.
- Every response is validated against the schema; invalid JSON is retried, then rejected.
- Langfuse tracing is enabled when keys are present.
- Data rule: callers must only send public page content (titles, snippets, visible text).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from .events import Emitter
from .settings import Settings, get_settings

log = logging.getLogger("kavach.llm")
T = TypeVar("T", bound=BaseModel)
Tier = Literal["fast", "strong"]


class LLMError(RuntimeError):
    pass


def _extract_json(text: str) -> str:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        return fence.group(1).strip()
    start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
    return text[start:] if start > 0 else text


def _log_usage(model: str, kind: str, *, ok: bool, resp: object = None) -> None:
    """Usage ledger entry (tools/usage.py) for one litellm call. Approved edit: logging is wrapped so it
    can never break a model call. Stores counts, tokens and rate-limit headers only; no prompts or keys."""
    try:
        from tools.usage import parse_model, record

        provider, name = parse_model(model)
        usage = getattr(resp, "usage", None)
        hidden = getattr(resp, "_hidden_params", None)
        headers = hidden.get("additional_headers") if isinstance(hidden, dict) else None
        record(
            provider,
            model=name,
            kind=kind,
            ok=ok,
            tokens_in=getattr(usage, "prompt_tokens", 0) or 0,
            tokens_out=getattr(usage, "completion_tokens", 0) or 0,
            headers=headers,
        )
    except Exception:  # noqa: BLE001 - usage logging must never break a model call
        pass


class LLM:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self._configured = False

    def _configure(self) -> None:
        if self._configured:
            return
        import os

        import litellm

        litellm.drop_params = True
        litellm.suppress_debug_info = True
        if self.s.groq_api_key:
            os.environ.setdefault("GROQ_API_KEY", self.s.groq_api_key)
        if self.s.gemini_api_key:
            os.environ.setdefault("GEMINI_API_KEY", self.s.gemini_api_key)
        if self.s.openrouter_api_key:
            os.environ.setdefault("OPENROUTER_API_KEY", self.s.openrouter_api_key)
        # Tracing: the Langfuse SDK directly (litellm's own langfuse callbacks need an older SDK).
        self._lf = None
        if self.s.langfuse_public_key and self.s.langfuse_secret_key:
            try:
                from langfuse import Langfuse

                self._lf = Langfuse(
                    public_key=self.s.langfuse_public_key,
                    secret_key=self.s.langfuse_secret_key,
                    host=self.s.langfuse_host,
                )
            except Exception as e:  # tracing must never break a scan
                log.warning("langfuse disabled: %s", e)
        self._configured = True

    def _trace_start(self, name: str, model: str, messages: list[dict], tier: str):
        lf = getattr(self, "_lf", None)
        if not lf:
            return None
        try:
            return lf.start_observation(
                name=name, as_type="generation", model=model, input=messages, metadata={"tier": tier}
            )
        except Exception:
            return None

    @staticmethod
    def _trace_end(gen, *, output=None, usage=None, error: str | None = None) -> None:
        if gen is None:
            return
        try:
            details = None
            if usage is not None:
                details = {
                    "input": int(getattr(usage, "prompt_tokens", 0) or 0),
                    "output": int(getattr(usage, "completion_tokens", 0) or 0),
                }
            if error:
                gen.update(level="ERROR", status_message=error[:500])
            else:
                gen.update(output=output, usage_details=details)
            gen.end()
        except Exception:
            pass

    def flush(self) -> None:
        lf = getattr(self, "_lf", None)
        if lf:
            try:
                lf.flush()
            except Exception:
                pass

    def models_for(self, tier: Tier) -> list[str]:
        primary = self.s.model_strong if tier == "strong" else self.s.model_fast
        chain = [primary, *self.s.fallback_models]
        if self.s.paid_model_api_key and self.s.paid_model_name:
            chain.append(self.s.paid_model_name)
        return list(dict.fromkeys(chain))

    async def complete(
        self,
        messages: list[dict],
        *,
        tier: Tier = "fast",
        json_mode: bool = False,
        purpose: str = "",
        emit: Emitter | None = None,
        max_tokens: int = 2000,
        temperature: float = 0.1,
    ) -> str:
        self._configure()
        import litellm

        errors: list[str] = []
        for model in self.models_for(tier):
            kwargs: dict = dict(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=60,
                num_retries=1,
                metadata={"generation_name": purpose or "kavach", "tags": [tier]},
            )
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            if model == self.s.paid_model_name and self.s.paid_model_api_key:
                kwargs["api_key"] = self.s.paid_model_api_key
            gen = self._trace_start(purpose or "kavach", model, messages, tier)
            try:
                resp = await litellm.acompletion(**kwargs)
                text = resp.choices[0].message.content or ""
                usage = getattr(resp, "usage", None)
                _log_usage(model, "completion", ok=True, resp=resp)  # usage ledger (approved edit)
                self._trace_end(gen, output=text, usage=usage)
                if emit:
                    await emit.emit(
                        "llm_call",
                        f"{purpose or 'model call'} ({model})",
                        model=model,
                        purpose=purpose,
                        tokens_in=getattr(usage, "prompt_tokens", None),
                        tokens_out=getattr(usage, "completion_tokens", None),
                    )
                return text
            except Exception as e:  # provider down, rate limited, etc. -> next model
                self._trace_end(gen, error=f"{type(e).__name__}: {e}")
                _log_usage(model, "completion", ok=False)  # usage ledger (approved edit)
                log.warning("model %s failed: %s", model, e)
                errors.append(f"{model}: {type(e).__name__}: {str(e)[:200]}")
        raise LLMError("all models failed: " + " | ".join(errors))

    async def judge(
        self,
        system: str,
        user: str,
        schema: type[T],
        *,
        tier: Tier = "fast",
        purpose: str = "",
        emit: Emitter | None = None,
        attempts: int = 2,
    ) -> T:
        """Ask for JSON matching `schema`. Raises LLMError if no valid answer."""
        schema_json = json.dumps(schema.model_json_schema())
        messages = [
            {
                "role": "system",
                "content": f"{system}\n\nReply with ONE JSON object only, matching this JSON schema:\n{schema_json}",
            },
            {"role": "user", "content": user},
        ]
        last_err = ""
        for _ in range(attempts):
            text = await self.complete(messages, tier=tier, json_mode=True, purpose=purpose, emit=emit)
            try:
                return schema.model_validate_json(_extract_json(text))
            except (ValidationError, ValueError) as e:
                last_err = str(e)[:500]
                messages = [
                    *messages,
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": f"That did not match the schema: {last_err}. Reply with corrected JSON only."},
                ]
        raise LLMError(f"schema validation failed for {schema.__name__}: {last_err}")

    async def stream(
        self, system: str, user: str, *, tier: Tier = "strong", purpose: str = ""
    ) -> AsyncIterator[str]:
        """Stream plain text (Translator's live report). Falls back across models before the first token."""
        self._configure()
        import litellm

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        errors: list[str] = []
        for model in self.models_for(tier):
            gen = self._trace_start(purpose or "kavach-stream", model, messages, tier)
            parts: list[str] = []
            try:
                resp = await litellm.acompletion(
                    model=model, messages=messages, stream=True, max_tokens=3000, temperature=0.3, timeout=90,
                )
                async for chunk in resp:
                    delta = chunk.choices[0].delta.content if chunk.choices else None
                    if delta:
                        parts.append(delta)
                        yield delta
                self._trace_end(gen, output="".join(parts))
                _log_usage(model, "stream", ok=True)  # usage ledger (approved edit)
                return
            except Exception as e:
                self._trace_end(gen, error=f"{type(e).__name__}: {e}")
                _log_usage(model, "stream", ok=False)  # usage ledger (approved edit)
                if parts:  # already streamed text to the viewer: don't splice another model's answer on
                    raise LLMError(f"{model} failed mid-stream: {e}") from e
                errors.append(f"{model}: {e}")
                continue
        raise LLMError("all models failed: " + " | ".join(errors))

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self._configure()
        import litellm

        try:
            resp = await litellm.aembedding(model=self.s.embedding_model, input=texts, dimensions=768)
        except Exception:
            _log_usage(self.s.embedding_model, "embedding", ok=False)  # usage ledger (approved edit)
            raise
        _log_usage(self.s.embedding_model, "embedding", ok=True, resp=resp)  # usage ledger (approved edit)
        return [d["embedding"] for d in resp.data]


class FakeLLM(LLM):
    """Deterministic stand-in for tests: returns `answers[schema.__name__]` or schema defaults."""

    def __init__(self, answers: dict[str, dict] | None = None, text: str = "Test report."):
        super().__init__(Settings())
        self.answers = answers or {}
        self.text = text
        self.calls: list[tuple[str, str]] = []

    async def judge(self, system, user, schema, *, tier="fast", purpose="", emit=None, attempts=2):  # type: ignore[override]
        self.calls.append((schema.__name__, user[:200]))
        return schema.model_validate(self.answers.get(schema.__name__, {}))

    async def complete(self, messages, **kw):  # type: ignore[override]
        return self.text

    async def stream(self, system, user, *, tier="strong", purpose=""):  # type: ignore[override]
        for word in self.text.split(" "):
            yield word + " "

    async def embed(self, texts):  # type: ignore[override]
        return [[float(len(t) % 7), float(len(t) % 11), 1.0] for t in texts]
