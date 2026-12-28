"""Quarterly shareholding files, mainly for shares that promoters have pledged."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import IST
from ..models import Instrument, Shareholding
from ..sources import SourceBlocked, SourceError
from ..sources.nse import NseClient
from ..sources.shareholding import parse
from . import enqueue
from .artifacts import save_artifact
from .universe import members


def run(ctx, client: NseClient | None = None):
    nse, since = client or NseClient(), settings().history_start
    with session_scope() as s:
        stocks = members(s)
    for inst in stocks:
        found = [h for h in nse.shareholdings(inst.symbol) if h.published_at.astimezone(IST).date() >= since]
        with session_scope() as s:
            new = sum(len(s.execute(insert(Shareholding).values(instrument_id=inst.id, **vars(h)).on_conflict_do_nothing()
                                    .returning(Shareholding.id)).all()) for h in found)
        ctx.step(f"{inst.symbol}: {new} new shareholding files listed")
    with session_scope() as s:
        todo = s.execute(select(Shareholding.id, Shareholding.source_url, Instrument.symbol).join(Instrument).where(
            Shareholding.status != "parsed").order_by(Shareholding.period_end.desc())).all()
    failed = 0
    for n, (sid, url, symbol) in enumerate(todo, 1):
        try:
            content = nse.document(url)
            with session_scope() as s:
                save_artifact(s, "nse", url, content, ctx.run_id)
            with session_scope() as s:
                row = s.get(Shareholding, sid)
                for k, v in vars(parse(content, row.promoter_pct)).items():
                    setattr(row, k, v)
                row.status, row.error = "parsed", None
        except SourceBlocked:
            raise
        except SourceError as e:
            failed += 1
            with session_scope() as s:
                row = s.get(Shareholding, sid)
                row.status, row.error = "failed", str(e)
        ctx.step(f"Shareholding file {n} of {len(todo)} ({symbol})", 1)
    ctx.details.update(files=len(todo), failed=failed)
    with session_scope() as s:
        enqueue(s, "screen", "follow-up")
