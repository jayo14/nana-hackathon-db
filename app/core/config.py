from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NHI_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://nhi:nhi@localhost:5432/nhi"
    redis_url: str = "redis://localhost:6379/0"
    api_keys: str = ""
    tavily_api_key: str = ""
    github_token: str = ""
    firecrawl_api_key: str = ""
    extraction_model: str = "claude-opus-5-6"
    # Publish extracted records at once, marked unverified. Off: they wait for a reviewer.
    auto_publish: bool = True
    # Scheduled jobs spend provider credits. Days are cron syntax: "mon" or "mon,thu".
    schedule_enabled: bool = True
    # Paces calls to providers and websites so a large batch doesn't get us limited or banned.
    jobs_per_minute: int = 10
    discovery_days: str = "mon"
    github_days: str = "tue"
    refresh_days: str = "thu"
    stale_after_days: int = 7
    max_follow: int = 10
    max_refresh: int = 20

    @field_validator("database_url")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        """Hosts such as Render hand out postgresql:// URLs, which would select psycopg2."""
        scheme, sep, rest = url.partition("://")
        if scheme in ("postgres", "postgresql"):
            scheme = "postgresql+psycopg"
        return scheme + sep + rest


@lru_cache
def get_settings() -> Settings:
    return Settings()
