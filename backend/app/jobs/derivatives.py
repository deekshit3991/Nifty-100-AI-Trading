"""Futures history, and an end-of-day summary of options, for our stocks and two indices.

Kite keeps no options history once a contract expires, so options are read first: a missed day is lost.
Open interest in the evening is provisional. In expiry week it can show over twice the final figure for the
expiring month, so futures are loaded only up to the last settled day. Options cannot wait, and keep the evening figure.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from math import erf, exp, log, sqrt

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import last_final_date, last_settled_date, now_ist, now_utc
from ..models import FutureBar, Instrument, MarketBar, OptionStrike, OptionSummary, PriceSeries
from ..sources import SourceBlocked, SourceError
from ..sources.kite import ROOT, KiteClient, quote_key
from .artifacts import save_artifact
from .prices import TOLERANCE, current_client, set_series
from .universe import members

INDEX_NAMES = {"NIFTY 50": "NIFTY", "NIFTY BANK": "BANKNIFTY"}  # our symbol -> Kite's name for its contracts
MONTHS = 3          # futures: the current month and the two after it
EXPIRIES = 2        # options: the nearest two monthly expiries
OVERLAP_DAYS = 30
RATE = 0.06         # a rough yearly interest rate; over two months it barely moves the result
MIN_DAYS = 3        # closer to expiry than this, implied volatility is mostly noise


# ---------- implied volatility ----------
def option_value(kind: str, forward: float, strike: float, years: float, vol: float) -> float:
    """Black's formula for an option on a future."""
    sd = vol * sqrt(years)
    d1 = log(forward / strike) / sd + sd / 2
    n = lambda x: (1 + erf(x / sqrt(2))) / 2
    sign = 1 if kind == "CE" else -1
    return exp(-RATE * years) * sign * (forward * n(sign * d1) - strike * n(sign * (d1 - sd)))


def implied_volatility(kind: str, price: float, forward: float, strike: float, years: float) -> float | None:
    """The yearly volatility, as a fraction, that explains the price. None if no value from 1% to 300% does."""
    lo, hi = 0.01, 3.0
    if not option_value(kind, forward, strike, years, lo) < price < option_value(kind, forward, strike, years, hi):
        return None
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if option_value(kind, forward, strike, years, mid) < price else (lo, mid)
    return (lo + hi) / 2


def at_the_money(strikes: list[dict], forward: float) -> float | None:
    """Volatility at the futures price, read between the strikes on either side of it."""
    points = []
    for x in strikes:
        both = [x[k] for k in ("call_iv", "put_iv") if x[k] is not None]
        if both:
            points.append((float(x["strike"]), sum(both) / len(both)))
    below = max((p for p in points if p[0] <= forward), default=None)
    above = min((p for p in points if p[0] >= forward), default=None)
    if not below or not above or above[0] - below[0] > forward * 0.1:
        return None
    if below[0] == above[0]:
        return below[1]
    return below[1] + (above[1] - below[1]) * (forward - below[0]) / (above[0] - below[0])


def fair_price(q: dict, session: date) -> float | None:
    """The last trade if it was late in the session, otherwise the middle of a narrow bid and offer."""
    if str(q.get("last_trade_time")) >= f"{session} 15:00:00" and q["last_price"]:
        return float(q["last_price"])
    depth = q.get("depth") or {}
    bid, ask = (depth[side][0]["price"] if depth.get(side) else 0 for side in ("buy", "sell"))
    return (bid + ask) / 2 if bid and ask and 0 <= ask - bid <= (bid + ask) * 0.05 else None


