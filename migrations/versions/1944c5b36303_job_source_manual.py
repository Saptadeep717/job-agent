"""job source manual

Revision ID: 1944c5b36303
Revises: 5c41af32b542
Create Date: 2026-12-17 04:52:20.232722

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1944c5b36303'
down_revision: Union[str, Sequence[str], None] = '5c41af32b542'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Allow job_sightings.source = 'manual' (hand-written: non-native enum CHECK)."""
    op.drop_constraint(op.f("ck_job_sightings_job_source"), "job_sightings", type_="check")
    op.create_check_constraint(
        op.f("ck_job_sightings_job_source"),
        "job_sightings",
        "source IN ('greenhouse', 'lever', 'ashby', 'linkedin', 'naukri', 'indeed', 'gmail_alert', 'yc', 'wellfound', 'manual')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM job_sightings WHERE source = 'manual'")
    op.drop_constraint(op.f("ck_job_sightings_job_source"), "job_sightings", type_="check")
    op.create_check_constraint(
        op.f("ck_job_sightings_job_source"),
        "job_sightings",
        "source IN ('greenhouse', 'lever', 'ashby', 'linkedin', 'naukri', 'indeed', 'gmail_alert', 'yc', 'wellfound')",
    )
