"""Splits, bonuses, dividends and other events, kept for reference.

Kite's price history already reflects past splits and bonuses, so nothing here changes prices.
"""
from datetime import timedelta

from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import now_ist
from ..models import CorporateAction
from ..sources.nse import NseClient
from .artifacts import save_artifact
from .universe import members


def run(ctx, client: NseClient | None = None):
    nse = client or NseClient()
    with session_scope() as s:
        stocks = members(s)
    for inst in stocks:
        n = store(ctx, nse, inst)
        ctx.step(f"{inst.symbol}: {n} actions", n)


def store(ctx, nse, inst) -> int:
    start, end = settings().history_start, now_ist().date() + timedelta(days=60)
    actions, url, raw = nse.actions(inst.symbol, start, end)
    with session_scope() as s:
        save_artifact(s, "nse", url, raw, ctx.run_id)
        for a in actions:
            values = dict(instrument_id=inst.id, ex_date=a.ex_date, record_date=a.record_date, subject=a.subject,
                          action_types=a.types, price_factor=a.price_factor, cash_amount=a.cash_amount,
                          published_at=a.published_at, source_url=url)
            stmt = insert(CorporateAction).values(**values)
            s.execute(stmt.on_conflict_do_update(
                index_elements=["instrument_id", "ex_date", "subject"],
                set_={k: values[k] for k in ("record_date", "action_types", "price_factor", "cash_amount")}))
    return len(actions)
