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
from .artifacts import read_artifact, save_artifact
from .universe import members


def run(ctx, client: NseClient | None = None):
    nse = client or NseClient()
    with session_scope() as s:
        stocks = members(s)
    for inst in stocks:
        ctx.step(f"{inst.symbol}: {listed(nse, inst)} new shareholding files listed")
    with session_scope() as s:
        todo = waiting(s, [i.id for i in stocks])
    failed = read(ctx, nse, todo)
    fill_mutual_funds(ctx)
    ctx.details.update(files=len(todo), failed=failed)
    if todo:
        with session_scope() as s:
            for name in ("screen", "wide"):
                enqueue(s, name, "follow-up")


def listed(nse, inst) -> int:
    """Note the company's files. Returns how many are new."""
    since = settings().history_start
    found = [h for h in nse.shareholdings(inst.symbol) if h.published_at.astimezone(IST).date() >= since]
    with session_scope() as s:
        new = sum(len(s.execute(insert(Shareholding).values(instrument_id=inst.id, **vars(h)).on_conflict_do_nothing()
                                .returning(Shareholding.id)).all()) for h in found)
    return new


def waiting(s, ids: list[int]) -> list:
    return s.execute(select(Shareholding.id, Shareholding.source_url, Instrument.symbol).join(Instrument).where(
        Shareholding.status != "parsed", Instrument.id.in_(ids)).order_by(Shareholding.period_end.desc())).all()


def read(ctx, nse, todo: list) -> int:
    """Download and store shareholding files. Returns how many could not be read."""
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
    return failed


def fill_mutual_funds(ctx):
    """Files read before mutual funds were wanted are read again from the saved copies."""
    with session_scope() as s:
        todo = s.execute(select(Shareholding.id, Shareholding.source_url).where(Shareholding.status == "parsed", Shareholding.domestic_pct.is_not(None),
                                                                                 Shareholding.mutual_pct.is_(None))).all()
    for i in range(0, len(todo), 100):
        with session_scope() as s:
            for sid, url in todo[i:i + 100]:
                row, content = s.get(Shareholding, sid), read_artifact(s, url)
                if content:
                    row.mutual_pct = parse(content, row.promoter_pct).mutual_pct
        ctx.step(f"Mutual fund holdings: {min(i + 100, len(todo))} of {len(todo)} files")