# ---------- options ----------
def summarise(contracts: list[dict], quotes: dict, spot: float, future: float | None, session: date, expiry: date,
              width: float) -> tuple[dict, list[dict]] | None:
    """One expiry of one stock: totals over every strike, and the rows for strikes near the price."""
    days = (expiry - session).days
    by_strike: dict[Decimal, dict] = defaultdict(dict)
    for c in contracts:
        q = quotes.get("NFO:" + c["tradingsymbol"])
        if q and str(q.get("timestamp")).startswith(str(session)):
            by_strike[Decimal(c["strike"])][c["instrument_type"]] = q
    rows = []
    for strike, pair in sorted(by_strike.items()):
        row = {"strike": strike}
        for kind, side in (("CE", "call"), ("PE", "put")):
            q = pair.get(kind)
            price = fair_price(q, session) if q else None
            iv = (implied_volatility(kind, price, future, float(strike), days / 365)
                  if price and future and days >= MIN_DAYS else None)
            row |= {f"{side}_oi": q and q["oi"], f"{side}_volume": q and q["volume"], f"{side}_price": price, f"{side}_iv": iv}
        rows.append(row)
    total = {k: sum(r[k] or 0 for r in rows) for k in ("call_oi", "put_oi", "call_volume", "put_volume")}
    if not total["call_oi"] + total["put_oi"]:
        return None
    top = {f"top_{side}_strike": max(rows, key=lambda r: r[f"{side}_oi"] or 0)["strike"] if total[f"{side}_oi"] else None
           for side in ("call", "put")}
    return ({**total, **top, "implied_volatility": at_the_money(rows, future) if future else None},
            [r for r in rows if abs(float(r["strike"]) / spot - 1) <= width])


def options(ctx, kite: KiteClient, wanted: list[tuple[Instrument, str]], futures: dict, chains: dict):
    head = kite.quotes(["NSE:NIFTY 50"])[0].get("NSE:NIFTY 50") or {}
    if not head.get("timestamp"):
        return ctx.step("Kite gave no Nifty 50 quote; options skipped")
    session = datetime.strptime(head["timestamp"], "%Y-%m-%d %H:%M:%S").date()
    with session_scope() as s:
        stored = s.scalar(select(func.max(OptionSummary.session_date)))
        traded = session.weekday() < 5 or s.scalar(select(MarketBar.ts).join(Instrument).where(
            Instrument.symbol == "NIFTY 50", MarketBar.interval == "day", MarketBar.session_date == session))
    if session > last_final_date() or not traded:
        return ctx.step("The market is open or has not traded; options are read after the close")
    if stored and stored >= session and now_ist().date() > session:
        return ctx.step(f"Options for {session} are already stored")  # by morning Kite may have cleared some figures

    plan = [(i, name, e) for i, name in wanted for e in [e for e, _ in futures[name] if e > session][:EXPIRIES]
            if chains.get((name, e))]
    future_key = {(name, e): "NFO:" + c["tradingsymbol"] for name, rows in futures.items() for e, c in rows}
    keys = [quote_key(i) for i, _ in wanted]
    for _, name, e in plan:
        keys += [future_key[name, e], *("NFO:" + c["tradingsymbol"] for c in chains[name, e])]
    quotes, raw = kite.quotes(keys)
    at, summaries, near = now_utc(), [], []
    for i, name, e in plan:
        spot, future = quotes.get(quote_key(i)), quotes.get(future_key[name, e])
        if not spot or not str(spot.get("timestamp")).startswith(str(session)):
            continue
        spot = float(spot["last_price"])
        got = summarise(chains[name, e], quotes, spot, fair_price(future, session) if future else None, session, e,
                        0.10 if i.kind == "index" else 0.15)
        if got:
            key = {"instrument_id": i.id, "session_date": session, "expiry": e}
            summaries.append({**key, "captured_at": at, "spot": spot, "run_id": ctx.run_id,
                              "future_price": fair_price(future, session) if future else None, **got[0]})
            near += [{**key, **r} for r in got[1]]
    with session_scope() as s:
        for n, content in enumerate(raw):
            save_artifact(s, "kite", f"{ROOT}/quote?options={session}&part={n}", content, ctx.run_id)
        if summaries:
            for table in (OptionSummary, OptionStrike):
                s.execute(delete(table).where(table.session_date == session))
            s.execute(insert(OptionSummary).values(summaries))
            for n in range(0, len(near), 3000):
                s.execute(insert(OptionStrike).values(near[n:n + 3000]))
    ctx.details["options"] = {"session": str(session), "expiries": len(summaries), "expected": len(plan),
                              "strikes": len(near), "no_quote": len(set(keys) - set(quotes))}
    ctx.step(f"Options for {session}: {len(summaries)} expiries", len(summaries) + len(near))


