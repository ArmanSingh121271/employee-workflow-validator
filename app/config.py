"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized settings for the Employee Workflow Validator platform."""

    app_name: str = "Employee Workflow Validator"
    app_env: str = "development"
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    database_url: str = "sqlite:///./workflow_validator.db"

    isolation_mode: str = "subprocess"
    validation_default_timeout_seconds: int = 5
    validation_max_timeout_seconds: int = 30
    validation_max_memory_mb: int = 256
    validation_cpu_limit_seconds: int = 5
    validation_runner_image: str = "python:3.12-slim"

    authorized_reviewers: str = "manager-1,pm-lead,reviewer-1"
    api_base_url: str = "http://127.0.0.1:8000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def authorized_reviewer_list(self) -> List[str]:
        """Return normalized list of authorized reviewer identifiers."""
        return [r.strip() for r in self.authorized_reviewers.split(",") if r.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
