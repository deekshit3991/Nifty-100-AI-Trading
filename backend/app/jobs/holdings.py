"""The company shares in your Kite account, and the funds named below. The app only reads them; it cannot buy or sell.

A share the app does not follow yet joins the companies it loads and scores, for as long as you hold it. It never reaches the buy list,
which stays with the Nifty 500. A fund gets prices and a chart, and no score. Other funds and bonds are left out.
"""
from decimal import Decimal

from sqlalchemy import delete, select

from ..core.db import session_scope
from ..core.timeutil import now_utc
from ..models import Holding, Instrument
from ..sources.kite import KiteClient
from . import enqueue
from .buys import after_login
from .prices import current_client
from .quotes import number


FUNDS = {"GOLDBEES": ("Nippon India Gold BeES", "Gold fund")}  # the funds the app follows when they are held: name and what it is


def is_company(isin: str) -> bool:
    """Shares of a company carry 01 as the kind of security. Funds start with INF and government bonds with IN0."""
    return isin[:3] in ("INE", "IN9") and isin[7:9] == "01"


def held(h: dict) -> tuple[int, Decimal]:
    """All shares and their average price: settled, bought yesterday, pledged, and those bought with Kite's margin money."""
    own, margin = sum(h.get(k) or 0 for k in ("quantity", "t1_quantity", "collateral_quantity")), h.get("mtf") or {}
    more = margin.get("quantity") or 0
    paid = own * Decimal(str(h["average_price"])) + more * Decimal(str(margin.get("average_price") or 0))
    return own + more, paid / (own + more) if own + more else Decimal(0)


def run(ctx, kite: KiteClient | None = None):
    kite = kite or current_client()
    got = [(h, *held(h)) for h in kite.holdings()]
    got = [x for x in got if x[1] > 0]
    with session_scope() as s:
        known = {k: i for i, isin, symbol in s.execute(select(Instrument.id, Instrument.isin, Instrument.symbol).where(Instrument.kind.in_(("stock", "fund")))) for k in (isin, symbol)}
    ours = lambda h: known.get(h["isin"]) or known.get(h["tradingsymbol"])  # a split changes the ISIN and keeps the symbol
    fund = lambda h: FUNDS.get(h["tradingsymbol"])
    shares = [x for x in got if ours(x[0]) or is_company(x[0]["isin"]) or fund(x[0])]
    unknown = [x[0] for x in shares if not ours(x[0])]
    listed = {r["tradingsymbol"]: r["name"] for r in kite.instruments("NSE")[0] if r["segment"] == "NSE" and r["instrument_type"] == "EQ"} if unknown else {}
    joined = [h for h in unknown if h["tradingsymbol"] in listed]
    with session_scope() as s:
        for h in joined:
            name, what = fund(h) or (listed[h["tradingsymbol"]].title() or h["tradingsymbol"], None)
            s.add(i := Instrument(kind="fund" if fund(h) else "stock", symbol=h["tradingsymbol"], isin=h["isin"], name=name, industry=what, is_active=False))
            s.flush()
            known[h["isin"]] = i.id
        s.execute(delete(Holding))
        s.add_all(Holding(isin=h["isin"], symbol=h["tradingsymbol"], exchange=h["exchange"], instrument_id=ours(h), quantity=n, average_price=average, last_price=number(h.get("last_price")),
                          previous_close=number(h.get("close_price")), read_at=now_utc()) for h, n, average in shares)
        if joined:  # its prices since 2023, then the results of a company
            enqueue(s, "prices", "holdings", run_after=after_login(s))
        if any(not fund(h) for h in joined):
            enqueue(s, "companies", "holdings")
    ctx.details.update(left_out=sorted(x[0]["tradingsymbol"] for x in got if x not in shares), joined=[h["tradingsymbol"] for h in joined])
    funds = sum(1 for x in shares if fund(x[0]))
    ctx.step(f"{len(shares) - funds} companies{f' and {funds} fund' if funds else ''}{'s' if funds > 1 else ''} in your account", len(shares))
