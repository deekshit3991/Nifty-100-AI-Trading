"""The buy list. `live` gives it at 15:00. `run`, in the evening, gives it for a day that was missed and follows every entry and every approved purchase."""
import time as clock
from datetime import date, datetime, time, timedelta

from sqlalchemy import select, text

from .. import buys as B
from .. import support as S
from .. import views
from ..buy_page import background, follow_ideas, follow_orders
from ..core.db import session_scope
from ..core.timeutil import IST, now_ist, now_utc
from ..models import BuyDay, BuyIdea, Instrument
from ..regime import holidays, is_session
from ..trading import due_in, tidy
from . import enqueue
from .prices import current_client

LAST = time(15, 25)  # later than this, nobody could still buy that day
EARLY = time(14, 50)  # a price load that starts after this could still be running at 15:00
SETTLE = 8  # seconds for Kite to finish the candle that ends at 15:00
NEAR = .05


def good_ones(s, eve: date) -> list[Instrument]:
    """The companies with both scores high enough on the evening before."""
    return list(s.scalars(select(Instrument).where(Instrument.in_500, Instrument.id.in_(select(text("instrument_id")).select_from(text("wide_score")).where(
        text("session_date = :d and quality >= :q and valuation >= :v and version = (select max(version) from wide_score)").bindparams(d=eve, q=B.QUALITY_MARK, v=B.VALUATION_MARK)))).order_by(Instrument.symbol)))


def scored_on(s, before: date) -> date | None:
    return s.scalar(text("select max(session_date) from wide_score where session_date < :d"), {"d": before})


def give(ctx, day: date, eve: date, live: bool, charts) -> int:
    """Write the list of `day`. `charts` yields each good company with its charts as of 15:00, or none if they are missing."""
    with session_scope() as s:
        n, due = B.news(s, day), due_in(s, day, holidays(s))
        details = dict(s.execute(text("select instrument_id, detail from wide_score where session_date = :d and detail is not null and version = (select max(version) from wide_score)"), {"d": eve}).all())
        on = {i: d for i, d in s.execute(text("select instrument_id, min(on_date) from exchange_notice where kind = 'results' and on_date > :d group by 1"), {"d": day})}
    ideas, near, checked, now = [], [], 0, now_utc()
    for inst, c in charts:
        if not c or c.s.dates[-1] != day:
            continue
        checked += 1
        pick = next(iter(B.scan(c, day)), None)
        soon = due.get(inst.id, 99) <= 1
        off = ("Results are due by the end of the next session" if soon else B.lacking(pick)) if pick else None
        at = {"symbol": inst.symbol, "name": inst.name, "industry": inst.industry, "price": c.s.c[-1], "quality": c.quality.get(eve), "valuation": c.scores.get(eve)}
        if not pick or off:
            level = B.next_level(c) if not pick else (pick.signal.level, 1 - pick.signal.level.high / pick.price)
            if level and level[1] <= NEAR:
                near.append(at | {"low": level[0].low, "high": level[0].high, "away": 100 * level[1], "why": off})
            continue
        moved = B.moved(n, inst.id, inst.symbol)
        good, bad = B.argue(c, pick, details.get(inst.id), n, moved, on.get(inst.id) if inst.id in due else None)
        base = B.conviction(pick)
        z = pick.signal
        ideas.append(dict(
            version=B.VERSION, instrument_id=inst.id, sector_id=c.sector.s.id if c.sector else None, session_date=day, live=live, given_at=now, price=pick.price,
            stop=pick.price * (1 - B.RULES.stop), target=pick.price * (1 + B.RULES.target), quality=pick.quality, valuation=pick.value, base=base, research=moved[0], conviction=max(0, min(99.9, base + moved[0])),
            index_ok=bool(pick.index), reasons={"lead": B.thesis(pick, details.get(inst.id)), "for": good, "against": bad, "moves": moved[1]},
            facts=tidy({"points": B.points(pick), "levels": [as_json(v) for v in (z.level, z.other) if v], "index": [as_json(v) for v in pick.index[:2]] if pick.index else None,
                            "below": pick.below, "traded": pick.traded, "touched": z.level and c.bars[z.touch][0].isoformat(), "signed": c.bars[z.sign][0].isoformat()}, 4)))
        ctx.step(f"{inst.symbol} is on the list")
    with session_scope() as s:
        s.execute(text("delete from buy_idea where version = :v and session_date = :d and not live and skipped_at is null and not exists (select 1 from buy_order o where o.idea_id = buy_idea.id)"), {"v": B.VERSION, "d": day})
        kept = set(s.scalars(select(BuyIdea.instrument_id).where(BuyIdea.version == B.VERSION, BuyIdea.session_date == day)))
        s.add_all(BuyIdea(**x) for x in ideas if x["instrument_id"] not in kept)
        s.merge(BuyDay(session_date=day, version=B.VERSION, live=live, decided_at=now, companies=checked, background=background(n), near=tidy(sorted(near, key=lambda x: x["away"]), 2), run_id=ctx.run_id))
    return len(ideas)


