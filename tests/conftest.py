"""Shared test setup."""

from collections.abc import Iterator

import pytest

from job_agent.config import get_settings


@pytest.fixture(autouse=True)
def _no_workbook_refresh(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """CLI commands must not rewrite the real private/output/job-tracker.xlsx during tests."""
    monkeypatch.setenv("AUTO_EXPORT", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
