"""Daily and 15-minute bars from Kite. The same code does the backfill, the daily load and catch-up."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.crypto import decrypt
from ..core.db import session_scope
from ..core.timeutil import date_chunks, last_final_date, last_settled_date, now_ist, now_utc
from ..models import (BuyIdea, BuyOrder, Instrument, InstrumentMapping, KiteSession, MarketBar, PriceRevision, PriceSeries,
                      TradingSession)
from ..sources import LoginRequired
from ..sources.kite import CHUNK_DAYS, ROOT, Bar, KiteClient, exchange_of, quote_key
from . import enqueue
from .artifacts import save_artifact
from .universe import funds, members, wider

INTERVALS = ("day", "15minute")
OVERLAP_DAYS = 16  # about 10 sessions
TOLERANCE = Decimal("0.002")
FINAL, PROVISIONAL = "kite", "kite_provisional"
FIELDS = ("open", "high", "low", "close", "volume")


def current_client() -> KiteClient:
    with session_scope() as s:
        row = s.get(KiteSession, 1)
        if not row or not row.token_encrypted or row.expires_at <= now_utc():
            raise LoginRequired("Log in to Kite from the System page")
        return KiteClient(decrypt(row.token_encrypted))


def write_bars(s, instrument_id: int, interval: str, bars: list[Bar], run_id: int | None):
    settled = last_settled_date()
    # The last copy wins if Kite repeats a candle.
    rows = [{"instrument_id": instrument_id, "interval": interval, "run_id": run_id,
             "source": PROVISIONAL if interval == "day" and b.session_date > settled else FINAL,
             **vars(b)} for b in {b.ts: b for b in bars}.values()]
    for i in range(0, len(rows), 4000):
        stmt = insert(MarketBar).values(rows[i:i + 4000])
        s.execute(stmt.on_conflict_do_update(
            index_elements=["instrument_id", "interval", "ts"],
            set_={c: stmt.excluded[c] for c in (*FIELDS, "session_date", "source", "run_id")}))


def intervals_for(inst: Instrument) -> tuple[str, ...]:
    return ("day",) if inst.kind == "global" else INTERVALS


def set_series(s, instrument_id: int, interval: str, start: date, end: date):
    stmt = insert(PriceSeries).values(instrument_id=instrument_id, interval=interval, loaded_from=start, loaded_to=end)
    s.execute(stmt.on_conflict_do_update(index_elements=["instrument_id", "interval"], set_={
        "loaded_from": func.least(PriceSeries.loaded_from, start),
        "loaded_to": func.greatest(PriceSeries.loaded_to, end), "updated_at": now_utc()}))


def compare(stored: dict, fresh: list[Bar]) -> tuple[str, Decimal | None, list[dict]]:
    """Compare overlapping bars. Returns ('same' | 'corrected' | 'rebased', ratio, changes).

    After a split or bonus Kite restates every earlier price, so the oldest overlapping
    bar has moved. If only later bars moved, it is an ordinary correction.
    """
    changes, oldest = [], None
    for b in sorted(fresh, key=lambda b: b.ts):
        old = stored.get(b.ts)
        if not old:
            continue
        ratio = b.close / old if old else Decimal(1)
        oldest = ratio if oldest is None else oldest
        if b.close != old:
            changes.append({"ts": b.ts.isoformat(), "was": str(old), "now": str(b.close)})
    if oldest is not None and abs(oldest - 1) > TOLERANCE:
        return "rebased", oldest, changes
    return ("corrected", None, changes) if changes else ("same", None, [])


class Loader:
    def __init__(self, ctx, kite: KiteClient, end: date | None = None):
        self.ctx, self.kite, self.end = ctx, kite, end or last_final_date()

    def fetch(self, token: str, interval: str, start: date, end: date) -> list[Bar]:
        bars, raw = self.kite.candles(token, interval, start, end)
        with session_scope() as s:
            save_artifact(s, "kite", f"{ROOT}/instruments/historical/{token}/{interval}?from={start}&to={end}",
                          raw, self.ctx.run_id)
        return [b for b in bars if start <= b.session_date <= end]

    def rebuild(self, inst: Instrument, token: str, ratio: Decimal, changes: list):
        """Fetch the whole history first, then swap both intervals in one transaction."""
        start = settings().history_start
        fresh = {iv: [b for a, z in date_chunks(start, self.end, CHUNK_DAYS[iv]) for b in self.fetch(token, iv, a, z)]
                 for iv in intervals_for(inst)}
        with session_scope() as s:
            for iv, bars in fresh.items():
                had = s.scalar(select(func.count()).select_from(MarketBar).where(
                    MarketBar.instrument_id == inst.id, MarketBar.interval == iv))
                if had and len(bars) < had * 0.9:
                    raise RuntimeError(f"{inst.symbol}: replacement {iv} history is too short, kept the old one")
                s.execute(delete(MarketBar).where(MarketBar.instrument_id == inst.id, MarketBar.interval == iv))
                write_bars(s, inst.id, iv, bars, self.ctx.run_id)
                set_series(s, inst.id, iv, start, self.end)
            s.add(PriceRevision(instrument_id=inst.id, kind="rebased", ratio=ratio, details={"sample": changes[:20]}))
        self.ctx.step(f"{inst.symbol}: history restated and reloaded", sum(map(len, fresh.values())))

    def load(self, inst: Instrument, token: str, interval: str):
        with session_scope() as s:
            series = s.get(PriceSeries, (inst.id, interval))
            # Overseas sessions end after our evening load, so those are always read again.
            unsettled = interval == "day" and (inst.kind == "global" or s.scalar(select(MarketBar.ts).where(
                MarketBar.instrument_id == inst.id, MarketBar.interval == "day", MarketBar.source == PROVISIONAL,
                MarketBar.session_date <= last_settled_date()).limit(1)))
        if series is None:
            start = settings().history_start
        elif series.loaded_to >= self.end and not unsettled:
            return
        else:
            start = max(series.loaded_from, series.loaded_to - timedelta(days=OVERLAP_DAYS))
        for a, z in date_chunks(start, self.end, CHUNK_DAYS[interval]):
            bars = self.fetch(token, interval, a, z)
            with session_scope() as s:
                stored = dict(s.execute(select(MarketBar.ts, MarketBar.close).where(
                    MarketBar.instrument_id == inst.id, MarketBar.interval == interval,
                    MarketBar.source == FINAL, MarketBar.session_date.between(a, z))).all())
                verdict, ratio, changes = compare(stored, bars)
                if verdict != "rebased":
                    write_bars(s, inst.id, interval, bars, self.ctx.run_id)
                    set_series(s, inst.id, interval, a, z)
                    if verdict == "corrected":
                        s.add(PriceRevision(instrument_id=inst.id, kind="corrected",
                                            details={"interval": interval, "sample": changes[:20]}))
            if verdict == "rebased":
                return self.rebuild(inst, token, ratio, changes)
            self.ctx.step(f"{inst.symbol} {interval} to {z}", len(bars))


def map_instruments(s, listing: list[dict], wanted: list[Instrument]) -> tuple[dict[int, str], list[str]]:
    """Match our instruments to Kite tokens. Kite's list has no ISIN, so the match is by symbol."""
    stocks = {r["tradingsymbol"]: r["instrument_token"] for r in listing
              if r["segment"] == "NSE" and r["instrument_type"] == "EQ"}
    indices = {(r["exchange"], r["tradingsymbol"]): r["instrument_token"] for r in listing if r["segment"] == "INDICES"}
    tokens, missing, today = {}, [], now_ist().date()
    for inst in wanted:
        token = stocks.get(inst.symbol) if inst.kind in ("stock", "fund") else indices.get((exchange_of(inst), inst.symbol))
        if not token:
            missing.append(inst.symbol)
            continue
        tokens[inst.id] = token
        current = s.scalar(select(InstrumentMapping).where(
            InstrumentMapping.instrument_id == inst.id, InstrumentMapping.provider == "kite",
            InstrumentMapping.valid_to.is_(None)))
        if current and (current.provider_token, current.provider_symbol) == (token, inst.symbol):
            continue
        if current:
            current.valid_to = today
            s.flush()
        s.add(InstrumentMapping(instrument_id=inst.id, provider="kite", provider_symbol=inst.symbol,
                                provider_token=token, valid_from=today))
    return tokens, missing


