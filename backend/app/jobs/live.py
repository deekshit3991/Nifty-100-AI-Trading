"""Prices once a minute while the market is open: for the companies on the newest list, those close to it, your purchases, and the shares in your Kite account.

Only the latest price is kept, so this adds no price history. It also notes when a purchase touches its stop or its target.
"""
import logging
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .. import buys as B
from ..buy_page import restated
from ..core.db import session_scope
from ..core.timeutil import IST, ist_to_utc, now_ist, now_utc
from ..models import BuyDay, BuyIdea, BuyOrder, Holding, Instrument, KiteSession, LivePrice
from ..regime import holidays, is_session
from ..sources import LoginRequired, SourceError
from ..sources.kite import KiteClient, quote_key
from .prices import current_client
from .quotes import number

log = logging.getLogger("live")
OPEN, CLOSE, EVERY = time(9, 15), time(15, 31), 60  # one more minute, so the last price of the day is there too
_asked: dict = {"at": None, "ids": frozenset()}


def wanted(s) -> list[Instrument]:
    day = s.scalar(select(BuyDay).where(BuyDay.version == B.VERSION).order_by(BuyDay.session_date.desc()).limit(1))
    ids = set(s.scalars(select(BuyOrder.instrument_id).where(BuyOrder.status.in_(("waiting", "held", "selling"))))) | set(s.scalars(select(Holding.instrument_id).where(Holding.instrument_id.is_not(None))))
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
    today = f"{now:%Y-%m-%d}"
    rows = [dict(instrument_id=names[k], price=number(q["last_price"]), low=number((q.get("ohlc") or {}).get("low")), high=number((q.get("ohlc") or {}).get("high")), previous_close=number((q.get("ohlc") or {}).get("close")),
                 quoted_at=ist_to_utc(datetime.strptime(q["timestamp"], "%Y-%m-%d %H:%M:%S")), fetched_at=now_utc())
            for k, q in got.items() if k in names and q.get("last_price") and str(q.get("timestamp")).startswith(today)]
    if not rows:
        return 0
    with session_scope() as s:
        stmt = insert(LivePrice).values(rows)
        s.execute(stmt.on_conflict_do_update(index_elements=["instrument_id"], set_={k: stmt.excluded[k] for k in rows[0] if k != "instrument_id"}))
        touches(s, {r["instrument_id"]: r for r in rows}, now)
    return len(rows)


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
