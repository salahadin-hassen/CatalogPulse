"""Runtime settings, read from the environment (or a git-ignored .env file).

Secrets (the database URL may carry a password) only ever come from the
environment; nothing sensitive is stored in source control.
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from catalogpulse import __version__


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CATALOGPULSE_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://catalogpulse@127.0.0.1:5434/catalogpulse"

    # Crawler identity and politeness defaults; a source config may only tighten these.
    # Operators should append a contact URL via CATALOGPULSE_USER_AGENT for client work.
    user_agent: str = f"CatalogPulse/{__version__} (data-extraction demo crawler; polite, rate-limited)"
    request_timeout_s: float = 15.0
    max_retries: int = 3
    backoff_base_s: float = 0.5
    backoff_cap_s: float = 20.0
    max_retry_after_s: float = 60.0
    log_json: bool = False
    # Browser origins allowed to call the API directly (the Vite dev server proxies instead).
    cors_origins: list[str] = ["http://localhost:5180", "http://127.0.0.1:5180"]
    log_level: str = "INFO"
    # Browser connector (Playwright). None = Playwright's bundled Chromium; "chrome" = installed Google Chrome.
    browser_channel: str | None = None
    browser_nav_timeout_s: float = 20.0
    browser_render_timeout_s: float = 10.0
    # Minimum seconds between runs of one source started from the API. 0 = no limit
    # (local use). A public deployment sets this so visitors can't crawl back to back.
    run_cooldown_s: int = 0

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Hosting platforms hand out postgres:// or postgresql:// URLs; use psycopg 3."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
