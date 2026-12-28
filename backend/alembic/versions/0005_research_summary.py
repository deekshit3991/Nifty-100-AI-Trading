"""executive summary and watch list on research runs"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("research_run", sa.Column("executive_summary", sa.Text))
    op.add_column("research_run", sa.Column("watch", JSONB))


def downgrade() -> None:
    op.drop_column("research_run", "watch")
    op.drop_column("research_run", "executive_summary")
