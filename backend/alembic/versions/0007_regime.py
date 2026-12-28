"""market regime score"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "regime_score",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("version", sa.String(10), primary_key=True),
        sa.Column("score", sa.Numeric(5, 2)),
        sa.Column("regime", sa.String(10), nullable=False),
        sa.Column("components", JSONB, nullable=False),
        sa.Column("computed_at", TS, nullable=False),
        sa.Column("published_score", sa.Numeric(5, 2)),
        sa.Column("published_regime", sa.String(10)),
        sa.Column("published_at", TS),
        sa.Column("run_id", sa.BigInteger))


def downgrade() -> None:
    op.drop_table("regime_score")
