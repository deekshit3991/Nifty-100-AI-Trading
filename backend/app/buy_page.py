"""What the buy list page shows, and what became of each entry and each approved purchase. Pretend money: nothing is sent to a broker."""
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import select, text, update

from . import buys as B
from . import support as S
from . import trading as T
from .core.db import session_scope
from .core.timeutil import IST, now_ist, now_utc
from .models import BuyDay, BuyIdea, BuyOrder, IngestionRun, Instrument, Job, StockView
from .regime import holidays, is_session, next_open

OPEN = ("waiting", "held", "selling")
SIZE, MOST, PER_SECTOR, LARGEST = 100_000, 10, 3, 1_000_000
FOUND = Path(__file__).resolve().parents[1] / "seed" / "buy_list.json"


class Refused(Exception):
    """The request cannot be carried out; the message says why."""


def background(n: B.News) -> dict:
    return T.tidy({"market": n.market and {**n.market, "date": n.market["date"].isoformat()}, "research": n.run and {**n.run, "date": n.run["date"].isoformat()},
                   "themes": [{k: t.get(k) for k in ("theme", "outlook", "why_it_matters", "what_to_watch", "symbols")} for t in n.themes]}, 2)


# ---------- following ----------
def slip_of(inst: Instrument) -> float:
    return 1 if inst.is_active else B.SMALL_SLIP


def follow_ideas(ctx) -> int:
    """What a stop and a target of 10% made of every entry that is still open, bought at 15:15 whether or not it was approved."""
    with session_scope() as s:
        todo = sorted(set(s.scalars(select(BuyIdea.instrument_id).where(BuyIdea.version == B.VERSION, (BuyIdea.exit_kind.is_(None)) | (BuyIdea.exit_kind == "open")))))
    n = 0
    for i in todo:
        with session_scope() as s:
            inst = s.get(Instrument, i)
            c = S.load(s, inst, {})
            if not c:
                continue
            until = None  # the last day of the trade that counts
            for x in s.scalars(select(BuyIdea).where(BuyIdea.version == B.VERSION, BuyIdea.instrument_id == i).order_by(BuyIdea.session_date)):
                k = c.s.at.get(x.session_date)
                at = next((m for m in range(c.first[k], c.first[k] + c.count[k]) if c.bars[m][0].time() >= B.BUY), None) if k in c.first else None
                if at is None:
                    continue
                t = S.follow(c, at, c.bars[at][1], B.rules_of(inst.is_active))
                end = c.s.dates[c.bars[t.end][5]]
                x.counted = until is None or x.session_date > until
                if x.counted:
                    until = date.max if t.how == "open" else end
                x.entry, x.exit, x.exit_kind, x.exit_date = t.entry, t.exit, t.how, None if t.how == "open" else end
                x.sessions, x.result_pct, x.updated_at = c.bars[t.end][5] - k, t.pct, now_utc()
                n += 1
        ctx.step(f"Followed {inst.symbol}")
    return n


def worth(quantity: int, entry: float, last: float, slip: float, dividends: float = 0) -> tuple[float, float, float]:
    """Profit in rupees, in %, and the costs, if it were sold at `last`."""
    buy, sell = entry * (1 + T.SLIP * slip), last * (1 - T.SLIP * slip)
    paid, back = quantity * buy, quantity * sell
    fees = T.charges(paid, back)
    profit = back + dividends - paid - fees
    return profit, 100 * profit / paid, fees + quantity * (buy - entry + last - sell)


def restated(s, i: int, since: date | None, until: date) -> float:
    """What splits and bonuses from after `since` up to `until` multiply an older price by."""
    return s.scalar(text("""select coalesce(exp(sum(ln(price_factor))), 1)::float8 from (select distinct ex_date, price_factor from corporate_action
        where instrument_id = :i and price_factor is not null and ex_date > :a and ex_date <= :z) f"""), {"i": i, "a": since, "z": until}) if since else 1.0


