"""Corporate actions, results and shareholding of the companies outside the Nifty 100: the rest of the Nifty 500, and any share you hold beyond it.

The first load takes hours, so it works in short turns and lets the other NSE jobs in between. NSE still sees one request stream.
"""
import time

from ..core.db import session_scope
from ..sources import SourceBlocked, SourceError
from ..sources.nse import NseClient
from . import More, corporate_actions, enqueue, results, shareholding
from .universe import wider

TURN = 600  # seconds


def run(ctx, after: str = "", found: int = 0, failed: int = 0, skipped: list | None = None, client: NseClient | None = None):
    nse, began, skipped, row = client or NseClient(), time.monotonic(), skipped or [], 0
    with session_scope() as s:
        everyone = wider(s)
    if any(not i.industry for i in everyone) and not after:  # a share that joined because you hold it
        listed = {c.isin: c for c in nse.total()}
        with session_scope() as s:
            for i in wider(s):
                if not i.industry and (c := listed.get(i.isin)):
                    i.name, i.industry = c.name, c.industry
    todo = [i for i in everyone if i.symbol > after]
    for inst in todo:
        at = f"{inst.symbol}, {len(everyone) - len(todo) + todo.index(inst) + 1} of {len(everyone)}"
        try:
            corporate_actions.store(ctx, nse, inst)
            listed = nse.result_filings(inst.symbol)
            with session_scope() as s:
                results.record_filings(s, inst, listed)
            shareholding.listed(nse, inst)
            ctx.step(f"Reading {at}")
            for part in (results, shareholding):
                with session_scope() as s:
                    files = part.waiting(s, [inst.id])
                bad = part.read(ctx, nse, files)
                found, failed = found + len(files) - bad, failed + bad
            row = 0
        except SourceBlocked:
            raise
        except SourceError:  # one company's page may be broken; several in a row mean the site is down
            skipped, row = [*skipped, inst.symbol], row + 1
            if row == 3:
                raise
        ctx.step(f"Finished {at}")
        if time.monotonic() - began > TURN and inst is not todo[-1]:
            raise More({"after": inst.symbol, "found": found, "failed": failed, "skipped": skipped})
    ctx.details.update(companies=len(everyone), files=found, failed=failed, skipped=skipped)
    if found:
        with session_scope() as s:
            enqueue(s, "quality", "follow-up")
