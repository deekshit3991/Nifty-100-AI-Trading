"""New exchange announcements of every company the app follows. NSE lists them by day, so more companies need no more requests."""
from datetime import timedelta

from sqlalchemy.dialects.postgresql import insert

from ..core.db import session_scope
from ..core.timeutil import IST, now_ist, parse_nse_datetime
from ..models import Announcement
from ..sources.nse import NseClient
from . import last_success
from .artifacts import save_artifact
from .research_import import link_filings
from .universe import members, wider

FIRST_LOOKBACK_DAYS = 3


def store(s, rows: list[dict], ids: dict[str, int]) -> int:
    n = 0
    for r in rows:
        published = parse_nse_datetime(r.get("an_dt"))
        if r.get("symbol") not in ids or not published or not r.get("seq_id"):
            continue
        url = r.get("attchmntFile")
        n += len(s.execute(insert(Announcement).values(
            instrument_id=ids[r["symbol"]], seq_id=str(r["seq_id"]), category=(r.get("desc") or "Other").strip(),
            summary=(r.get("attchmntText") or "").strip()[:4000] or None, published_at=published,
            attachment_url=url if isinstance(url, str) and url.startswith("https://") else None,
        ).on_conflict_do_nothing().returning(Announcement.id)).all())
    return n


def run(ctx, client: NseClient | None = None):
    nse = client or NseClient()
    today = now_ist().date()
    with session_scope() as s:
        previous = last_success(s, "filings")
        ids = {i.symbol: i.id for i in members(s) + wider(s)}
    if not ids:
        raise RuntimeError("Load the Nifty 100 list first (job: universe)")
    day = previous.astimezone(IST).date() if previous else today - timedelta(days=FIRST_LOOKBACK_DAYS)
    while day <= today:
        rows, url, raw = nse.announcements(day)
        with session_scope() as s:
            save_artifact(s, "nse", url, raw, ctx.run_id)
            n = store(s, rows, ids)
        ctx.step(f"Filings for {day}: {n} new", n)
        day += timedelta(days=1)
    with session_scope() as s:
        ctx.details["linked_to_research"] = link_filings(s)
