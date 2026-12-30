from datetime import datetime, time

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import ist_to_utc
from ..models import FinancialFact, FinancialFiling, Instrument
from ..sources import SourceBlocked, SourceError
from ..sources.nse import Filing, NseClient
from ..sources.xbrl import parse
from . import enqueue
from .artifacts import save_artifact
from .universe import members


def record_filings(s, inst: Instrument, filings: list[Filing]) -> int:
    since = ist_to_utc(datetime.combine(settings().history_start, time()))
    n = 0
    for f in filings:
        if f.published_at < since:
            continue
        n += len(s.execute(insert(FinancialFiling).values(
            instrument_id=inst.id, status="listed" if f.xbrl_url else "no_xbrl", **vars(f)
        ).on_conflict_do_nothing().returning(FinancialFiling.id)).all())
    return n


def store_facts(s, filing: FinancialFiling, content: bytes) -> int:
    p = parse(content)
    s.execute(delete(FinancialFact).where(FinancialFact.filing_id == filing.id))
    s.add_all(FinancialFact(filing_id=filing.id, **vars(f)) for f in p.facts)
    filing.template, filing.raw_facts, filing.status, filing.error = p.template, p.raw, "parsed", None
    # The document itself is the better witness for its period and basis.
    if p.period_end != filing.period_end or (p.basis and p.basis != filing.basis):
        filing.error = f"Listing said {filing.period_end} {filing.basis}; the file says {p.period_end} {p.basis}"
        filing.period_end, filing.basis = p.period_end, p.basis or filing.basis
    return len(p.facts)


def run(ctx, client: NseClient | None = None):
    nse = client or NseClient()
    with session_scope() as s:
        stocks = members(s)
    for inst in stocks:
        found = nse.result_filings(inst.symbol)
        with session_scope() as s:
            new = record_filings(s, inst, found)
        ctx.step(f"{inst.symbol}: {new} new filings listed", new)
    with session_scope() as s:
        # Failed files are tried again on each run.
        todo = waiting(s, [i.id for i in stocks])
    failed = read(ctx, nse, todo)
    ctx.details.update(files=len(todo), failed=failed)
    if len(todo) > failed:  # check new figures now, not after tomorrow's prices
        with session_scope() as s:
            enqueue(s, "quality", "follow-up")


def waiting(s, ids: list[int]) -> list:
    return s.execute(select(FinancialFiling.id, FinancialFiling.xbrl_url, Instrument.symbol).join(Instrument).where(
        FinancialFiling.status.in_(["listed", "failed"]), FinancialFiling.xbrl_url.is_not(None), Instrument.id.in_(ids)
    ).order_by(FinancialFiling.published_at.desc())).all()


def read(ctx, nse, todo: list) -> int:
    """Download and store results files. Returns how many could not be read."""
    failed = 0
    for i, (fid, url, symbol) in enumerate(todo, 1):
        n = 0
        try:
            content = nse.document(url)
            with session_scope() as s:
                save_artifact(s, "nse", url, content, ctx.run_id)
            with session_scope() as s:  # separate, so an unreadable file is still on record
                n = store_facts(s, s.get(FinancialFiling, fid), content)
        except SourceBlocked:
            raise
        except SourceError as e:
            failed += 1
            with session_scope() as s:
                f = s.get(FinancialFiling, fid)
                f.status, f.error = "failed", str(e)
        ctx.step(f"Results file {i} of {len(todo)} ({symbol})", n)
    return failed
