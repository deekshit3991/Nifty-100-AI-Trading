"""Your own view of a company you did not buy: a lower price you wait for, or why you are not interested.

A price you wait for is followed as your support zone, from that price down to 1% below it. You are told at the first touch, whether or not the price has turned up again.
A company you are not interested in is only noted: nothing is worked out from it, and no score or list changes.
"""
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import buy_page as P
from .core.timeutil import IST, now_ist, now_utc
from .models import BuyIdea, Instrument, StockView
from .regime import holidays, next_open

DEPTH, FARTHEST = .01, .4  # how far below your price the zone goes, and the lowest share of today's price that is taken for a real wish


def current(s, i: int) -> StockView | None:
    return s.scalar(select(StockView).where(StockView.instrument_id == i, StockView.ended_at.is_(None)))


def price_now(s, i: int) -> float | None:
    """The price of the last minute if it is from a later day than the last close."""
    return s.scalar(text("""select price from (select close::float8 as price, session_date as on_date, 1 as n from market_bar where instrument_id = :i and interval = 'day'
        union all select price::float8, (quoted_at at time zone 'Asia/Kolkata')::date, 0 from live_price where instrument_id = :i) p order by on_date desc, n desc limit 1"""), {"i": i})


def mark(s, i: int, at: datetime | None):
    """The record of the buy list notes which entries you passed on."""
    day = P.newest(s)
    x = day and s.scalar(select(BuyIdea).where(BuyIdea.version == day.version, BuyIdea.session_date == day.session_date, BuyIdea.instrument_id == i))
    if x and now_ist() < next_open(day.session_date, holidays(s)):
        x.skipped_at = at


def save(s, inst: Instrument, kind: str, level: float | None, reasons: list[str], note: str) -> StockView:
    now, price = now_utc(), price_now(s, inst.id)
    if inst.kind != "stock":
        raise P.Refused("Only a company can have a view")
    if kind == "wait":
        if not level or level <= 0:
            raise P.Refused("Enter a price")
        if price and level >= price:
            raise P.Refused(f"It is already at or below that: ₹{price:,.2f} now. Enter a lower price")
        if price and level < price * FARTHEST:
            raise P.Refused("That is more than 60% lower. Check the number")
    if old := current(s, inst.id):
        old.ended_at, old.ended_how = now, "changed"
        s.flush()
    x = StockView(instrument_id=inst.id, kind=kind, level=level if kind == "wait" else None, reasons=reasons if kind == "no" else [], note=note.strip(), made_at=now, price_then=price)
    s.add(x)
    try:
        s.flush()
    except IntegrityError:
        raise P.Refused("It was changed a moment ago. Load the page again")
    mark(s, inst.id, now)
    return x


def end(s, i: int, how: str = "removed") -> StockView:
    x = current(s, i)
    if not x:
        raise P.Refused("There is no view to remove")
    x.ended_at, x.ended_how = now_utc(), how
    if how == "removed":
        mark(s, i, None)
    return x


def undo(s, key: int) -> StockView | None:
    """Take back the last step: a new view goes and the one before it returns, or a removed one returns."""
    x = s.get(StockView, key)
    if not x:
        raise P.Refused("That view no longer exists")
    i = x.instrument_id
    if x.ended_how == "bought":
        raise P.Refused("You approved this company. Undo that instead")
    if x.ended_at is None:
        back = s.scalar(select(StockView).where(StockView.instrument_id == i, StockView.ended_at == x.made_at, StockView.ended_how == "changed"))
        s.delete(x)
        s.flush()
    elif current(s, i):
        raise P.Refused("There is a newer view of this company")
    else:
        back = x
    if back:
        back.ended_at = back.ended_how = None
    mark(s, i, back and back.made_at)
    return back


# ---------- the price you wait for ----------
def waiting(s, ids=None) -> list[StockView]:
    q = select(StockView).where(StockView.kind == "wait", StockView.ended_at.is_(None))
    return list(s.scalars(q if ids is None else q.where(StockView.instrument_id.in_(ids))))


def level_on(s, x: StockView, day) -> float:
    """Your price in the shares of that day: a split since then moves it as it moves the share price."""
    return float(x.level) * P.restated(s, x.instrument_id, x.made_at.astimezone(IST).date(), day)


def touch(s, prices: dict[int, dict], now: datetime) -> list[StockView]:
    """The first touch of your price, from the prices of this minute."""
    out = []
    for x in waiting(s, list(prices)):
        if x.reached_at:
            continue
        p, level = prices[x.instrument_id], level_on(s, x, now.date())
        first = x.made_at.astimezone(IST).date() == now.date()  # the low of that day may be from before you set the price
        if min(float(p["price"]), float(p["price"] if first else p["low"] or p["price"])) <= level:
            x.reached_at, x.reached_price = p["quoted_at"], min(float(p["price"]), level)
            out.append(x)
    return out


def follow(s) -> int:
    """In the evening, with the candles of the day: a touch while the app was not running."""
    n = 0
    for x in waiting(s):
        bars = [] if x.reached_at else P.candles(s, x.instrument_id, x.made_at)
        level = level_on(s, x, bars[-1][1]) if bars else 0
        if hit := next((b for b in bars if b[4] <= level), None):
            x.reached_at, x.reached_price, n = hit[0], level, n + 1
    return n


def listing(s) -> list[dict]:
    """Every view, the open ones first, with the price now and what it has done since it reached yours."""
    out, today = [], now_ist().date()
    now = {r["i"]: r for r in P.rows(s, """select distinct on (i) i, price, at, on_date from (
            select v.instrument_id i, b.close::float8 price, null::timestamptz at, b.session_date on_date, 1 n from (select distinct instrument_id from stock_view) v
                join lateral (select close, session_date from market_bar m where m.instrument_id = v.instrument_id and m.interval = 'day' order by ts desc limit 1) b on true
            union all select instrument_id, price::float8, quoted_at, (quoted_at at time zone 'Asia/Kolkata')::date, 0 from live_price where instrument_id in (select instrument_id from stock_view)) p order by i, on_date desc, n desc""")}
    for x, symbol, name in s.execute(select(StockView, Instrument.symbol, Instrument.name).join(Instrument).order_by(StockView.ended_at.desc().nulls_first(), StockView.made_at.desc())):
        p = now.get(x.instrument_id)
        f = P.restated(s, x.instrument_id, x.made_at.astimezone(IST).date(), p["on_date"] if p else today)
        level, price, reached = x.level and float(x.level) * f, p and p["price"], bool(x.reached_at)
        since = None if not (reached and price) or x.ended_at else "up" if price > level else "through" if price < level * (1 - DEPTH) else "at"
        out.append({"id": x.id, "symbol": symbol, "name": name, "kind": x.kind, "level": level, "why": x.reasons, "note": x.note, "at": x.made_at, "price": x.price_then and float(x.price_then) * f,
                    "now": price, "now_at": p and p["at"], "now_on": p and p["on_date"], "away": 100 * (price / level - 1) if price and level else None, "reached": reached, "reached_at": x.reached_at, "since": since,
                    "ended_at": x.ended_at, "ended_how": x.ended_how})
    return out