def candles(s, i: int, since: datetime) -> list[tuple]:
    return s.execute(text("select ts, session_date, open::float8, high::float8, low::float8, close::float8 from market_bar where instrument_id = :i and interval = '15minute' and ts >= :a order by ts"),
                     {"i": i, "a": since}).all()


def follow_orders(ctx) -> int:
    """A purchase or a sale happens at the first price of the next 15-minute candle after you asked for it."""
    with session_scope() as s:
        todo = s.scalars(select(BuyOrder.id).where(BuyOrder.status.in_(OPEN))).all()
    for o in todo:
        with session_scope() as s:
            follow_order(s, s.get(BuyOrder, o))
    return len(todo)


def follow_order(s, o: BuyOrder):
    inst = s.get(Instrument, o.instrument_id)
    got = candles(s, inst.id, o.bought_at or o.approved_at)
    if not got:
        return
    slip, first = slip_of(inst), got[0]
    if o.entry and abs(first[2] / float(o.entry) - 1) > .01:  # a split since then: Kite has restated the price
        o.quantity = max(1, round(o.quantity * float(o.entry) / first[2]))
    o.bought_at, o.entry = first[0], first[2]
    o.stop, o.target = first[2] * (1 - B.RULES.stop), first[2] * (1 + B.RULES.target)
    if o.status == "waiting":
        o.status = "held"
    sale = next((b for b in got if b[0] >= o.sell_asked_at and b[0] > first[0]), None) if o.sell_asked_at else None
    held = [b for b in got if not sale or b[0] < sale[0]]
    if hit := next((b for b in held if b[4] <= o.stop or b[3] >= o.target), None):  # inside one candle the stop counts first
        what = "stop" if hit[4] <= o.stop else "target"
        if (o.touched, o.touched_on) != (what, hit[1]):  # a price of that day may have shown it already, with a closer time
            o.touched, o.touched_on, o.touched_at = what, hit[1], hit[0]
    closing = s.execute(text("select session_date, close::float8 from market_bar where instrument_id = :i and interval = 'day' order by ts desc limit 1"), {"i": inst.id}).first()
    if sale:
        o.status, o.sold_at, o.exit, last, on = "sold", sale[0], sale[2], sale[2], sale[1]
    else:
        last, on = (closing[1], closing[0]) if closing and closing[0] >= got[-1][1] else (got[-1][5], got[-1][1])
    shares = s.scalar(text("""select coalesce(sum(a.cash_amount * coalesce((select exp(sum(ln(f.price_factor))) from (select distinct ex_date, price_factor from corporate_action
            where instrument_id = :i and price_factor is not null and ex_date > a.ex_date and ex_date <= :z) f), 1)), 0)::float8
        from (select distinct ex_date, cash_amount, subject from corporate_action where instrument_id = :i and cash_amount is not null and ex_date > :a and ex_date <= :z) a"""), {"i": inst.id, "a": first[1], "z": on})
    o.dividends = o.quantity * shares
    o.profit, o.result_pct, o.costs = worth(o.quantity, first[2], last, slip, o.dividends)
    o.last_price, o.last_date, o.updated_at = last, on, now_utc()


# ---------- what the owner does ----------
def newest(s) -> BuyDay | None:
    return s.scalar(select(BuyDay).where(BuyDay.version == B.VERSION).order_by(BuyDay.session_date.desc()).limit(1))


def current(s, idea_id: int) -> BuyIdea:
    """A recommendation you can still decide on: from the newest list, until the next session begins."""
    x, day = s.get(BuyIdea, idea_id), newest(s)
    if not x:
        raise Refused("That recommendation no longer exists")
    if x.session_date != day.session_date or now_ist() >= next_open(day.session_date, holidays(s)):
        raise Refused("This recommendation is from an earlier day, so its price is out of date")
    return x


