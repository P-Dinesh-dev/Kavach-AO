"""All configuration comes from environment variables / .env. Never hard-code secrets."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore")

    # Database
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    database_url: str = ""

    # Models
    groq_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    paid_model_api_key: str = ""
    paid_model_name: str = ""
    # LiteLLM model ids, in fallback order. Override in .env if a provider changes its list.
    model_fast: str = "groq/openai/gpt-oss-20b"
    model_strong: str = "groq/openai/gpt-oss-120b"
    model_fallbacks: str = (
        "gemini/gemini-3.5-flash,"
        "openrouter/nvidia/nemotron-3.5-super-vl:free,"
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"
    )
    embedding_model: str = "gemini/gemini-embedding-001"

    # Tracing
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Search & intel
    serpapi_api_key: str = ""
    brave_api_key: str = ""
    sarvam_api_key: str = ""
    google_safe_browsing_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Browser desktops (remote Docker on the friend's laptop or the Azure VM).
    # Comma-separated Playwright server ws endpoints and matching noVNC URLs, one per desktop.
    browser_ws_endpoints: str = "ws://127.0.0.1:3001/,ws://127.0.0.1:3002/,ws://127.0.0.1:3003/"
    novnc_urls: str = (
        "http://127.0.0.1:6081/vnc.html?autoconnect=1&view_only=1&resize=scale,"
        "http://127.0.0.1:6082/vnc.html?autoconnect=1&view_only=1&resize=scale,"
        "http://127.0.0.1:6083/vnc.html?autoconnect=1&view_only=1&resize=scale"
    )
    # Tunnel address -> name inside the remote Docker network, used only when the remote browser opens a URL.
    # e.g. "127.0.0.1:8088=lab.kavach.test:8088" for the lab. Empty for real sites.
    browser_url_aliases: str = ""
    # Accept loopback/IP and *.test targets (the replica lab). Keep False on any public deployment.
    allow_lab_targets: bool = False
    human_typing_delay_ms: int = 90
    human_mouse_steps: int = 25

    # Multi-region scanning: remote fetch workers, "name=url" pairs, e.g. "eu=https://fw-eu.example:8080".
    # The local machine always counts as region "local". Workers require the shared token header.
    fetch_workers: str = ""
    fetch_worker_token: str = ""
    # Go high-speed fetcher (services/fetcher-go). Empty = use the Python fetcher.
    fastfetch_url: str = ""

    # Limits & politeness
    per_domain_min_interval_s: float = 2.0
    http_timeout_s: float = 20.0
    agent_max_steps: int = 40
    agent_time_limit_s: int = 240  # hunts, sweeps and other long runs
    # A full scan must finish in under 2 minutes (hackathon R1/NFR): checkers in parallel, then Pathfinder,
    # then the report. Each agent also keeps its own internal budget below these caps.
    scan_checker_limit_s: int = 80
    scan_pathfinder_limit_s: int = 18  # at most; less when the checkers used more of the total
    scan_translator_limit_s: int = 34  # at most; less when earlier phases used more of the total
    scan_total_budget_s: int = 115  # the whole scan, prepare to finish
    llm_judge_timeout_s: float = 60.0  # one structured AI judgement; slower answers fall back to the rules
    quick_llm_judge_timeout_s: float = 15.0  # the same, in a Quick scan (< 2 min)
    # Distinct suspect sites a hunt or sweep checks live with Chameleon (env KAVACH_HUNT_CONFIRM_LIMIT).
    hunt_confirm_limit: int = Field(
        default=6, validation_alias=AliasChoices("KAVACH_HUNT_CONFIRM_LIMIT", "hunt_confirm_limit")
    )

    # PII guard (agents/core/pii.py): mask Indian personal details before text goes to a hosted model,
    # and put them back in the answer. Turn off only for debugging.
    pii_guard: bool = Field(default=True, validation_alias=AliasChoices("KAVACH_PII_GUARD", "pii_guard"))
    pii_restore: bool = Field(default=True, validation_alias=AliasChoices("KAVACH_PII_RESTORE", "pii_restore"))
    # Rate for showing list-price costs in rupees on the dashboard (env KAVACH_USD_INR).
    usd_inr_rate: float = Field(default=85.0, validation_alias=AliasChoices("KAVACH_USD_INR", "usd_inr_rate"))

    # Storage
    data_dir: Path = ROOT / "data"
    redis_url: str = "redis://127.0.0.1:6379/0"
    api_cors_origins: str = "http://localhost:3000"

    # Access control for public deployments. Empty access key = no login (local development).
    # kavach_secret signs session tokens and media tickets; falls back to the access key when empty.
    kavach_access_key: str = ""
    kavach_secret: str = ""
    # Named users (role-based access). Each pair seeds one user at startup, only if that username does not exist yet.
    # Roles: "admin" (everything) and "analyst" (scans and reads, no admin routes). Leave empty to skip.
    kavach_admin_user: str = ""
    kavach_admin_password: str = ""
    kavach_analyst_user: str = ""
    kavach_analyst_password: str = ""

    @property
    def evidence_dir(self) -> Path:
        p = self.data_dir / "evidence"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def replay_dir(self) -> Path:
        p = self.data_dir / "replays"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cache_dir(self) -> Path:
        p = self.data_dir / "cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.model_fallbacks.split(",") if m.strip()]

    @property
    def worker_map(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for pair in self.fetch_workers.split(","):
            if "=" in pair:
                name, url = (x.strip() for x in pair.split("=", 1))
                if name and url:
                    out[name] = url.rstrip("/")
        return out

    @property
    def ws_endpoints(self) -> list[str]:
        return [u.strip() for u in self.browser_ws_endpoints.split(",") if u.strip()]

    @property
    def novnc(self) -> list[str]:
        return [u.strip() for u in self.novnc_urls.split(",") if u.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
