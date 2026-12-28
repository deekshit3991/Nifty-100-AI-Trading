"""corporate actions are reference data; drop the unused price check"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("corporate_action", "price_check")


def downgrade() -> None:
    op.add_column("corporate_action", sa.Column("price_check", sa.String(20), nullable=True))