def approve(s, idea_id: int, quantity: int) -> BuyOrder:
    x = current(s, idea_id)
    if quantity < 1 or quantity * float(x.price) > LARGEST:
        raise Refused("Choose at least 1 share and at most ₹10 lakh")
    if s.scalar(select(BuyOrder.id).where(BuyOrder.instrument_id == x.instrument_id, BuyOrder.status.in_(OPEN))):
        raise Refused("You already hold this company or have approved it")
    o = BuyOrder(idea_id=x.id, instrument_id=x.instrument_id, quantity=quantity, status="waiting", approved_at=now_utc())
    s.add(o)
    s.execute(update(StockView).where(StockView.instrument_id == x.instrument_id, StockView.ended_at.is_(None)).values(ended_at=o.approved_at, ended_how="bought"))
    x.skipped_at = None
    s.flush()
    return o


def sell(s, order_id: int) -> BuyOrder:
    o = s.get(BuyOrder, order_id)
    if not o or o.status != "held":
        raise Refused("Only a company you hold can be sold")
    o.status, o.sell_asked_at = "selling", now_utc()
    return o


def undo(s, order_id: int) -> BuyOrder:
    """Take back an approval or a sale that has no price yet."""
    o = s.get(BuyOrder, order_id)
    if not o or o.status not in ("waiting", "selling"):
        raise Refused("This has been carried out already")
    asked = o.approved_at if o.status == "waiting" else o.sell_asked_at
    if candle_since(asked, now_ist()):
        raise Refused("The price was already fixed when the next 15-minute candle began")
    if o.status == "waiting":
        o.status = "cancelled"
        s.execute(update(StockView).where(StockView.instrument_id == o.instrument_id, StockView.ended_at == o.approved_at, StockView.ended_how == "bought").values(ended_at=None, ended_how=None))
    else:
        o.status, o.sell_asked_at = "held", None
    return o


def candle_since(asked: datetime, now: datetime) -> bool:
    """Whether a 15-minute candle has begun since, going by the clock. Holidays are left out, so it errs on the side of refusing."""
    t = asked.astimezone(IST)
    t = t.replace(second=0, microsecond=0) + timedelta(minutes=1 if t.second or t.microsecond else 0)
    t += timedelta(minutes=-t.minute % 15)
    if t.time() > time(15, 15) or t.time() < time(9, 15):
        t = datetime.combine(t.date() + timedelta(days=t.time() > time(15, 15)), time(9, 15), IST)
    while t.weekday() > 4:
        t += timedelta(days=1)
    return now.astimezone(IST) >= t


# ---------- the page ----------
FIELDS = """b.id, i.symbol, i.name, i.industry, i.is_active large, x.symbol sector, b.session_date, b.live, b.given_at, b.price::float8, b.stop::float8, b.target::float8, b.quality::float8, b.valuation::float8, b.base::float8,
    b.research::float8, b.conviction::float8, b.index_ok, b.reasons, b.facts, b.counted, b.entry::float8, b.exit_date, b.exit::float8, b.exit_kind, b.sessions, b.result_pct::float8, b.skipped_at,
    exists (select 1 from buy_order o where o.idea_id = b.id and o.status <> 'cancelled') approved"""
JOINS = "from buy_idea b join instrument i on i.id = b.instrument_id left join instrument x on x.id = b.sector_id"


def rows(s, sql: str, **k) -> list[dict]:
    return [dict(r) for r in s.execute(text(sql), k).mappings()]


def grouped(ideas: list[dict]) -> list[dict]:
    """By industry. The industry with the highest entry comes first, and inside it the highest entry."""
    out = defaultdict(list)
    for x in sorted(ideas, key=lambda x: (-x["conviction"], x["symbol"])):
        out[x["industry"]].append(x)
    return [{"industry": k, "ideas": v} for k, v in out.items()]


