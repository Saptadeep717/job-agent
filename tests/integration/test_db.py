import pytest
from sqlalchemy import text

from job_agent.db import make_engine

pytestmark = pytest.mark.integration


def test_database_connection() -> None:
    """Requires `docker compose up -d db`. Run with: uv run pytest -m integration"""
    with make_engine().connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1
