"""strategy: the backtest report and each evening's candidates"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "strategy_report",
        sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("session_date", sa.Date, nullable=False),
        sa.Column("report", JSONB, nullable=False),
        sa.Column("computed_at", TS, nullable=False),
        sa.Column("run_id", sa.BigInteger))
    op.create_table(
        "strategy_day",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("candidates", JSONB, nullable=False),
        sa.Column("computed_at", TS, nullable=False),
        sa.Column("published_candidates", JSONB),
        sa.Column("published_at", TS),
        sa.Column("run_id", sa.BigInteger))


def downgrade() -> None:
    op.drop_table("strategy_day")
    op.drop_table("strategy_report")
