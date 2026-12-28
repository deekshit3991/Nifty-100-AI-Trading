"""The one-time study of measures. Not scheduled: see the plan in app/study.py."""
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import StrategyReport
from ..strategy import STUDY
from ..study import YEAR, load, report


def run(ctx):
    with session_scope() as s:
        p = load(s)
        if len(p.days) < 2 * YEAR:
            ctx.step("Not enough price history yet")
            return
        real = {d: float(c) for d, c in s.execute(text("""select b.session_date, b.close from market_bar b join instrument i on i.id = b.instrument_id
            where i.symbol = 'NIFTY100 EQL WGT' and b.interval = 'day'"""))}
        done = report(p, real, ctx.step)
        values = dict(session_date=p.days[-1], report=done, computed_at=now_utc(), run_id=ctx.run_id)
        s.execute(insert(StrategyReport).values(version=STUDY, **values).on_conflict_do_update(index_elements=("version",), set_=values))
    ctx.step(f"{sum(x['passes'] for x in done['measures'])} measures and {sum(x['passes'] for x in done['portfolios'])} portfolios pass", 1)
