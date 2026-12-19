# ADR 0003: Hosted LLMs with a rule-based fallback

Status: accepted (supersedes an earlier plan to self-host models).

## Context

Several steps benefit from a language model: judging a page summary, picking a safe action for the phone visitor,
explaining a root cause, writing the report, translating to Telugu. The project has no GPU and a free-tier budget. A model
can be slow, wrong, rate-limited or down, and a site's text may contain prompt injection.

## Decision

- Use **hosted providers only**, through LiteLLM, in fallback order Groq, Gemini, OpenRouter, with an optional paid backup
  key (`agents/core/llm.py`, `agents/core/settings.py`: `model_fast`, `model_strong`). No local or self-hosted models.
- Every AI step has a **rule-based fallback** (for example `agents/translator/fallback.py`, rule scoring in
  `tools/scoring.py`). A model failure gives "unknown" or the rule result. It is never reported as "clean".
- **Mask personal details** (e-mail, phone, Aadhaar, PAN, cards, UPI, IFSC) before text reaches a model, and restore them afterwards (`agents/core/pii.py`).
- The model sees compact summaries; the victim simulator chooses only from a fixed menu of safe actions
  (`agents/victim_sim/agent.py`).
- Keep the **trained classifier** (scikit-learn, no network) to take the confident cases (ADR 0006).
- Tests use `FakeLLM`. No test needs a provider or a key.

## Alternatives considered

| Option | Why not |
|---|---|
| Self-host an open model | No GPU, higher cost and upkeep, and slower on the VM we run. Dropped |
| One provider only | One outage or quota stop would stop every scan |
| Models for everything | Slower and less repeatable. Fetching, diffing and scoring are plain code |
| No models at all | Reports would lose plain-language explanation and Telugu translation quality |

## Consequences

- Free-tier quotas and rate limits apply (`docs/LIMITATIONS.md`, items 4 and 6).
- Output is less repeatable than rules, so every finding carries evidence a person can read and the verdict is built from rule-based scoring (`agents/translator/risk.py`).
- The system keeps working with no key at all, with weaker explanations.
