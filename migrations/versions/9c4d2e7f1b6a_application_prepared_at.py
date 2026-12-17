"""application prepared_at

Revision ID: 9c4d2e7f1b6a
Revises: 7b2e4c9d1a3f
Create Date: 2026-12-17 20:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c4d2e7f1b6a'
down_revision: Union[str, Sequence[str], None] = '7b2e4c9d1a3f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """When `apply` last prepared the resume (scoring alone no longer counts as "prepared")."""
    op.add_column(
        "applications", sa.Column("prepared_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Backfill from the dated folder `apply` writes to: .../applications/YYYY-MM-DD/<file>.pdf
    op.execute(
        """
        UPDATE applications
        SET prepared_at = to_date(substring(resume_path from 'applications/(\\d{4}-\\d{2}-\\d{2})/'),
                                  'YYYY-MM-DD')
        WHERE resume_path ~ 'applications/\\d{4}-\\d{2}-\\d{2}/'
        """
    )


def downgrade() -> None:
    op.drop_column("applications", "prepared_at")