def prices(s) -> dict[str, dict]:
    """The prices of the last minute, or the last ones of the newest session."""
    return {r.pop("symbol"): r for r in rows(s, """select i.symbol, p.price::float8, p.low::float8, p.high::float8, p.previous_close::float8 as close, p.quoted_at as at from live_price p join instrument i on i.id = p.instrument_id
        where (p.quoted_at at time zone 'Asia/Kolkata')::date >= (select coalesce(max(session_date), '2023-01-01') from trading_session)""")}


def valued(s, o: dict, now: dict | None):
    """Bring a purchase you hold up to the last minute. The stored figures are those of the evening."""
    o["at"], slip = None, 1 if o.pop("large") else B.SMALL_SLIP
    i, day = o.pop("instrument_id"), now and now["at"].astimezone(IST).date()
    if o["status"] not in ("held", "selling") or not o["entry"] or not now or day <= o["last_date"]:
        return
    f = restated(s, i, o["last_date"], day)
    o.update({k: o[k] * f for k in ("entry", "stop", "target")}, quantity=max(1, round(o["quantity"] / f)), last_price=now["price"], last_date=day, at=now["at"], before=now["close"])
    o["profit"], o["result_pct"], o["costs"] = worth(o["quantity"], o["entry"], o["last_price"], slip, o["dividends"] or 0)


def pulse(s) -> dict:
    """For every page: the time, whether the market trades today, how far today's list is, and purchases that touched their stop or target."""
    now, closed, day = now_ist(), holidays(s), newest(s)
    today = now.date()
    trades = is_session(today, closed)
    run = s.execute(select(IngestionRun.status, IngestionRun.started_at, IngestionRun.finished_at, IngestionRun.progress, IngestionRun.error).where(
        IngestionRun.name == "buys_live", IngestionRun.started_at >= datetime.combine(today, time(0), IST)).order_by(IngestionRun.id.desc()).limit(1)).mappings().first()
    count, left = s.execute(text("""select count(*), count(*) filter (where not exists (select 1 from buy_order o where o.instrument_id = b.instrument_id and o.status in ('waiting', 'held', 'selling'))
            and not exists (select 1 from stock_view v where v.instrument_id = b.instrument_id and v.ended_at is null and v.reached_at is null))
        from buy_idea b where b.version = :v and b.session_date = :d"""), {"v": B.VERSION, "d": day and day.session_date}).one()
    live = prices(s)
    alerts = rows(s, """select o.id, i.symbol, i.name, o.touched as what, o.touched_on as on, o.touched_at as at, o.stop::float8, o.target::float8, o.result_pct::float8 pct from buy_order o join instrument i on i.id = o.instrument_id
        where o.status = 'held' and o.touched is not null order by o.touched_at desc nulls last""")
    for a in alerts:
        a["price"] = live.get(a["symbol"], {}).get("price")
    return {"now": now, "today": today, "trades": trades, "next": next_open(today, closed).date(), "begin": B.BEGIN,
            "list": day and {"date": day.session_date, "live": day.live, "at": day.decided_at, "count": count, "left": left, "until": next_open(day.session_date, closed)},
            "run": run and dict(run), "asked": bool(s.scalar(select(Job.id).where(Job.name == "buys_live", Job.status.in_(("queued", "running"))).limit(1))),
            "alerts": alerts, "nifty": live.get("NIFTY 50"), "priced_at": max((p["at"] for p in live.values()), default=None)}