def as_json(z: S.Level) -> dict:
    return {"low": z.low, "high": z.high, "chart": z.chart, "turns": [{"from": a.isoformat(), "to": b.isoformat(), "price": p, "kind": kind} for a, b, p, kind in z.turns]}


def run(ctx):
    with session_scope() as s:
        day = s.scalar(text("select max(session_date) from trading_session"))
        eve = day and scored_on(s, day)
        done = day and s.get(BuyDay, (day, B.VERSION))
        ready = eve and s.scalar(text("select count(*) from wide_score where session_date = :d and quality is not null"), {"d": eve})
        given = bool(done and done.live)
        companies = good_ones(s, eve) if ready and not given else []
    if not day or not ready:
        ctx.step("No scores of the Nifty 500 yet")
        return
    if not given:
        def charts():
            for n, inst in enumerate(companies, 1):
                ctx.step(f"Checking {inst.symbol}, {n} of {len(companies)}")
                with session_scope() as s:
                    yield inst, B.load(s, inst)
        n = give(ctx, day, eve, False, charts())
        ctx.details.update(listed=n)
    followed = follow_ideas(ctx)
    orders = follow_orders(ctx)
    with session_scope() as s:
        ctx.details.update(followed=followed, orders=orders, prices_reached=views.follow(s))
    ctx.step(f"Buy list of {day}: {followed} entries followed")


def awaited(s, now: datetime | None = None) -> bool:
    """Whether today's list could still be given, and has not been."""
    now = (now or now_ist()).astimezone(IST)
    done = s.get(BuyDay, (now.date(), B.VERSION))
    return now.date() >= B.BEGIN and is_session(now.date(), holidays(s)) and B.DECIDE <= now.time() < LAST and not (done and done.live)


def after_login(s, now: datetime | None = None) -> datetime | None:
    """A login close to 15:00: today's list goes first, and the long price load waits until it is out. Returns when that load may start."""
    now = (now or now_ist()).astimezone(IST)
    today, done = now.date(), s.get(BuyDay, (now.date(), B.VERSION))
    if today < B.BEGIN or not is_session(today, holidays(s)) or not EARLY <= now.time() < LAST or done and done.live:
        return None
    before = s.scalar(text("select max(session_date) from trading_session where session_date < :d"), {"d": today})
    if not before or before != previous(today, holidays(s)) or scored_on(s, today) != before:
        return None  # without yesterday's prices there can be no list, so they come first; the scores that follow them ask for the list
    if now.time() >= B.DECIDE:
        enqueue(s, "buys_live", "login")
    return datetime.combine(today, time(15, 26), IST)


def previous(day: date, closed: set[date]) -> date:
    day -= timedelta(days=1)
    while not is_session(day, closed):
        day -= timedelta(days=1)
    return day


def live(ctx, kite=None, now: datetime | None = None, wait: float = SETTLE):
    now = (now or now_ist()).astimezone(IST)
    today = now.date()
    with session_scope() as s:
        closed = holidays(s)
        before = s.scalar(text("select max(session_date) from trading_session where session_date < :d"), {"d": today})
        eve = scored_on(s, today)
        done = s.get(BuyDay, (today, B.VERSION))
    if today < B.BEGIN or not is_session(today, closed) or not B.DECIDE <= now.time() < LAST:
        ctx.step("Not between 15:00 and 15:25 on a trading day; no list given" if today >= B.BEGIN else f"The list is given live from {B.BEGIN}")
        return
    if done and done.live:
        ctx.step(f"The list of {today} was already given")
        return
    missed = [d for d in (before + timedelta(days=k) for k in range(1, (today - before).days)) if is_session(d, closed)] if before else [today]
    if missed or eve != before:
        ctx.step(f"Prices or scores of {missed[-1] if missed else before} are not loaded, so no list could be given")
        return
    kite = kite or current_client()
    clock.sleep(wait)
    with session_scope() as s:
        companies = good_ones(s, eve)
        tokens = dict(s.execute(text("select instrument_id, provider_token from instrument_mapping where provider = 'kite' and valid_to is null")).all())

    def candles(i: int) -> list[tuple]:
        token = tokens.get(i)
        got = kite.candles(token, "15minute", today, today)[0] if token else []
        return [(b.ts.astimezone(IST).replace(tzinfo=None), *(float(v) for v in (b.open, b.high, b.low, b.close)), b.volume) for b in got if b.session_date == today and b.ts.astimezone(IST).time() < B.DECIDE]
    indices, late = {}, 0

    def charts():
        nonlocal late
        for n, inst in enumerate(companies, 1):
            with session_scope() as s:
                c = B.load(s, inst)
            if not c or not (fresh := candles(inst.id)):
                continue
            late += fresh[-1][0].time() < B.LAST
            if (x := c.sector) and x.s.id not in indices:
                got = candles(x.s.id)
                indices[x.s.id] = B.with_today(x, today, got) if got else x
            c.sector = indices.get(x.s.id) if x else None
            ctx.step(f"Checking {inst.symbol}, {n} of {len(companies)}")
            yield inst, B.with_today(c, today, fresh)
    n = give(ctx, today, eve, True, charts())
    ctx.details.update(listed=n, behind=late)
    ctx.step(f"{n} companies on the buy list of {today}", n)
