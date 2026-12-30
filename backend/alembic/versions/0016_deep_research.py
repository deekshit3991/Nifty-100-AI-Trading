"""deep research on one company, asked for on its page and written by a Claude cloud task"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "deep_report", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), nullable=False),
        sa.Column("request_id", sa.String(40), nullable=False, unique=True), sa.Column("status", sa.String(10), nullable=False), sa.Column("asked_at", TS, nullable=False), sa.Column("sent", JSONB),
        sa.Column("run_url", sa.Text), sa.Column("finished_at", TS), sa.Column("error", sa.Text), sa.Column("run_date", sa.Date), sa.Column("verdict", sa.String(25)), sa.Column("headline", sa.Text), sa.Column("report", JSONB))
    op.create_index("ix_deep_report_stock", "deep_report", ["instrument_id", "asked_at"])
    op.create_index("uq_deep_report_active", "deep_report", ["instrument_id"], unique=True, postgresql_where=sa.text("status in ('starting','running')"))


def downgrade() -> None:
    op.drop_table("deep_report")
