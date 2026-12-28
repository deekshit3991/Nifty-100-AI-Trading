"""Store this evening's paper decisions, then work out both portfolios again."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import PaperDay, StrategyReport
from ..paper import BEGIN, VERSION, Prices, decide, held, index_lists, play, report
from ..regime import holidays, next_open
from ..strategy import load, tidy


def run(ctx, begin=BEGIN):
    ctx.step("Reading prices")
    with session_scope() as s:
        closed, D = holidays(s), PaperDay
        stored = {d: x for d, x in s.execute(select(D.session_date, D.decision).where(D.version == VERSION))}
        used = {i for x in stored.values() for i in (*x["all"], *x["fair"], *(d["id"] for d in x["buy"]))}
        m = load(s, used | set(held(s)))
        if begin not in m.number:
            ctx.step(f"Starts after the session of {begin}")
            return
        p, day, lists = Prices(m), m.sessions[-1], index_lists(s)
        # Until the next session opens, the latest evening is decided again from the newest scores. After that it is fixed.
        fixed = {d: x for d, x in stored.items() if d != day or now_utc() >= next_open(day, closed)}
        decisions = dict(fixed)
        r = play(p, m.number[begin], decisions, lambda t, book: decide(p, t, book, lists) or stored.get(p.days[t]))
        now, values = now_utc(), {x["date"]: {k: round(v, 2) for k, v in x.items() if k != "date"} for x in r.line}
        for d, x in decisions.items():
            if x is None or d in fixed:
                continue
            row = dict(session_date=d, version=VERSION, decision=tidy(x, 6), decided_at=now, on_time=now < next_open(d, closed), first_values=values.get(d), run_id=ctx.run_id)
            stmt = insert(D).values(row)
            s.execute(stmt.on_conflict_do_update(index_elements=("session_date", "version"), set_={k: stmt.excluded[k] for k in ("decision", "decided_at", "on_time", "first_values", "run_id")}))
        done = tidy(report(p, m.number[begin], r, decisions, closed), 4)
        values = dict(session_date=day, report=done, computed_at=now, run_id=ctx.run_id)
        s.execute(insert(StrategyReport).values(version=VERSION, **values).on_conflict_do_update(index_elements=("version",), set_=values))
    waiting = decisions.get(day) is None
    ctx.details.update(waiting=waiting)
    ctx.step(f"No scores for {day} yet, so no decision" if waiting else f"Decided for the session after {day}", 1)
