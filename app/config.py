"""Application configuration with environment variable support."""

import os
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).parent.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Database
    database_url: str = Field(default=f"sqlite:///{BASE_DIR}/data/offintel.db")

    # API
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)
    api_workers: int = Field(default=1)

    # Scheduler
    scheduler_run_time: str = Field(default="08:00")
    scheduler_timezone: str = Field(default="UTC")

    # Scraping
    request_timeout: int = Field(default=30)
    max_retries: int = Field(default=3)
    delay_between_requests: float = Field(default=1.5)
    concurrent_requests: int = Field(default=5)

    # User Agents - comma separated in env, parsed to list
    user_agents_raw: str = Field(default="", alias="user_agents")

    # Summarization (optional)
    openai_api_key: Optional[str] = Field(default=None)
    openai_model: str = Field(default="gpt-4o-mini")
    local_llm_url: Optional[str] = Field(default=None)
    local_llm_model: str = Field(default="llama3.2")

    # Logging
    log_level: str = Field(default="INFO")
    log_file: Path = Field(default=BASE_DIR / "logs" / "offintel.log")

    # Output
    output_dir: Path = Field(default=BASE_DIR / "data" / "output")
    site_output_dir: Path = Field(default=BASE_DIR / "site")
    site_domain: str = Field(default="cybernews.lynx-security.study")
    site_name: str = Field(default="CyberNews")
    max_stories_per_day: int = Field(default=10)
    days_to_keep: int = Field(default=30)

    # Feature Flags
    enable_ai_summary: bool = Field(default=False)
    enable_html_dashboard: bool = Field(default=True)
    enable_deduplication: bool = Field(default=True)

    # Rate Limiting
    rate_limit_per_minute: int = Field(default=30)

    @property
    def user_agents(self) -> List[str]:
        """Parse user agents from comma-separated string."""
        if not self.user_agents_raw:
            return [
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            ]
        return [ua.strip() for ua in self.user_agents_raw.split(",") if ua.strip()]

    @field_validator("log_file", "output_dir", "site_output_dir", mode="before")
    @classmethod
    def parse_paths(cls, v):
        if isinstance(v, str):
            return Path(v)
        return v

    def ensure_directories(self) -> None:
        """Create necessary directories if they don't exist."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.site_output_dir.mkdir(parents=True, exist_ok=True)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)


# Global settings instance
settings = Settings()
settings.ensure_directories()
