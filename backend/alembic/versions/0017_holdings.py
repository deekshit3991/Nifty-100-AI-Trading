"""the company shares in the Kite account"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

price = lambda name, **k: sa.Column(name, sa.Numeric(14, 4), **k)


def upgrade() -> None:
    op.create_table(
        "holding", sa.Column("isin", sa.String(12), primary_key=True), sa.Column("symbol", sa.String(40), nullable=False), sa.Column("exchange", sa.String(10), nullable=False), sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id")),
        sa.Column("quantity", sa.Integer, nullable=False), price("average_price", nullable=False), price("last_price"), price("previous_close"), sa.Column("read_at", sa.DateTime(timezone=True), nullable=False))


def downgrade() -> None:
    op.drop_table("holding")
