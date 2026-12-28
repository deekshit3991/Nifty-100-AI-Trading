"""Live quote snapshots during market hours. Kite has no history for these, so a missed one is lost."""
from datetime import datetime, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import ist_to_utc, now_ist, now_utc
from ..models import Instrument, QuoteSnapshot
from ..sources.kite import KiteClient, quote_key
from .artifacts import save_artifact
from .prices import current_client
from .universe import members

OPEN, CLOSE = time(9, 15), time(15, 30)


def number(x) -> Decimal | None:
    """Kite sends 0 where there is no value."""
    return Decimal(str(x)) if x else None


def snapshot_row(q: dict) -> dict:
    depth = q.get("depth")
    bid, ask = (number(depth[side][0]["price"]) if depth and depth[side] else None for side in ("buy", "sell"))
    spread = (ask - bid) / ((ask + bid) / 2) * 10000 if bid and ask else None
    return dict(quoted_at=ist_to_utc(datetime.strptime(q["timestamp"], "%Y-%m-%d %H:%M:%S")),
                last_price=Decimal(str(q["last_price"])), average_price=number(q.get("average_price")),
                volume=q.get("volume"), best_bid=bid, best_ask=ask, spread_bps=spread,
                buy_quantity=q.get("buy_quantity"), sell_quantity=q.get("sell_quantity"),
                lower_circuit=number(q.get("lower_circuit_limit")), upper_circuit=number(q.get("upper_circuit_limit")),
                depth=depth)


def run(ctx, kite: KiteClient | None = None):
    now = now_ist()
    if now.weekday() > 4 or not OPEN <= now.time() < CLOSE:
        ctx.step("Market closed; nothing saved")
        return
    kite = kite or current_client()
    with session_scope() as s:
        wanted = {quote_key(i): i.id for i in members(s) + list(s.scalars(
            select(Instrument).where(Instrument.kind.in_(("index", "global")))))}
    quotes, raw = kite.quotes(list(wanted))
    # On a holiday Kite still answers, with the previous session's quotes.
    nifty = quotes.get("NSE:NIFTY 50")
    if not nifty or not nifty["timestamp"].startswith(f"{now:%Y-%m-%d}"):
        ctx.step("No trading today; nothing saved")
        return
    at = now_utc()
    rows = [{"instrument_id": wanted[k], "captured_at": at, "run_id": ctx.run_id, **snapshot_row(q)}
            for k, q in quotes.items() if k in wanted and q.get("timestamp")]
    with session_scope() as s:
        for content in raw:
            save_artifact(s, "kite", f"https://api.kite.trade/quote?at={at:%Y-%m-%dT%H:%M:%SZ}", content, ctx.run_id)
        s.execute(insert(QuoteSnapshot).values(rows))
    ctx.details["missing"] = sorted(set(wanted) - set(quotes))
    ctx.step(f"{len(rows)} quotes at {now:%H:%M}", len(rows))
