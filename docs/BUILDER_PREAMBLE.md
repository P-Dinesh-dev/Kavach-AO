# Builder preamble (read before your brief)

Repo: `C:\Users\Master Dragoo\Pictures\Kavach-AlphaOmega` (Windows 11; the Bash tool is Git Bash). Kavach finds hacked Indian official websites (gambling/SEO spam injection, cloaking, hijacked subdomains) and explains them to admins.

1. Read `CONTRACT.md` fully, then `agents/core/*.py` and `tools/models.py`. Those are **frozen**: import, never edit. Read `HANDOVER.md` §5 (field research) for real-world patterns.
2. **Python environment:** Avast blocks the venv's own `python.exe`, so **always** run Python through the wrapper: `scripts/py -m pytest tests/<area> -q`, and lint with `.venv/Scripts/ruff.exe check <your folders>`. **Never** run `uv sync`, `uv add`, `uv lock`, `uv run`, `pip install`, or `.venv/Scripts/python.exe`. Need a package not in `pyproject.toml`? Don't install it: ask in your report. Commands that take over ~2 minutes: run them in the background.
2b. **STRICT RULE: never delete anything you did not create in this task** (files, folders, containers, images, database rows). Before deleting even your own files, think twice; prefer leaving them and reporting. Throwaway Docker containers must use `--rm`.
3. **Stay in your folders.** Other builders are working in parallel on the rest. Code against the signatures in CONTRACT.md even if the module isn't written yet; in tests, monkeypatch those functions (e.g. `monkeypatch.setattr("tools.search.site_search", fake)`) and import them lazily inside functions or via `import tools.search as search` so patches apply.
4. Never read/print/edit `.env`. Never run git. Never deploy or create cloud resources. Don't delete files you didn't create.
5. **Safety:** passive only. Public pages and public search results. No logins, scanning, brute force, exploitation or form submission on target sites. Never download binaries. Never visit gambling links: record their URL/domain only.
6. Tests must pass **offline** (use `respx` for HTTP, `agents.core.FakeLLM` for models). Live tests: `@pytest.mark.network`; don't spend SerpAPI quota in tests (250/month total).
7. Every LLM call goes through `self.llm.judge(...)` with a Pydantic schema, has a rule-based fallback on `LLMError`, and sends only public page text (truncate to ~6000 chars).
8. Use `await self.step(emit, "…")` for each visible step, written for a watching human ("Searching Google for gambling pages on example.gov.in").
9. Final report, **under 300 words**: files created, test results (paste the pass/fail line), what's unverified, and any contract change you need.