def refresh_sessions(s):
    """Rebuild the session list from Nifty 50, which trades in every session."""
    counts = select(MarketBar.session_date, func.count().filter(MarketBar.interval == "15minute")).join(
        Instrument).where(Instrument.kind == "index", Instrument.symbol == "NIFTY 50").group_by(MarketBar.session_date)
    for day, n in s.execute(counts).all():
        stmt = insert(TradingSession).values(session_date=day, bars_15m=n or None)
        s.execute(stmt.on_conflict_do_update(index_elements=["session_date"], set_={"bars_15m": n or None}))


def settle_from_quotes(ctx, kite: KiteClient, wanted: list[Instrument]):
    """After the close, put the closing price from live quotes on today's bars.

    The candle taken in the evening can miss the closing auction. The bar stays provisional
    until the official one is read on a later day.
    """
    today = now_ist().date()
    if last_final_date() != today:
        return
    keys = {quote_key(i): i.id for i in wanted}
    quotes, raw = kite.quotes(list(keys))
    changed = 0
    with session_scope() as s:
        for content in raw:
            save_artifact(s, "kite", f"{ROOT}/quote?close={today}", content, ctx.run_id)
        for key, q in quotes.items():
            if key not in keys or not q.get("last_price") or not str(q.get("timestamp")).startswith(str(today)):
                continue
            price = Decimal(str(q["last_price"]))
            changed += s.execute(update(MarketBar).where(
                MarketBar.instrument_id == keys[key], MarketBar.interval == "day", MarketBar.session_date == today,
                MarketBar.close != price).values(
                close=price, high=func.greatest(MarketBar.high, price), low=func.least(MarketBar.low, price),
                source=PROVISIONAL)).rowcount
        # Bars loaded before closes were tracked carry no mark yet.
        s.execute(update(MarketBar).where(MarketBar.interval == "day", MarketBar.session_date == today,
                                          MarketBar.source == FINAL).values(source=PROVISIONAL))
    ctx.details["closes_from_quotes"] = changed



