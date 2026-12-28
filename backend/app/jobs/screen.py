"""Score every company for every session again. It takes seconds, and picks up late filings and corrected prices."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import StockScore
from ..regime import holidays, next_open
from ..screen import VERSION, Track, details, live_checks, load, parts_of, score_day, tidy
from . import enqueue

KEYS = ("session_date", "instrument_id", "version")


def run(ctx):
    with session_scope() as s:
        companies, sessions = load(s)
        closed, X = holidays(s), StockScore
        stored = {(d, i): (None if q is None else float(q), None if v is None else float(v), parts) for d, i, q, v, parts in s.execute(
            select(X.session_date, X.instrument_id, X.quality, X.valuation, X.parts).where(X.version == VERSION))}
    if not sessions:
        ctx.step("No prices yet")
        return
    ctx.step("Reading results")
    tracks, changed = [Track(c, sessions) for c in companies], 0
    for n, day in enumerate(sessions):
        latest, now = day == sessions[-1], now_utc()
        if n % 100 == 0:
            ctx.step(f"Scoring {day}")
        scored = score_day(tracks, day)
        rows = [dict(session_date=day, instrument_id=r.track.c.id, version=VERSION, quality=tidy(r.quality.score), valuation=tidy(r.priced.score),
                     parts=parts_of(r), computed_at=now, run_id=ctx.run_id) for r in scored]
        if latest:
            with session_scope() as s:
                behind = details(scored, *live_checks(s, companies, day, now, closed))
            for r in rows:
                r["detail"] = behind[r["instrument_id"]]
        else:  # days before any score would only fill the table with blanks
            rows = [r for r in rows if (r["quality"], r["valuation"]) != (None, None) or (day, r["instrument_id"]) in stored]
        fresh = [r for r in rows if latest or stored.get((day, r["instrument_id"])) != (r["quality"], r["valuation"], r["parts"])]
        if not fresh:
            continue
        with session_scope() as s:
            stmt = insert(X).values(fresh)
            s.execute(stmt.on_conflict_do_update(index_elements=KEYS, set_={k: stmt.excluded[k] for k in fresh[0] if k not in KEYS}))
            # What could be read before the next session opened. Later corrections never change it.
            if latest and now < next_open(day, closed):
                s.execute(X.__table__.update().where(X.session_date == day, X.version == VERSION, X.published_at.is_(None)).values(
                    published_quality=X.quality, published_valuation=X.valuation, published_at=now))
        changed += len(fresh)
    ctx.details.update(changed=changed)
    ctx.step(f"{changed} scores new or changed", changed)
    with session_scope() as s:
        enqueue(s, "paper", "follow-up")
        enqueue(s, "strategy", "follow-up")
