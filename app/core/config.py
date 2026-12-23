from functools import lru_cache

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
