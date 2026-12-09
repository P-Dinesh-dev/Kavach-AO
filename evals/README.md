# Kavach evals

Scores the agents against a hand-labelled set of URLs.

```
python -m evals.run                      # live: chameleon over the full dataset
python -m evals.run --agent chameleon --limit 5
python -m evals.run --offline            # canned outputs, no network or keys (CI)
```

Results go to `evals/results/<timestamp>.json` and `.md`. The markdown has the metrics table and a per-item table.

## Files

- `dataset.jsonl`: one labelled item per line. Fields: `id`, `url`, `domain`, `label` (`compromised` | `clean`), `kind` (`cloaking` | `injected_spam` | `indexed_spam` | `redirect_hijack` | `suspicious_subdomain` | null for clean), `source`, `checked` (YYYY-MM-DD), `notes`.
- `dataset.py`: loads and validates the dataset (every line parses, labels and kinds valid, ids unique, dates real).
- `metrics.py`: scoring. An agent's findings map to `compromised` if any confirming kind is present, `unknown` if `retry_later` is present (or nothing usable), otherwise `clean`.
- `run.py`: runner and CLI. Live mode uses `agents.core.run_with_limits`. Agents are imported lazily.

## Metrics

- Precision, recall and F1 are computed over decided items only.
- `recall_incl_unknown` counts undecided compromised items as misses. Use it to see whether an agent is only looking good by abstaining.
- `unknown` is never counted as clean. A timeout is "retry later", not "clean".
- Per-kind recall counts an item as detected if the agent reported any confirming kind.

## Dataset coverage

- The four live cases from `HANDOVER.md` §5 (Banpur, NDMC, KLS College, KBP College), labelled compromised with their kinds.
- Ten well-known official sites, labelled clean. These are assumed clean and were not re-verified live.
- Lab cases (`http://lab:8088/...`) from `lab/server.py`. The lab hostname resolves only on the compose network. The soft-404 path is labelled clean.
- **Left out:** the cleaned cases (IIEST Shibpur, Bishop's College, Bhavkunj School, SU) and the removed Maharashtra subdomains. `HANDOVER.md` gives no domains for them, so they are not in the dataset. Add them once the domains are known, as `clean` with notes "previously compromised; cleaned", or as compromised-historic only if the scorer should count them.

## Live labels go stale

The live labels were true on 6–8 Dec 2026. Sites get cleaned, taken down, or re-infected. Re-check each item before trusting a score. The runner prints the ids whose `checked` date is more than 30 days old. The NDMC portal was unreachable on 7 Dec 2026, so expect `retry_later` for it until it is back.

## Langfuse

If `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set, a live run uploads the dataset to the Langfuse dataset `kavach-eval` and logs one trace per item plus a summary F1 score per agent. The upload is best effort. Failures are logged and never fail the run. Offline runs never upload.
