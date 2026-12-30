"""Nifty 500: mark the companies of the wider list, which only the buy ideas use"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("instrument", sa.Column("in_500", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("instrument", "in_500")