def overview(s) -> dict:
    day, now = newest(s), prices(s)
    study = json.loads(FOUND.read_text()) if FOUND.exists() else None
    orders = rows(s, """select o.id, o.idea_id, i.symbol, i.name, i.industry, o.quantity, o.status, o.approved_at, o.bought_at, o.entry::float8, o.stop::float8, o.target::float8, o.sell_asked_at, o.sold_at, o.exit::float8, o.costs::float8,
        o.dividends::float8, o.profit::float8, o.result_pct::float8, o.last_price::float8, o.last_date, o.touched, o.touched_on, o.touched_at, b.price::float8 asked, o.instrument_id, i.is_active large from buy_order o join buy_idea b on b.id = o.idea_id
        join instrument i on i.id = o.instrument_id where o.status <> 'cancelled' order by o.approved_at desc""")
    for o in orders:
        valued(s, o, now.get(o["symbol"]))
    base = {"begin": B.BEGIN, "today": now_ist().date(), "study": study, "orders": orders, "limits": {"size": SIZE, "most": MOST, "sector": PER_SECTOR}}
    if not day:
        loaded, total = s.execute(text("""select count(*) filter (where exists (select 1 from financial_filing f where f.instrument_id = i.id and f.status = 'parsed')), count(*) from instrument i where in_500""")).one()
        return base | {"day": None, "loading": {"loaded": loaded, "total": total}}
    held = {o["symbol"]: o["status"] for o in orders if o["status"] in OPEN}
    ideas = rows(s, f"select {FIELDS} {JOINS} where b.version = :v and b.session_date = :d", v=B.VERSION, d=day.session_date)
    first = dict(s.execute(text("select i.symbol, min(b.session_date) from buy_idea b join instrument i on i.id = b.instrument_id where b.version = :v and b.exit_kind = 'open' and b.session_date < :d group by 1"), {"v": B.VERSION, "d": day.session_date}).all())
    for x in ideas:
        x["held"], x["first"], x["quantity"], x["now"] = held.get(x["symbol"]), first.get(x["symbol"]), max(1, int(SIZE // x["price"])), now.get(x["symbol"])
    past = rows(s, f"select {FIELDS.replace(', b.reasons, b.facts', '')} {JOINS} where b.version = :v and b.session_date < :d order by b.session_date desc, b.conviction desc limit 200", v=B.VERSION, d=day.session_date)
    record = [x for x in rows(s, "select result_pct::float8 pct, exit_kind how, index_ok from buy_idea where version = :v and live and counted and result_pct is not null", v=B.VERSION)]
    count = lambda got: {"trades": len(got), "open": sum(x["how"] == "open" for x in got), "won": 100 * sum(x["pct"] > 0 for x in got) / len(got), "after": sum(x["pct"] for x in got) / len(got)} if got else {"trades": 0}
    done = [o for o in orders if o["result_pct"] is not None]
    return base | {"day": {"date": day.session_date, "live": day.live, "decided_at": day.decided_at, "companies": day.companies, "background": day.background, "near": [{**x, "now": now.get(x["symbol"])} for x in day.near], "until": next_open(day.session_date, holidays(s))}, "groups": grouped(ideas), "past": past,
                   "record": {"live": count(record), "index": count([x for x in record if x["index_ok"]])},
                   "mine": {"trades": len(done), "profit": sum(o["profit"] for o in done), "won": sum(o["profit"] > 0 for o in done), "open": sum(o["status"] in OPEN for o in orders)}}


def charts(s, idea_id: int) -> dict | None:
    """Daily and weekly candles behind one recommendation, up to today, and the 15-minute candles of its day."""
    x = next(iter(rows(s, f"select {FIELDS}, b.instrument_id {JOINS} where b.id = :id", id=idea_id)), None)
    if not x:
        return None
    c = S.load(s, s.get(Instrument, x["instrument_id"]), {})
    if not c:
        return None
    day, cut = x["session_date"], x["session_date"] - timedelta(days=400)
    line = lambda got: [{"from": a, "to": b, "o": o, "h": h, "l": l, "c": k} for a, b, o, h, l, k in got if b >= cut]
    k = c.s.at.get(day)
    quarter = [list(b[:5]) for m in (k - 1, k, k + 1) if m in c.first for b in c.bars[c.first[m]:c.first[m] + c.count[m]]] if k is not None else []
    return T.tidy({"symbol": x["symbol"], "days": line(zip(c.s.dates, c.s.dates, c.s.o, c.s.h, c.s.l, c.s.c)), "weeks": [{"from": a, "to": b, "o": o, "h": h, "l": l, "c": e} for a, b, o, h, l, e in c.weeks], "quarters": quarter}, 4)
