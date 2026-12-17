"""pay in any currency

Revision ID: 4b8e1f2a9c3d
Revises: 30776aa9da1f
Create Date: 2026-12-17 21:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4b8e1f2a9c3d'
down_revision: Union[str, Sequence[str], None] = '30776aa9da1f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Pay as yearly amount + currency (was INR-only LPA). Existing values are carried over."""
    op.add_column("jobs", sa.Column("pay_min", sa.Float(), nullable=True))
    op.add_column("jobs", sa.Column("pay_max", sa.Float(), nullable=True))
    op.add_column("jobs", sa.Column("pay_currency", sa.String(length=3), nullable=True))
    op.execute(
        "UPDATE jobs SET pay_min = pay_min_lpa * 100000, pay_max = pay_max_lpa * 100000, "
        "pay_currency = 'INR' WHERE pay_min_lpa IS NOT NULL"
    )
    op.drop_column("jobs", "pay_max_lpa")
    op.drop_column("jobs", "pay_min_lpa")


def downgrade() -> None:
    op.add_column("jobs", sa.Column("pay_min_lpa", sa.Float(), nullable=True))
    op.add_column("jobs", sa.Column("pay_max_lpa", sa.Float(), nullable=True))
    op.execute(  # only INR can be expressed in LPA; other currencies are dropped on downgrade
        "UPDATE jobs SET pay_min_lpa = pay_min / 100000, pay_max_lpa = pay_max / 100000 "
        "WHERE pay_currency = 'INR'"
    )
    op.drop_column("jobs", "pay_currency")
    op.drop_column("jobs", "pay_max")
    op.drop_column("jobs", "pay_min")
