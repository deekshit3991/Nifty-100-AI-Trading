"""paper tracking: each evening's decision, fixed once the next session opens"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "paper_day",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("decision", JSONB, nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("on_time", sa.Boolean, nullable=False),
        sa.Column("first_values", JSONB),
        sa.Column("run_id", sa.BigInteger))


def downgrade() -> None:
    op.drop_table("paper_day")
