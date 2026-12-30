"""the latest price once a minute, the time a stop or target was touched, and recommendations you skipped"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
price = lambda name, **k: sa.Column(name, sa.Numeric(14, 4), **k)


def upgrade() -> None:
    op.add_column("buy_idea", sa.Column("skipped_at", TS))
    op.add_column("buy_order", sa.Column("touched_at", TS))
    op.create_table(
        "live_price", sa.Column("instrument_id", sa.Integer, sa.ForeignKey("instrument.id"), primary_key=True), price("price", nullable=False), price("low"), price("high"), price("previous_close"),
        sa.Column("quoted_at", TS, nullable=False), sa.Column("fetched_at", TS, nullable=False))


def downgrade() -> None:
    op.drop_table("live_price")
    op.drop_column("buy_order", "touched_at")
    op.drop_column("buy_idea", "skipped_at")