def followed(s) -> list[int]:
    return s.scalars(select(BuyOrder.instrument_id).where(BuyOrder.status.in_(("waiting", "held", "selling"))).union(select(BuyIdea.instrument_id).where(BuyIdea.exit_kind.is_(None) | (BuyIdea.exit_kind == "open")))).all()


def run(ctx, kite: KiteClient | None = None, end: date | None = None):
    kite = kite or current_client()
    listing = []
    for exchange in ("NSE", "NSEIX", "GLOBAL"):
        part, raw = kite.instruments(exchange)
        listing += part
        with session_scope() as s:
            save_artifact(s, "kite", f"{ROOT}/instruments/{exchange}", raw, ctx.run_id)
    with session_scope() as s:
        stocks = members(s)
        if stocks:  # a company you bought or that is still followed needs prices after it leaves the index
            stocks += s.scalars(select(Instrument).where(Instrument.id.in_(followed(s)), Instrument.id.not_in([i.id for i in stocks])))
            stocks += [i for i in wider(s) if i.id not in {x.id for x in stocks}]  # last, so the Nifty 100 is complete first
            stocks += funds(s)
        indices = list(s.scalars(select(Instrument).where(
            Instrument.kind.in_(("index", "global"))).order_by(Instrument.id)))
        if not stocks:
            raise RuntimeError("Load the Nifty 100 list first (job: universe)")
        tokens, missing = map_instruments(s, listing, indices + stocks)
    ctx.details["unmapped"] = missing
    loader, failed = Loader(ctx, kite, end), {}
    # Indices first: they define the trading sessions. Daily before 15-minute, so charts appear early.
    for interval in INTERVALS:
        for inst in indices + stocks:
            if inst.id not in tokens or interval not in intervals_for(inst):
                continue
            try:
                loader.load(inst, tokens[inst.id], interval)
            except RuntimeError as e:
                failed[inst.symbol] = str(e)
    settle_from_quotes(ctx, kite, [i for i in indices + stocks if i.id in tokens and i.kind != "global"])
    with session_scope() as s:
        refresh_sessions(s)
        enqueue(s, "quality", "follow-up")
    ctx.details["failed"] = failed
