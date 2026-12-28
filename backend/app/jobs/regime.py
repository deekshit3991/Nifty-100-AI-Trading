"""Score every session again. It takes seconds, and picks up corrected prices and late macro values."""
from sqlalchemy import select

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import RegimeScore
from ..regime import VERSION, WARMUP, holidays, load, next_open, score_day


def run(ctx):
    with session_scope() as s:
        m, closed = load(s), holidays(s)
        stored = {r.session_date: r for r in s.scalars(select(RegimeScore).where(RegimeScore.version == VERSION))}
        changed = 0
        for n, day in enumerate(m.sessions[WARMUP - 1:]):
            if n % 100 == 0:
                ctx.step(f"Scoring {day}")
            new, now = score_day(m, day), now_utc()
            row = stored.get(day) or RegimeScore(session_date=day, version=VERSION)
            if row.computed_at is None or (row.components, row.regime) != (new["components"], new["regime"]):
                row.score, row.regime, row.components = new["score"], new["regime"], new["components"]
                row.computed_at, row.run_id = now, ctx.run_id
                changed += 1
            # What could be read before the next session opened. Later corrections never change it.
            if row.published_at is None and day == m.sessions[-1] and now < next_open(day, closed):
                row.published_score, row.published_regime, row.published_at = row.score, row.regime, now
            s.add(row)
        ctx.details.update(changed=changed)
    ctx.step(f"{changed} sessions new or changed", changed)
