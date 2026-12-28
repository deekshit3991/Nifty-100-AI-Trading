"""Check this evening's companies against the strategy, then run its backtest again on the latest data."""
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import StrategyDay, StrategyReport
from ..regime import holidays, next_open
from ..strategy import LONG, RECENT, VERSION, candidates, due_in, load, report, screen_details


def run(ctx):
    ctx.step("Reading prices")
    with session_scope() as s:
        m = load(s)
        if len(m.sessions) < LONG + RECENT:
            ctx.step("Not enough price history yet")
            return
        day, closed, D = m.sessions[-1], holidays(s), StrategyDay
        found, now = candidates(m, screen_details(s, day), due_in(s, day, closed)), now_utc()
        stmt = insert(D).values(session_date=day, version=VERSION, candidates=found, computed_at=now, run_id=ctx.run_id)
        s.execute(stmt.on_conflict_do_update(index_elements=("session_date", "version"), set_={k: stmt.excluded[k] for k in ("candidates", "computed_at", "run_id")}))
        # What could be read before the next session opened. Later corrections never change it.
        if now < next_open(day, closed):
            s.execute(D.__table__.update().where(D.session_date == day, D.version == VERSION, D.published_at.is_(None)).values(
                published_candidates=D.candidates, published_at=now))
        s.commit()  # the evening's list can be read while the backtest runs
        signals, done = sum(c["state"] == "signal" for c in found), report(m, ctx.step)
        stmt = insert(StrategyReport).values(version=VERSION, session_date=day, report=done, computed_at=now_utc(), run_id=ctx.run_id)
        s.execute(stmt.on_conflict_do_update(index_elements=("version",), set_={k: stmt.excluded[k] for k in ("session_date", "report", "computed_at", "run_id")}))
    ctx.details.update(signals=signals)
    ctx.step(f"{signals} signals on {day}", len(found))
