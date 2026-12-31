"""your own view of a company you did not buy, and what each company does"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
price = lambda name, **k: sa.Column(name, sa.Numeric(14, 4), **k)


def upgrade() -> None:
    op.create_table(
        "stock_view", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False), price("level"), sa.Column("reasons", JSONB, nullable=False), sa.Column("note", sa.Text, nullable=False), sa.Column("made_at", TS, nullable=False), price("price_then"),
        sa.Column("reached_at", TS), price("reached_price"), sa.Column("ended_at", TS), sa.Column("ended_how", sa.String(10)))
    op.create_index("ix_stock_view_stock", "stock_view", ["instrument_id", "made_at"])
    op.create_index("uq_stock_view_open", "stock_view", ["instrument_id"], unique=True, postgresql_where=sa.text("ended_at is null"))
    op.create_table(
        "business_text", sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True), sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), nullable=False), sa.Column("request_id", sa.String(40), nullable=False),
        sa.Column("status", sa.String(10), nullable=False), sa.Column("by_itself", sa.Boolean, nullable=False), sa.Column("asked_at", TS, nullable=False), sa.Column("run_url", sa.Text), sa.Column("finished_at", TS), sa.Column("error", sa.Text),
        sa.Column("written_on", sa.Date), sa.Column("body", JSONB), sa.UniqueConstraint("request_id", "instrument_id"))
    op.create_index("ix_business_text_stock", "business_text", ["instrument_id", "asked_at"])
    op.create_index("uq_business_text_active", "business_text", ["instrument_id"], unique=True, postgresql_where=sa.text("status in ('starting','running')"))


def downgrade() -> None:
    op.drop_table("business_text")
    op.drop_table("stock_view")
