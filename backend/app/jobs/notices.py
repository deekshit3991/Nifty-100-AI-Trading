"""Results dates and surveillance lists. NSE only shows what is in force now, so each check is stamped."""
from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import ExchangeNotice
from ..sources.nse import NseClient
from . import enqueue
from .artifacts import save_artifact
from .universe import members, wider


def run(ctx, client: NseClient | None = None):
    found, now = (client or NseClient()).notices(), now_utc()
    with session_scope() as s:
        ids, n = {i.symbol: i.id for i in members(s) + wider(s)}, 0
        for notices, url, raw in found:
            save_artifact(s, "nse", url, raw, ctx.run_id)
            for x in {x for x in notices if x.symbol in ids}:
                s.execute(insert(ExchangeNotice).values(
                    instrument_id=ids[x.symbol], kind=x.kind, on_date=x.on_date, note=x.note, first_seen_at=now, last_seen_at=now
                ).on_conflict_do_update(index_elements=["instrument_id", "kind", "on_date", "note"], set_={"last_seen_at": now}))
                n += 1
        for name in ("screen", "wide"):  # the scores name coming results and surveillance
            enqueue(s, name, "follow-up")
    ctx.step(f"{n} notices in force", n)
