"""only the buy list stays: the tables of the older strategies, backtests and paper tracking go"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

GONE = ("trade_idea", "idea_day", "three_pm", "sector_strength", "strategy_day", "strategy_report", "paper_day")
JOBS = ("strategy", "study", "paper", "ideas", "ideas_live")


def upgrade() -> None:
    for t in GONE:
        op.drop_table(t)
    op.execute(f"delete from job where status = 'queued' and name in {JOBS}")  # nothing could run them any more


def downgrade() -> None:
    raise NotImplementedError("Their contents are deleted. Restore a backup made before 30 December 2026 instead.")
