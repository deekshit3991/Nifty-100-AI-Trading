"""buy list: scores among the Nifty 500, the companies recommended each day, and the purchases approved with pretend money"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
price = lambda name, **k: sa.Column(name, sa.Numeric(14, 4), **k)
score = lambda name, **k: sa.Column(name, sa.Numeric(4, 1), **k)
stock = lambda **k: sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), **k)


def upgrade() -> None:
    op.create_table(
        "wide_score", sa.Column("session_date", sa.Date, primary_key=True), stock(primary_key=True), sa.Column("version", sa.String(10), primary_key=True),
        score("quality"), score("valuation"), sa.Column("parts", JSONB, nullable=False), sa.Column("detail", JSONB),
        sa.Column("computed_at", TS, nullable=False), sa.Column("run_id", sa.BigInteger))
    op.create_index("ix_wide_score_stock", "wide_score", ["instrument_id", "session_date"])
    op.create_table(
        "buy_day", sa.Column("session_date", sa.Date, primary_key=True), sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("live", sa.Boolean, nullable=False), sa.Column("decided_at", TS, nullable=False), sa.Column("companies", sa.Integer, nullable=False),
        sa.Column("background", JSONB, nullable=False), sa.Column("near", JSONB, nullable=False), sa.Column("run_id", sa.BigInteger))
    op.create_table(
        "buy_idea", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("version", sa.String(10), nullable=False),
        stock(nullable=False, index=True), sa.Column("sector_id", sa.Integer, sa.ForeignKey("instrument.id")), sa.Column("session_date", sa.Date, nullable=False),
        sa.Column("live", sa.Boolean, nullable=False), sa.Column("given_at", TS, nullable=False), price("price", nullable=False), price("stop", nullable=False), price("target", nullable=False),
        score("quality", nullable=False), score("valuation", nullable=False), score("base", nullable=False), score("research", nullable=False), score("conviction", nullable=False),
        sa.Column("index_ok", sa.Boolean, nullable=False), sa.Column("reasons", JSONB, nullable=False), sa.Column("facts", JSONB, nullable=False),
        sa.Column("counted", sa.Boolean), price("entry"), sa.Column("exit_date", sa.Date), price("exit"), sa.Column("exit_kind", sa.String(10)), sa.Column("sessions", sa.SmallInteger),
        sa.Column("result_pct", sa.Numeric(9, 4)), sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("version", "instrument_id", "session_date"))
    op.create_index("ix_buy_idea_day", "buy_idea", ["session_date"])
    op.create_table(
        "buy_order", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("idea_id", sa.BigInteger, sa.ForeignKey("buy_idea.id"), nullable=False), stock(nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False), sa.Column("status", sa.String(10), nullable=False), sa.Column("approved_at", TS, nullable=False),
        sa.Column("bought_at", TS), price("entry"), price("stop"), price("target"), sa.Column("sell_asked_at", TS), sa.Column("sold_at", TS), price("exit"),
        sa.Column("costs", sa.Numeric(14, 2)), sa.Column("dividends", sa.Numeric(14, 2)), sa.Column("profit", sa.Numeric(14, 2)), sa.Column("result_pct", sa.Numeric(9, 4)),
        sa.Column("last_price", sa.Numeric(14, 4)), sa.Column("last_date", sa.Date), sa.Column("touched", sa.String(10)), sa.Column("touched_on", sa.Date),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()))
    op.create_index("uq_buy_order_open", "buy_order", ["instrument_id"], unique=True, postgresql_where=sa.text("status in ('waiting','held','selling')"))


def downgrade() -> None:
    for t in ("buy_order", "buy_idea", "buy_day", "wide_score"):
        op.drop_table(t)
