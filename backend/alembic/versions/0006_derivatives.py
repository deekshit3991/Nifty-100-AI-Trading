"""futures and options"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

PRICE = sa.Numeric(14, 4)


def upgrade() -> None:
    op.create_table(
        "future_bar",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("position", sa.SmallInteger, primary_key=True, autoincrement=False),
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("close", PRICE, nullable=False),
        sa.Column("volume", sa.BigInteger, nullable=False),
        sa.Column("oi", sa.BigInteger, nullable=False),
        sa.Column("run_id", sa.BigInteger))
    op.create_table(
        "option_summary",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("expiry", sa.Date, primary_key=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("spot", PRICE, nullable=False),
        sa.Column("future_price", PRICE),
        sa.Column("call_oi", sa.BigInteger, nullable=False),
        sa.Column("put_oi", sa.BigInteger, nullable=False),
        sa.Column("call_volume", sa.BigInteger, nullable=False),
        sa.Column("put_volume", sa.BigInteger, nullable=False),
        sa.Column("implied_volatility", sa.Numeric(8, 4)),
        sa.Column("top_call_strike", PRICE),
        sa.Column("top_put_strike", PRICE),
        sa.Column("run_id", sa.BigInteger))
    op.create_table(
        "option_strike",
        sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True),
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("expiry", sa.Date, primary_key=True),
        sa.Column("strike", PRICE, primary_key=True),
        *(sa.Column(f"{side}_{name}", kind) for side in ("call", "put") for name, kind in (
            ("oi", sa.BigInteger), ("volume", sa.BigInteger), ("price", PRICE), ("iv", sa.Numeric(8, 4)))))


def downgrade() -> None:
    for table in ("option_strike", "option_summary", "future_bar"):
        op.drop_table(table)
