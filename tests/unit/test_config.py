from typing import Any

import pytest
from pydantic import ValidationError

from job_agent.config import Settings


def _settings(**overrides: Any) -> Settings:
    # _env_file=None: tests must not read a developer's real .env
    return Settings(_env_file=None, **overrides)


def test_defaults_load_without_secrets() -> None:
    settings = _settings()
    assert settings.telegram_bot_token is None
    assert settings.database_url.startswith("postgresql+psycopg://")


def test_plain_postgres_url_is_normalised_to_psycopg() -> None:
    settings = _settings(database_url="postgresql://u:p@host:5432/db")
    assert settings.database_url == "postgresql+psycopg://u:p@host:5432/db"


def test_non_postgres_url_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _settings(database_url="sqlite:///x.db")


def test_blank_env_values_count_as_unset() -> None:
    settings = _settings(telegram_bot_token="", google_sheet_id="  ", chrome_path="")
    assert settings.telegram_bot_token is None
    assert settings.google_sheet_id is None
    assert settings.chrome_path is None
    assert settings.presence_report()["TELEGRAM_BOT_TOKEN"] is False


def test_presence_report_never_contains_secret_values() -> None:
    settings = _settings(telegram_bot_token="tg-test-secret-value")
    report = settings.presence_report()
    assert report["TELEGRAM_BOT_TOKEN"] is True
    assert "tg-test-secret-value" not in repr(report)
    assert "tg-test-secret-value" not in repr(settings)