# ---------- futures ----------
def load_future(ctx, kite: KiteClient, inst: Instrument, position: int, token: str, end: date):
    """Kite joins expired contracts to the live one in the same position, so one request gives the whole history."""
    interval, start = f"future{position}", settings().history_start
    with session_scope() as s:
        series = s.get(PriceSeries, (inst.id, interval))
        if series and series.loaded_to >= end:
            return
        since = series.loaded_to - timedelta(days=OVERLAP_DAYS) if series else start
        stored = dict(s.execute(select(FutureBar.session_date, FutureBar.close).where(
            FutureBar.instrument_id == inst.id, FutureBar.position == position, FutureBar.session_date >= since)).all())

    def fetch(a: date):
        rows, raw = kite.futures(token, a, end)
        with session_scope() as s:
            save_artifact(s, "kite", f"{ROOT}/instruments/historical/{token}/day?continuous=1&oi=1&from={a}&to={end}",
                          raw, ctx.run_id)
        return [r for r in rows if a <= r["session_date"] <= end]

    rows = fetch(since)
    oldest = next((r for r in rows if r["session_date"] in stored), None)
    if oldest and abs(oldest["close"] / stored[oldest["session_date"]] - 1) > TOLERANCE:
        rows = fetch(start)  # a split or bonus: Kite has restated every earlier price
    with session_scope() as s:
        for n in range(0, len(rows), 4000):
            stmt = insert(FutureBar).values([{"instrument_id": inst.id, "position": position, "run_id": ctx.run_id, **r}
                                             for r in rows[n:n + 4000]])
            new = {c: stmt.excluded[c] for c in ("close", "volume", "oi")}
            s.execute(stmt.on_conflict_do_update(
                index_elements=["instrument_id", "position", "session_date"], set_={**new, "run_id": ctx.run_id},
                where=or_(*(getattr(FutureBar, c) != v for c, v in new.items()))))
        set_series(s, inst.id, interval, start, end)
    ctx.step(f"{inst.symbol} futures, month {position}", len(rows))


def run(ctx, kite: KiteClient | None = None, end: date | None = None):
    kite, end = kite or current_client(), end or last_settled_date()
    listing, raw = kite.instruments("NFO")
    with session_scope() as s:
        save_artifact(s, "kite", f"{ROOT}/instruments/NFO", raw, ctx.run_id)
        everyone = [(i, i.symbol) for i in members(s)] + [(i, INDEX_NAMES[i.symbol]) for i in s.scalars(
            select(Instrument).where(Instrument.kind == "index", Instrument.symbol.in_(INDEX_NAMES)))]
    futures, chains = defaultdict(list), defaultdict(list)
    for r in listing:
        if r["segment"] == "NFO-FUT":
            futures[r["name"]].append((date.fromisoformat(r["expiry"]), r))
        elif r["segment"] == "NFO-OPT":
            chains[r["name"], date.fromisoformat(r["expiry"])].append(r)
    for rows in futures.values():
        rows.sort(key=lambda x: x[0])
    wanted = [(i, name) for i, name in everyone if name in futures]
    ctx.details["no_futures"] = sorted(i.symbol for i, name in everyone if name not in futures)

    options(ctx, kite, wanted, futures, chains)
    if any(futures[name][0][0] < now_ist().date() for _, name in wanted):
        # Months would be mixed up until Kite drops the expired contracts, before the market opens.
        return ctx.step("Kite still lists expired contracts; futures will load on the next run")
    failed = {}
    for i, name in wanted:
        for position, (_, c) in enumerate(futures[name][:MONTHS], 1):
            try:
                load_future(ctx, kite, i, position, c["instrument_token"], end)
            except SourceBlocked:
                raise
            except SourceError as e:
                failed[f"{i.symbol} {position}"] = str(e)
    ctx.details["failed"] = failed
    if failed:  # tried again in ten minutes; what loaded is kept
        raise SourceError(f"{len(failed)} futures series could not be loaded, first: {next(iter(failed.values()))}")
