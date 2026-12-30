"""trade ideas: prices at 15:00, bulk and block deals, mutual fund holdings, sector rotation, signals and their results"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
price = lambda name, **k: sa.Column(name, sa.Numeric(14, 4), **k)
stock = lambda **k: sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), **k)


def upgrade() -> None:
    op.add_column("shareholding", sa.Column("mutual_pct", sa.Numeric(7, 4)))
    op.create_table(
        "three_pm", stock(primary_key=True), sa.Column("session_date", sa.Date, primary_key=True),
        price("open", nullable=False), price("high", nullable=False), price("low", nullable=False), price("price", nullable=False),
        sa.Column("volume", sa.BigInteger, nullable=False), price("vwap"), price("hour_average"),
        sa.Column("was_below", sa.Boolean, nullable=False), price("fill"),
        sa.Column("live", sa.Boolean, nullable=False), sa.Column("saved_at", TS, nullable=False, server_default=sa.func.now()))
    op.create_index("ix_three_pm_session", "three_pm", ["session_date"])
    op.create_table(
        "large_deal", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), stock(nullable=False),
        sa.Column("kind", sa.String(5), nullable=False), sa.Column("deal_date", sa.Date, nullable=False),
        sa.Column("client", sa.Text, nullable=False), sa.Column("side", sa.String(4), nullable=False),
        sa.Column("quantity", sa.BigInteger, nullable=False), price("price", nullable=False), sa.Column("copy", sa.SmallInteger, nullable=False),
        sa.Column("institution", sa.Boolean, nullable=False), sa.Column("first_seen_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("instrument_id", "kind", "deal_date", "client", "side", "quantity", "price", "copy"))
    op.create_table(
        "sector_strength", stock(primary_key=True), sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("ratio", sa.Numeric(9, 4), nullable=False), sa.Column("momentum", sa.Numeric(9, 4), nullable=False),
        sa.Column("quadrant", sa.String(10), nullable=False))
    op.create_table(
        "idea_day", sa.Column("session_date", sa.Date, primary_key=True), sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("decided_at", TS, nullable=False), sa.Column("companies", sa.Integer, nullable=False), sa.Column("run_id", sa.BigInteger))
    op.create_table(
        "trade_idea", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("version", sa.String(10), nullable=False),
        sa.Column("strategy", sa.String(15), nullable=False), stock(nullable=False),
        sa.Column("sector_id", sa.Integer, sa.ForeignKey("instrument.id")), sa.Column("signal_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(10), nullable=False), sa.Column("live", sa.Boolean, nullable=False), sa.Column("given_at", TS),
        price("signal_price", nullable=False), price("entry"), price("stop", nullable=False), price("target", nullable=False),
        sa.Column("reward_risk", sa.Numeric(8, 3), nullable=False), sa.Column("hold", sa.SmallInteger, nullable=False),
        sa.Column("quantity", sa.Integer), sa.Column("reasons", JSONB, nullable=False), sa.Column("facts", JSONB, nullable=False),
        sa.Column("exit_date", sa.Date), price("exit"), sa.Column("exit_kind", sa.String(10)), sa.Column("exit_reason", sa.Text),
        sa.Column("sessions", sa.SmallInteger), sa.Column("result_pct", sa.Numeric(9, 4)), sa.Column("lead_pct", sa.Numeric(9, 4)),
        sa.Column("profit", sa.Numeric(14, 2)), sa.Column("costs", sa.Numeric(14, 2)), sa.Column("next_day_up", sa.Boolean),
        sa.Column("next_day_green", sa.Boolean), sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("version", "strategy", "instrument_id", "signal_date"))
    op.create_index("ix_trade_idea_status", "trade_idea", ["status", "signal_date"])
    op.create_index("ix_trade_idea_instrument_id", "trade_idea", ["instrument_id"])


def downgrade() -> None:
    for name in ("trade_idea", "idea_day", "sector_strength", "large_deal", "three_pm"):
        op.drop_table(name)
    op.drop_column("shareholding", "mutual_pct")
