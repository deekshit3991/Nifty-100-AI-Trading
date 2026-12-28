"""stock screen: shareholding, exchange notices and scores"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "shareholding",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), nullable=False, index=True),
        sa.Column("source_url", sa.Text, nullable=False, unique=True),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("published_at", TS, nullable=False),
        sa.Column("is_revision", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("promoter_pct", sa.Numeric(7, 4), nullable=False),
        sa.Column("pledged_pct", sa.Numeric(7, 4)),
        sa.Column("foreign_pct", sa.Numeric(7, 4)),
        sa.Column("domestic_pct", sa.Numeric(7, 4)),
        sa.Column("status", sa.String(10), nullable=False, server_default="listed"),
        sa.Column("error", sa.Text),
        sa.Column("first_seen_at", TS, nullable=False, server_default=sa.func.now()))
    op.create_table(
        "exchange_notice",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("kind", sa.String(15), primary_key=True),
        sa.Column("on_date", sa.Date, primary_key=True),
        sa.Column("note", sa.Text, primary_key=True),
        sa.Column("first_seen_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False))
    op.create_table(
        "stock_score",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("quality", sa.Numeric(4, 1)),
        sa.Column("valuation", sa.Numeric(4, 1)),
        sa.Column("parts", JSONB, nullable=False),
        sa.Column("detail", JSONB),
        sa.Column("computed_at", TS, nullable=False),
        sa.Column("published_quality", sa.Numeric(4, 1)),
        sa.Column("published_valuation", sa.Numeric(4, 1)),
        sa.Column("published_at", TS),
        sa.Column("run_id", sa.BigInteger))


def downgrade() -> None:
    for t in ("stock_score", "exchange_notice", "shareholding"):
        op.drop_table(t)
