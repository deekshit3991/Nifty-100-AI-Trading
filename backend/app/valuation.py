"""Price to earnings and price to book, from reported results. Nothing is stored: it is worked out on request.

Traps handled here, all seen in real files:
* Kite's prices are split-adjusted and reported EPS is not, so each figure is moved to today's share basis.
* Some files state a wrong share capital or EPS. The share count is taken from the value most nearby files
  agree on, and an EPS that does not fit it is replaced by profit divided by that count. Just after a share issue
  older files would outvote the right one, so a file whose own share capital and EPS agree is believed if it is
  within reach of the others.
* A figure counts only from the day it was published, so the history does not look ahead.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, time, timedelta
from statistics import median

from sqlalchemy import text

from .core.timeutil import IST

MARKET_CLOSE = time(15, 30)
MIN_PEERS = 3
BANK_EPS = "BasicEarningsPerShareAfterExtraordinaryItems"
INSURER_EPS = "BasicAndDilutedEPSAfterExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized"

FILINGS = """
    select f.id, f.instrument_id, f.basis, f.template, f.period_end, f.published_at,
           q ->> 'BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations' eps_company,
           q ->> :bank_eps eps_bank, q ->> :insurer_eps eps_insurer,
           q ->> 'PaidUpValueOfEquityShareCapital' capital, q ->> 'FaceValueOfEquityShareCapital' face,
           i ->> 'EquityAttributableToOwnersOfParent' equity_owners, i ->> 'Equity' equity,
           coalesce(i ->> 'Capital', i ->> 'ShareCapital') share_capital, i ->> 'ReservesAndSurplus' reserves,
           (select a.value from financial_fact a where a.filing_id = f.id and a.period_type = 'quarter'
                and a.metric in ('net_profit_owners', 'net_profit') and (a.value <> 0 or a.metric = 'net_profit')
            order by a.metric desc limit 1) profit,
           array(select g.kind from result_flag g where g.filing_id = f.id and g.period_type in ('quarter', 'all')) flags
    from financial_filing f
    cross join lateral (select f.raw_facts -> 'OneD' q, f.raw_facts -> 'OneI' i offset 0) r
    where f.status = 'parsed' and f.instrument_id = any(:ids) and f.period_end >= :since
    order by f.instrument_id, f.published_at, f.id"""


@dataclass
class Result:
    basis: str
    period_end: date
    start: date  # first session that could use it
    eps: float | None = None
    book: float | None = None
    shares: float | None = None  # on today's share basis
    filing_id: int | None = None


def number(value) -> float | None:
    try:
        return float(str(value).replace(",", "")) if value is not None else None
    except ValueError:
        return None


def close_to(a: float, b: float, share: float = 0.1) -> bool:
    return abs(a - b) <= share * max(abs(a), abs(b))


def agreed(values: list[float]) -> float | None:
    """The value that most others agree with, within 10%. One lone witness is accepted, a split vote is not."""
    if not values:
        return None
    groups = [[v for v in values if close_to(v, x)] for x in values]
    best = max(groups, key=len)
    rivals = [g for g in groups if len(g) == len(best) and not close_to(median(g), median(best))]
    return None if rivals else median(best)


def factor_after(splits: list[tuple[date, float]], day: date) -> float:
    out = 1.0
    for ex_date, factor in splits:
        if ex_date > day:
            out *= factor
    return out


def read(rows, splits, hindsight: bool = True) -> list[Result]:
    """One stock's filings, in publication order, on today's share basis. Without hindsight, a share count is
    checked only against files published by then."""
    parsed, witnesses = [], []
    for r in rows:
        moment = r.published_at.astimezone(IST)
        factor = factor_after(splits, moment.date())
        eps = number(r.eps_bank if r.template == "bank" else r.eps_insurer if r.template == "insurer" else r.eps_company)
        eps = eps * factor if eps is not None else None
        profit, capital, face = number(r.profit), number(r.capital), number(r.face)
        trusted, stated, implied = not r.flags, None, None
        if capital and face:
            stated = capital / face / factor
            witnesses.append((r.period_end, stated, moment))
        if profit and eps and trusted and profit / eps > 0:
            implied = profit / eps
            witnesses.append((r.period_end, implied, moment))
        if r.template == "company":
            equity = number(r.equity_owners if r.basis == "consolidated" else None) or number(r.equity)
        else:
            parts = number(r.share_capital), number(r.reserves)
            equity = sum(parts) if None not in parts else None
        parsed.append((r, moment, eps, profit if trusted else None, equity if "scale" not in r.flags else None,
                       stated if stated and implied and close_to(stated, implied) else None))
    out = []
    for r, moment, eps, profit, equity, own in parsed:
        known = witnesses if hindsight else [w for w in witnesses if w[2] <= moment]
        near = sorted(known, key=lambda w: abs((w[0] - r.period_end).days))[:16]
        shares = agreed([v for _, v, _ in near])
        if own and (shares is None or 1 / 1.6 < own / shares < 1.6):
            shares = own
        if shares and profit is not None:
            implied = profit / shares
            if eps is None or abs(eps - implied) > 0.3 * abs(implied) + 0.1:
                eps = implied
        start = moment.date() + timedelta(days=moment.time() > MARKET_CLOSE)
        out.append(Result(r.basis, r.period_end, start, eps, equity / shares if equity and shares else None, shares, r.id))
    # A balance sheet far from the company's others is misfiled (HDFC Life left out most of its reserves twice).
    for basis in {x.basis for x in out}:
        books = [x for x in out if x.basis == basis and x.book]
        usual = median(x.book for x in books) if len(books) >= 3 else None
        for x in books:
            if usual and usual > 0 and x.book > 0 and not usual / 4 < x.book < usual * 4:
                x.book = None
    return out


def four_quarters(periods: dict[date, Result]) -> tuple[date, float] | None:
    """Earnings for the latest four quarters in a row, or nothing if one is missing."""
    have = sorted((p for p, r in periods.items() if r.eps is not None), reverse=True)[:4]
    if len(have) < 4 or any((a.year - b.year) * 12 + a.month - b.month != 3 for a, b in zip(have, have[1:])):
        return None
    return have[0], sum(periods[p].eps for p in have)


def steps(results: list[Result]) -> list[dict]:
    """EPS and book value per share as known on each date. Consolidated figures win unless they are a full
    quarter behind: the standalone file is often published a day or two earlier."""
    latest: dict[str, dict[date, Result]] = defaultdict(dict)
    out = []
    for r in sorted(results, key=lambda r: r.start):
        latest[r.basis][r.period_end] = r
        best = None
        for basis in ("consolidated", "standalone"):
            got = four_quarters(latest[basis])
            if got and (best is None or (got[0] - best[1]).days > 100):
                best = (basis, *got)
        basis = best[0] if best else "consolidated" if latest["consolidated"] else "standalone"
        books = {p: x.book for p, x in latest[basis].items() if x.book is not None}
        step = {"start": r.start, "basis": basis, "period_end": best[1] if best else None,
                "eps": best[2] if best else None, "book": books[max(books)] if books else None}
        if out and out[-1]["start"] == r.start:
            out[-1] = step
        elif not out or {**out[-1], "start": None} != {**step, "start": None}:
            out.append(step)
    return out


def ratio(price: float, per_share: float | None) -> float | None:
    """A loss or negative net worth has no meaningful ratio."""
    return price / per_share if per_share and per_share > 0 else None


def load(s, ids: list[int], since: date) -> dict[int, list[dict]]:
    by_stock = defaultdict(list)
    for r in s.execute(text(FILINGS), {"ids": ids, "since": since, "bank_eps": BANK_EPS, "insurer_eps": INSURER_EPS}):
        by_stock[r.instrument_id].append(r)
    splits = defaultdict(list)
    for i, day, factor in s.execute(text("""select instrument_id, ex_date, price_factor from corporate_action
            where price_factor is not null and instrument_id = any(:ids) and ex_date <= current_date"""), {"ids": ids}):
        splits[i].append((day, float(factor)))
    return {i: steps(read(rows, splits[i])) for i, rows in by_stock.items()}


def summary(closes: list[tuple[date, float]], history: list[dict], key: str, peers: list[float]) -> dict:
    values, at = [], -1
    for day, close in closes:
        while at + 1 < len(history) and history[at + 1]["start"] <= day:
            at += 1
        values.append((day, ratio(close, history[at][key]) if at >= 0 else None))
    known = [(d, v) for d, v in values if v is not None]
    return {"now": values[-1][1] if values else None,
            "low": min((v for _, v in known), default=None), "high": max((v for _, v in known), default=None),
            "median": median(v for _, v in known) if known else None, "since": known[0][0] if known else None,
            "peer_median": median(peers) if len(peers) >= MIN_PEERS else None, "peers": len(peers)}


def valuation(s, inst) -> dict:
    today = date.today()
    history = load(s, [inst.id], date(2000, 1, 1)).get(inst.id, [])
    closes = [(d, float(c)) for d, c in s.execute(text("""select session_date, close from market_bar
        where instrument_id = :i and interval = 'day' order by ts"""), {"i": inst.id})]
    # Peers need only their latest figures.
    prices = dict(s.execute(text("""select i.id, b.close from instrument i cross join lateral (
            select close from market_bar where instrument_id = i.id and interval = 'day' order by ts desc limit 1) b
        where i.kind = 'stock' and i.is_active and i.industry = :n and i.id <> :i"""), {"n": inst.industry, "i": inst.id}).all())
    others = load(s, list(prices), today - timedelta(days=600)) if prices else {}
    peers = {k: [v for i, h in others.items() if h and (v := ratio(float(prices[i]), h[-1][k]))] for k in ("eps", "book")}
    last = history[-1] if history else None
    demerged = last and last["period_end"] and s.execute(text("""select max(ex_date) from corporate_action
        where instrument_id = :i and action_types @> '["demerger"]' and ex_date between :a and current_date"""),
        {"i": inst.id, "a": last["period_end"] - timedelta(days=365)}).scalar()
    year = [c for d, c in closes if d > closes[-1][0] - timedelta(days=365)] if closes else []
    return {"steps": history, "basis": last and last["basis"], "period_end": last and last["period_end"],
            "eps": last and last["eps"], "book": last and last["book"], "demerged_on": demerged,
            "low_52w": min(year, default=None), "high_52w": max(year, default=None),
            "pe": summary(closes, history, "eps", peers["eps"]), "pb": summary(closes, history, "book", peers["book"])}
