"""job source monid

Revision ID: 7b2e4c9d1a3f
Revises: 1944c5b36303
Create Date: 2026-12-17 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '7b2e4c9d1a3f'
down_revision: Union[str, Sequence[str], None] = '1944c5b36303'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BEFORE = "'greenhouse', 'lever', 'ashby', 'linkedin', 'naukri', 'indeed', 'gmail_alert', 'yc', 'wellfound', 'manual'"


def upgrade() -> None:
    """Allow job_sightings.source = 'monid' (hand-written: non-native enum CHECK)."""
    op.drop_constraint(op.f("ck_job_sightings_job_source"), "job_sightings", type_="check")
    op.create_check_constraint(
        op.f("ck_job_sightings_job_source"), "job_sightings", f"source IN ({_BEFORE}, 'monid')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM job_sightings WHERE source = 'monid'")
    op.drop_constraint(op.f("ck_job_sightings_job_source"), "job_sightings", type_="check")
    op.create_check_constraint(
        op.f("ck_job_sightings_job_source"), "job_sightings", f"source IN ({_BEFORE})"
    )
