"""quote snapshots and price flags"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "quote_snapshot",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("captured_at", TS, primary_key=True),
        sa.Column("quoted_at", TS, nullable=False),
        sa.Column("last_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("average_price", sa.Numeric(14, 4)),
        sa.Column("volume", sa.BigInteger),
        sa.Column("best_bid", sa.Numeric(14, 4)),
        sa.Column("best_ask", sa.Numeric(14, 4)),
        sa.Column("spread_bps", sa.Numeric(12, 4)),
        sa.Column("buy_quantity", sa.BigInteger),
        sa.Column("sell_quantity", sa.BigInteger),
        sa.Column("lower_circuit", sa.Numeric(14, 4)),
        sa.Column("upper_circuit", sa.Numeric(14, 4)),
        sa.Column("depth", JSONB),
        sa.Column("run_id", sa.BigInteger),
    )
    op.create_table(
        "price_flag",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("interval", sa.String(10), primary_key=True),
        sa.Column("ts", TS, primary_key=True),
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("session_date", sa.Date, nullable=False),
        sa.Column("note", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("price_flag")
    op.drop_table("quote_snapshot")
