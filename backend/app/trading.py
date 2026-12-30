"""What the buy list and a company's page share: a company's daily bars, Zerodha's charges, sector indices and coming results."""
from dataclasses import dataclass, field
from datetime import date
from itertools import accumulate

from sqlalchemy import text

from .screen import sessions_until

# Zerodha's delivery charges on NSE, from zerodha.com/charges on 28 December 2026, used for every past day
STT, STAMP, EXCHANGE, SEBI, GST, DP = 0.001, 0.00015, 0.0000307, 0.000001, 0.18, 15.34
SLIP, STOP_SLIP = 0.0005, 0.001  # share of the price lost on an ordinary order and on a stop; own choice

BY_INDUSTRY = {
    "Automobile and Auto Components": "NIFTY AUTO", "Capital Goods": "NIFTY INFRA", "Chemicals": "NIFTY CHEMICALS", "Construction": "NIFTY INFRA", "Construction Materials": "NIFTY CEMENT",
    "Consumer Durables": "NIFTY CONSR DURBL", "Fast Moving Consumer Goods": "NIFTY FMCG", "Financial Services": "NIFTY FIN SERVICE", "Healthcare": "NIFTY PHARMA",
    "Information Technology": "NIFTY IT", "Metals & Mining": "NIFTY METAL", "Oil Gas & Consumable Fuels": "NIFTY OIL AND GAS", "Power": "NIFTY ENERGY", "Realty": "NIFTY REALTY",
    "Services": "NIFTY INFRA", "Telecommunication": "NIFTY INFRA"}  # Consumer Services has no index here
BY_SYMBOL = {
    **dict.fromkeys(("AXISBANK", "HDFCBANK", "ICICIBANK", "KOTAKBANK"), "NIFTY PVT BANK"), **dict.fromkeys(("BANKBARODA", "CANBK", "PNB", "SBIN", "UNIONBANK"), "NIFTY PSU BANK"),
    **dict.fromkeys(("BSE", "HDFCAMC"), "NIFTY CAPITAL MKT"), **dict.fromkeys(("BEL", "HAL", "MAZDOCK", "SOLARINDS"), "NIFTY IND DEFENCE"),
    **dict.fromkeys(("APOLLOHOSP", "MAXHEALTH"), "NIFTY HEALTHCARE"), "COALINDIA": "NIFTY ENERGY", "TMCV": "NIFTY AUTO"}


def sector_of(symbol: str, industry: str | None) -> str | None:
    return BY_SYMBOL.get(symbol) or BY_INDUSTRY.get(industry or "")


@dataclass
class Stock:
    """Daily bars of a company or an index."""
    id: int
    symbol: str
    name: str
    industry: str
    dates: list = field(default_factory=list)
    o: list = field(default_factory=list)
    h: list = field(default_factory=list)
    l: list = field(default_factory=list)
    c: list = field(default_factory=list)
    v: list = field(default_factory=list)
    dividends: list = field(default_factory=list)  # (ex-date, rupees on today's share basis)
    demergers: list = field(default_factory=list)  # first day of the new price

    def prepare(self):
        self.at = {d: i for i, d in enumerate(self.dates)}
        self._c = [0, *accumulate(self.c)]
        return self

    def average(self, i: int, n: int) -> float | None:
        return (self._c[i + 1] - self._c[i + 1 - n]) / n if i + 1 >= n else None


def daily(s, inst, until: date | None = None) -> Stock:
    """The bars as stored."""
    x = Stock(inst.id, inst.symbol, inst.name, getattr(inst, "industry", None) or "")
    for row in s.execute(text("""select session_date, open::float8, high::float8, low::float8, close::float8, volume from market_bar
            where instrument_id = :i and interval = 'day' and (cast(:d as date) is null or session_date <= :d) order by ts"""), {"i": inst.id, "d": until}):
        for column, value in zip((x.dates, x.o, x.h, x.l, x.c, x.v), row):
            column.append(value)
    x.demergers = list(s.scalars(text("select session_date from price_flag where kind = 'demerger' and instrument_id = :i order by 1"), {"i": inst.id}))
    return x.prepare()


def without_gaps(s: Stock) -> Stock:
    """The same company with prices before a demerger scaled down, so that the drop is not taken for a loss."""
    if not s.demergers:
        return s
    o, h, l, c = (list(x) for x in (s.o, s.h, s.l, s.c))
    for d in s.demergers:
        k = s.at.get(d)
        if k:
            f = o[k] / c[k - 1]
            for x in (o, h, l, c):
                x[:k] = [v * f for v in x[:k]]
    return Stock(s.id, s.symbol, s.name, s.industry, s.dates, o, h, l, c, s.v).prepare()


def charges(bought: float, sold: float) -> float:
    levy = (EXCHANGE + SEBI) * (1 + GST)
    return bought * (STT + STAMP + levy) + sold * (STT + levy) + DP


def due_in(s, day: date, closed_days: set) -> dict[int, int]:
    """Sessions from `day` to each company's next results, from the exchange calendar as last seen."""
    out = {}
    for i, on in s.execute(text("""select instrument_id, min(on_date) from exchange_notice where kind = 'results' and on_date > :d and last_seen_at >=
            (select max(started_at) from ingestion_run where name = 'notices' and status = 'succeeded') group by 1"""), {"d": day}):
        out[i] = sessions_until(day, on, closed_days)
    return out


def tidy(x, digits=3):
    """Rounded, and ready to be stored as JSON."""
    if isinstance(x, float):
        return round(x, digits)
    if isinstance(x, dict):
        return {k: tidy(v, digits) for k, v in x.items()}
    return [tidy(v, digits) for v in x] if isinstance(x, (list, tuple)) else x.isoformat() if isinstance(x, date) else x
