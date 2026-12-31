"""Prices once a minute while the market is open: for the companies on the newest list, those close to it, those you wait for, your purchases, and the shares in your Kite account.

Only the latest price is kept, so this adds no price history. It also notes when a purchase touches its stop or its target, and when a company reaches the price you wait for.
A company that you are looking at can be asked for by itself, as often as every two seconds.
"""
import logging
import threading
from datetime import datetime, time
from time import monotonic as time_now

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .. import buys as B
from .. import views
from ..buy_page import restated
from ..core.db import session_scope
from ..core.timeutil import IST, ist_to_utc, now_ist, now_utc
from ..models import BuyDay, BuyIdea, BuyOrder, Holding, Instrument, KiteSession, LivePrice
from ..regime import holidays, is_session
from ..sources import LoginRequired, SourceError
from ..sources.kite import KiteClient, quote_key
from .prices import current_client
from .quotes import number, snapshot_row

log = logging.getLogger("live")
OPEN, CLOSE, EVERY = time(9, 15), time(15, 31), 60  # one more minute, so the last price of the day is there too
_asked: dict = {"at": None, "ids": frozenset()}
PATIENCE = 8  # seconds that a look at one company waits for Kite
FRESH = 2  # seconds for which an answer about one company is good enough
_seen: dict[int, tuple[float, dict]] = {}
_one_at_a_time = threading.Lock()


def wanted(s) -> list[Instrument]:
    day = s.scalar(select(BuyDay).where(BuyDay.version == B.VERSION).order_by(BuyDay.session_date.desc()).limit(1))
    ids = set(s.scalars(select(BuyOrder.instrument_id).where(BuyOrder.status.in_(("waiting", "held", "selling"))))) | set(s.scalars(select(Holding.instrument_id).where(Holding.instrument_id.is_not(None)))) | {v.instrument_id for v in views.waiting(s)}
    if day:
        ids |= set(s.scalars(select(BuyIdea.instrument_id).where(BuyIdea.version == B.VERSION, BuyIdea.session_date == day.session_date)))
    close = [x["symbol"] for x in day.near] if day else []
    return list(s.scalars(select(Instrument).where(Instrument.id.in_(ids) | Instrument.symbol.in_([*close, "NIFTY 50"]) & Instrument.kind.in_(("stock", "index")))))


def poll(now: datetime | None = None, kite: KiteClient | None = None) -> int:
    """Called every few seconds. Asks Kite when a minute has passed, or sooner when a company is new. Returns how many prices came."""
    now = (now or now_ist()).astimezone(IST)
    if now.weekday() > 4 or not OPEN <= now.time() < CLOSE:
        return 0
    with session_scope() as s:
        login = s.get(KiteSession, 1)
        if not is_session(now.date(), holidays(s)) or not kite and not (login and login.token_encrypted and login.expires_at > now_utc()):
            return 0
        names = {quote_key(i): i.id for i in wanted(s)}
    ids = frozenset(names.values())
    if _asked["at"] and 0 <= (now - _asked["at"]).total_seconds() < EVERY and ids <= _asked["ids"]:
        return 0
    _asked.update(at=now, ids=ids)  # also when it fails: the next try is a minute later
    own = None
    try:
        kite = kite or (own := current_client())
        got = kite.quotes(list(names))[0]
    except (LoginRequired, SourceError) as e:
        log.info("no prices: %s", e)
        return 0
    finally:
        if own:
            own.http.close()
    rows = [row(names[k], q) for k, q in got.items() if k in names and of_today(q, now)]
    if rows:
        keep(rows, now)
    return len(rows)


def of_today(q: dict, now: datetime) -> bool:
    """On a holiday, and before the first trade of the day, Kite answers with the day before."""
    return bool(q.get("last_price")) and str(q.get("timestamp")).startswith(f"{now:%Y-%m-%d}")


def row(i: int, q: dict) -> dict:
    day = q.get("ohlc") or {}
    return dict(instrument_id=i, price=number(q["last_price"]), low=number(day.get("low")), high=number(day.get("high")), previous_close=number(day.get("close")),
                quoted_at=ist_to_utc(datetime.strptime(q["timestamp"], "%Y-%m-%d %H:%M:%S")), fetched_at=now_utc())


def keep(rows: list[dict], now: datetime):
    with session_scope() as s:
        stmt = insert(LivePrice).values(rows)
        s.execute(stmt.on_conflict_do_update(index_elements=["instrument_id"], set_={k: stmt.excluded[k] for k in rows[0] if k != "instrument_id"}))
        prices = {r["instrument_id"]: r for r in rows}
        touches(s, prices, now)
        for v in views.touch(s, prices, now):
            log.info("view %s: its price is reached", v.id)


class Closed(Exception):
    """There is no live price now; the message says why."""


def look(symbol: str, kite: KiteClient | None = None, now: datetime | None = None) -> dict:
    """The price of this moment for the company you are looking at, straight from Kite."""
    now = (now or now_ist()).astimezone(IST)
    with session_scope() as s:
        inst = s.scalar(select(Instrument).where(Instrument.symbol == symbol))
        if not inst or inst.kind not in ("stock", "fund"):
            raise Closed("There is no live price for this one")
        if not is_session(now.date(), holidays(s)):
            raise Closed("There is no trading today")
        if not OPEN <= now.time() < CLOSE:
            raise Closed("The market opens at 09:15" if now.time() < OPEN else "The market closed at 15:30")
        i, key = inst.id, quote_key(inst)
    if not _one_at_a_time.acquire(timeout=PATIENCE):
        raise SourceError("Kite is slow to answer")
    try:  # one at a time, so two open tabs do not make two requests
        at, last = _seen.get(i, (0, None))
        if last and time_now() - at < FRESH:
            return last
        own = None
        try:
            if not kite:
                kite = own = current_client()
                own.http.timeout = PATIENCE
            q = kite.quotes([key], tries=2)[0].get(key) or {}
        finally:
            if own:
                own.http.close()
        if not of_today(q, now):
            raise Closed("Kite has no price of today for it yet")
        r, book = row(i, q), snapshot_row(q)
        keep([r], now)
        number_ = lambda x: None if x is None else float(x)
        out = {"price": number_(r["price"]), "low": number_(r["low"]), "high": number_(r["high"]), "close": number_(r["previous_close"]), "at": r["quoted_at"], "bid": number_(book["best_bid"]), "ask": number_(book["best_ask"]), "volume": q.get("volume")}
        _seen[i] = (time_now(), out)
        return out
    finally:
        _one_at_a_time.release()


def touches(s, prices: dict[int, dict], now: datetime):
    """The first touch of a stop or target. The evening checks it again with every candle of the day."""
    for o in s.scalars(select(BuyOrder).where(BuyOrder.status == "held", BuyOrder.touched.is_(None), BuyOrder.entry.is_not(None), BuyOrder.instrument_id.in_(prices))):
        p, f = prices[o.instrument_id], restated(s, o.instrument_id, o.last_date, now.date())
        first = o.bought_at.astimezone(IST).date() == now.date()  # its low and high of the day may be from before the purchase
        low, high = (p["price"], p["price"]) if first else (p["low"] or p["price"], p["high"] or p["price"])
        what = "stop" if float(low) <= float(o.stop) * f else "target" if float(high) >= float(o.target) * f else None
        if what:
            o.touched, o.touched_on, o.touched_at = what, now.date(), p["quoted_at"]
            log.info("%s touched by order %s", what, o.id)
