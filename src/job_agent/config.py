"""Application settings, loaded from environment / `.env` and validated at startup."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Secrets: optional at load time so non-network commands still work;
    # components that need them call `require_*` helpers.
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    google_credentials_file: Path | None = None
    google_sheet_id: str | None = None
    monid_api_key: SecretStr | None = None  # optional, paid: `fetch-deep` only (D-025)

    database_url: str = "postgresql+psycopg://job_agent:job_agent@localhost:5432/job_agent"

    private_dir: Path = Path("private")
    raw_dir: Path = Path("private/raw")
    output_dir: Path = Path("private/output")
    # Gmail job alerts (D-031): saved Google sign-ins, one file per account (git-ignored).
    gmail_token_dir: Path = Path("private/google")
    # One always-current workbook, refreshed after every command that changes the tracker.
    tracker_file: Path = Path("private/output/job-tracker.xlsx")
    # Optional morning run of `job-agent daily` (D-032); applied by `schedule sync` / start.sh.
    # /hunt ends by opening the tracker on the Scored sheet (`job-agent open-tracker`).
    open_tracker_after_hunt: bool = True
    schedule_enabled: bool = False
    schedule_time: str = "08:30"

    @field_validator("schedule_time")
    @classmethod
    def _hh_mm(cls, value: str) -> str:
        from job_agent.schedule import parse_time

        parse_time(value)
        return value.strip()

    auto_export: bool = True
    # `fill` uses its own Chrome profile that persists between runs (git-ignored), so sites
    # see a returning browser instead of a blank one each time: fewer CAPTCHAs. No stealth.
    browser_profile_dir: Path = Path("private/browser-profile")
    chrome_path: str | None = None  # defaults to the standard macOS Chrome location
    raw_retention_days: int = Field(default=30, ge=1, le=365)
    timezone: str = "Asia/Kolkata"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["text", "json"] = "text"  # text = logfmt key=value; json = JSON lines

    # Network defaults (seconds) — every external call must use a timeout.
    http_timeout_s: float = Field(default=20.0, gt=0, le=120)
    # Company boards fetched in parallel (I/O-bound); kept low to stay polite to each API.
    http_concurrency: int = Field(default=8, ge=1, le=16)

    @field_validator(
        "telegram_bot_token",
        "telegram_chat_id",
        "google_credentials_file",
        "google_sheet_id",
        "monid_api_key",
        "chrome_path",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # `KEY=` in .env means "not set", not "set to an empty string".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("database_url")
    @classmethod
    def _postgres_only(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("database_url must be a PostgreSQL URL")
        # Normalise to the psycopg 3 driver for SQLAlchemy.
        return value.replace("postgresql://", "postgresql+psycopg://", 1)

    def presence_report(self) -> dict[str, bool]:
        """Which optional settings are configured — never exposes values."""
        return {
            "TELEGRAM_BOT_TOKEN": self.telegram_bot_token is not None,
            "TELEGRAM_CHAT_ID": self.telegram_chat_id is not None,
            "GOOGLE_CREDENTIALS_FILE": bool(
                self.google_credentials_file and self.google_credentials_file.is_file()
            ),
            "GOOGLE_SHEET_ID": self.google_sheet_id is not None,
            "MONID_API_KEY": self.monid_api_key is not None,
            "private/ directory": self.private_dir.is_dir(),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
