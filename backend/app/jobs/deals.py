"""Bulk and block deals in every company the app follows. NSE publishes them after the close, all companies in one file."""
import re
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ..core.config import settings
from ..core.db import session_scope
from ..core.timeutil import now_ist
from ..models import LargeDeal
from ..sources.nse import NseClient
from .artifacts import save_artifact
from .universe import members, wider

OVERLAP = 7  # days read again, in case a list was not complete
# Funds, insurers, pension schemes and the banks that trade for them. Everyone else, trading firms above all, does not count.
INSTITUTION = re.compile(r"MUTUAL FUND|\bMF\b|\bAMC\b|INSURANCE|\bLIFE\b|PENSION|RETIREMENT|PROVIDENT|SUPERANNUATION|\bFUNDS?\b|GOVERNMENT|MONETARY AUTHORITY|SOVEREIGN|INVESTMENT AUTHORITY|KUWAIT|NORGES|TEMASEK|"
                         r"GOLDMAN|MORGAN|CITIGROUP|SOCIETE|BNP PARIBAS|BOFA|MERRILL|\bUBS\b|NOMURA|HSBC|BARCLAYS|CLSA|COPTHALL|MARSHALL WACE|VANGUARD|BLACKROCK|ISHARES|FIDELITY|\bGQG\b|SCHRODER|ABERDEEN|"
                         r"\bODI\b|\bETF\b|INDEX|EMERGING MARKETS|OPPORTUNITIES|LIFE INS|\bLIC\b", re.I)
NOT_INSTITUTION = re.compile(r"SECURITIES (PVT|PRIVATE|LTD|LIMITED)|STOCK ?BROK|\bHUF\b|FAMILY TRUST|\bLLP\b|TRADING", re.I)


def is_institution(client: str) -> bool:
    return bool(INSTITUTION.search(client)) and not NOT_INSTITUTION.search(client)


def run(ctx, client: NseClient | None = None, again: bool = False):
    """`again` reads everything since the start, for companies that joined later."""
    nse, today = client or NseClient(), now_ist().date()
    with session_scope() as s:
        ids = {i.symbol: i.id for i in members(s) + wider(s)}
        latest = s.scalar(select(func.max(LargeDeal.deal_date)))
    renamed = {old: new for old, new in nse.symbol_changes().items() if new in ids and old not in ids}
    start = max(settings().history_start, latest - timedelta(days=OVERLAP)) if latest and not again else settings().history_start
    while start <= today:
        end = min(date(start.year, 12, 31), today)
        for kind in ("bulk", "block"):
            deals, url, raw = nse.large_deals(kind, start, end)
            copies, rows = Counter(), []
            for d in deals:
                if stock := ids.get(renamed.get(d.symbol, d.symbol)):
                    key = (stock, d.deal_date, d.client, d.side, d.quantity, d.price)
                    copies[key] += 1
                    rows.append(dict(instrument_id=stock, kind=kind, deal_date=d.deal_date, client=d.client, side=d.side, quantity=d.quantity,
                                     price=d.price, copy=copies[key], institution=is_institution(d.client)))
            with session_scope() as s:
                save_artifact(s, "nse", url, raw, ctx.run_id)
                new = sum(len(s.execute(insert(LargeDeal).values(rows[i:i + 2000]).on_conflict_do_nothing().returning(LargeDeal.id)).all()) for i in range(0, len(rows), 2000))
            ctx.step(f"{kind.capitalize()} deals to {end}: {new} new", new)
        start = end + timedelta(days=1)
