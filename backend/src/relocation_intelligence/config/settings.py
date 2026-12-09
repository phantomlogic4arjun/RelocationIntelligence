from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Relocation Intelligence"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg://relocation_app:change-me@localhost:5432/relocation_intelligence"
    )

    llm_provider: Literal["ollama", "openrouter"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    openrouter_api_key: str = ""
    openrouter_model: str = ""
    ollama_timeout_seconds: float = 120.0
    openrouter_timeout_seconds: float = 120.0

    census_api_key: str = ""
    bls_api_key: str = ""
    fbi_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
