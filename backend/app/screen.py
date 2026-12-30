"""Stock screen: a quality score and a valuation score for each company, worked out from its own filings.

Quality asks how good the business is; valuation asks how cheap it is against its own past and its peers. Both run from
0 to 100. The weights, scales and marks are starting guesses, so nothing here is a signal to buy.

Rules that hold throughout:
* A figure counts only from the first session after it was published.
* Nothing is filled in. A part needs 60% of its inputs by weight, and a score needs every part.
* Company types that cannot be compared are not scored on the same method, and some are not scored at all.
* On each scale, 0 is about where the weakest tenth of the Nifty 100 stood in December 2026 and 100 about where the
  strongest quarter did, rounded. They were not fitted to share-price returns. Banks, lenders and insurers are too
  few for that, so theirs are judgement.
Change VERSION whenever a weight, scale or formula changes.
"""
from bisect import bisect_left, bisect_right, insort
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cached_property
from statistics import fmean, median, pstdev

from sqlalchemy import text

from . import valuation as V
from .core.timeutil import IST

VERSION = "1"
QUALITY_MARK, VALUATION_MARK = 70, 55
ENOUGH = 0.6  # share of a part's weight that must be known
OWN_WINDOW, OWN_MIN = 756, 252  # three years of sessions, and the least that will do
MIN_PEERS = 3
STALE_DAYS = 200  # from the end of the latest quarter reported
MIN_TRADED = 20e7  # rupees a day
MAX_SPREAD_BPS = 15
RESULTS_WINDOW = 3  # sessions
TRAP_CAP = 50

# ---------- which method suits which company ----------
# The second line of each list holds companies of the Nifty 500 outside the Nifty 100.
LENDERS = {"BAJFINANCE", "CHOLAFIN", "IRFC", "MUTHOOTFIN", "PFC", "SHRIRAMFIN", "TATACAP",
           "AADHARHFC", "AAVAS", "APTUS", "BAJAJHFL", "CANFINHOME", "CGCL", "CREDITACC", "FIVESTAR", "HDBFS", "HOMEFIRST", "HUDCO", "IIFL", "IREDA", "LICHSGFIN", "LTF", "M&MFIN", "MANAPPURAM", "PIRAMALFIN",
           "PNBHOUSING", "POONAWALLA", "RECLTD", "SAMMAANCAP", "SBICARD", "SUNDARMFIN"}
FEE_BASED = {"BSE", "HDFCAMC",  # financial firms that earn fees, so the ordinary method fits
             "ABSLAMC", "ANANDRATHI", "CAMS", "CDSL", "CRISIL", "ICICIAMC", "IEX", "KFINTECH", "MCX", "NAM-INDIA", "PAYTM", "PINELABS", "POLICYBZR", "UTIAMC"}
HOLDINGS = {"BAJAJFINSV", "BAJAJHLDNG", "JIOFIN",
            "ABCAPITAL", "AIIL", "CHOLAHLDNG", "MFSL", "TATAINVEST"}
# Brokers hold their clients' money, which looks like their own cash and debt.
BROKERS = {"360ONE", "ANGELONE", "CHOICEIN", "GROWW", "JMFINANCIL", "MOTILALOFS", "NUVAMA"}
PUBLIC_BANKS = {"BANKBARODA", "CANBK", "PNB", "SBIN", "UNIONBANK",
                "BANKINDIA", "CENTRALBK", "INDIANB", "IOB", "MAHABANK", "UCOBANK"}
# Their consolidated accounts include a lender, whose borrowings would look like the company's own debt.
FINANCE_ARM = {"BAJAJ-AUTO", "GRASIM", "LT", "M&M", "TVSMOTOR",
               "ASHOKLEY", "GODREJIND"}
HEAVY = {"Power", "Telecommunication"}  # large, slow-paying assets: lower returns and more debt are normal

MODELS = {"company": "Ordinary company", "heavy": "Power or telecom company", "bank": "Bank", "lender": "Lender (NBFC)",
          "insurer": "Life insurer"}


def model_of(symbol: str, industry: str, template: str | None) -> tuple[str | None, str]:
    """The method for a company, or why there is none."""
    if template in ("bank", "insurer"):
        return template, ""
    if symbol in HOLDINGS:
        return None, "A holding company: its value lies in stakes in other businesses, which this method cannot judge."
    if symbol in BROKERS:
        return None, "A broker: its accounts hold clients' money, which this method cannot tell from its own."
    if symbol in LENDERS:
        return "lender", ""
    if industry == "Financial Services" and symbol not in FEE_BASED:
        return None, "This financial company has not been given a method yet."
    if template is None:
        return None, "No readable results yet."
    return ("heavy" if industry in HEAVY else "company"), ""


# ---------- the methods ----------
@dataclass(frozen=True)
class Input:
    name: str
    weight: float
    unit: str  # % | x | days | points
    scale: tuple  # ((raw, score), ...) from low raw to high raw; straight lines in between, flat outside


def up(low, high):
    return (low, 0), (high, 100)


def down(best, worst):
    return (best, 100), (worst, 0)


GOVERNANCE = ("Governance and disclosure", 20, {
    "audit": Input("Auditor's opinion, from the latest accounts that state one", 45, "", up(0, 1)),
    "pledge": Input("Promoters' shares that are pledged", 35, "%", down(0, 25)),
    "on_time": Input("Quarters reported within the legal time limit, last 8", 20, "%", up(50, 100))})
STEADY = Input("Swings in yearly profit around its trend, last 3 years", 35, "%", down(2, 15))


def company(heavy: bool) -> dict:
    return {
        "returns": ("Profitability and returns", 25, {
            "roce": Input("Return on capital employed", 50, "%", up(6, 16) if heavy else up(8, 35)),
            "roce_change": Input("Change in that return over a year", 20, "points", up(-6, 4)),
            "margin_swing": Input("Swings in operating margin around its average, last 3 years", 30, "%", down(2, 15))}),
        "cash": ("Cash generation", 20, {
            "cash_conversion": Input("Operating cash flow against operating profit, up to 3 years", 50, "%", up(50, 95)),
            "free_cash": Input("Free cash flow against revenue, up to 3 years", 50, "%", up(-2, 15))}),
        "balance": ("Balance sheet", 15, {
            "net_debt": Input("Net debt against yearly operating profit", 50, "x", down(1, 7) if heavy else down(0, 3)),
            "cover": Input("Profit before interest against interest", 35, "x", up(1.2, 6) if heavy else up(3, 25)),
            "current": Input("Current assets against current liabilities", 15, "x", up(0.5, 1.3) if heavy else up(0.8, 1.9))}),
        "earnings": ("Earnings quality", 20, {
            "profit_swing": STEADY,
            "accruals": Input("Profit not backed by cash, against assets, up to 3 years", 25, "%", down(-5, 4)),
            "one_offs": Input("One-off items against yearly profit", 20, "%", down(0, 15)),
            "working_capital": Input("Change in days of sales tied up in working capital, over a year", 20, "days", down(-6, 25))}),
        "governance": GOVERNANCE}


METHODS = {
    "company": company(False), "heavy": company(True),
    "bank": {
        "assets": ("Asset quality", 30, {
            "gross_npa": Input("Bad loans before provisions", 30, "%", down(1, 4)),
            "net_npa": Input("Bad loans after provisions", 25, "%", down(0.2, 1)),
            "npa_change": Input("Change in bad loans over a year", 15, "points", down(-0.5, 0.5)),
            "provision_cover": Input("Bad loans already provided for", 15, "%", up(50, 80)),
            "credit_cost": Input("Yearly provisions against loans", 15, "%", down(0.2, 1.5))}),
        "capital": ("Capital", 15, {"cet1": Input("Core capital ratio (CET1)", 100, "%", up(9, 16))}),
        "returns": ("Profitability and returns", 25, {
            "roa": Input("Return on assets", 50, "%", up(0.5, 2)), "roe": Input("Return on equity", 30, "%", up(8, 18)),
            "profit_swing": Input(STEADY.name, 20, "%", STEADY.scale)}),
        "funding": ("Funding and growth", 10, {
            "deposit_share": Input("Deposits in deposits plus borrowings", 50, "%", up(70, 92)),
            "loan_growth": Input("Loan growth over a year", 50, "%", ((0, 20), (10, 100), (18, 100), (35, 20)))}),
        "governance": GOVERNANCE},
    "lender": {
        "assets": ("Asset quality", 20, {
            "credit_cost": Input("Yearly loan losses against loans", 70, "%", down(0.3, 3)),
            "credit_cost_change": Input("Change in that over a year", 30, "points", down(-0.5, 0.5))}),
        "capital": ("Capital", 15, {"equity_share": Input("Net worth against total assets", 100, "%", up(8, 22))}),
        "returns": ("Profitability and returns", 30, {
            "roa": Input("Return on assets", 45, "%", up(0.8, 4)), "roe": Input("Return on equity", 35, "%", up(8, 20)),
            "profit_swing": Input(STEADY.name, 20, "%", STEADY.scale)}),
        "funding": ("Funding and growth", 15, {
            "spread": Input("Income on assets less cost of borrowing", 50, "points", up(0.5, 6)),
            "loan_growth": Input("Loan growth over a year", 50, "%", ((0, 20), (10, 100), (25, 100), (45, 20)))}),
        "governance": GOVERNANCE},
    "insurer": {
        "solvency": ("Solvency", 20, {"solvency": Input("Solvency ratio (the legal minimum is 1.5)", 100, "x", up(1.5, 2.2))}),
        "customers": ("Policies kept", 20, {
            "persistency13": Input("Premiums still paid after 13 months", 60, "%", up(70, 88)),
            "persistency61": Input("Premiums still paid after 61 months", 40, "%", up(40, 65))}),
        "returns": ("Profitability and returns", 25, {
            "roe": Input("Return on shareholders' funds", 60, "%", up(8, 18)),
            "profit_swing": Input(STEADY.name, 40, "%", STEADY.scale)}),
        "growth": ("Growth and costs", 15, {
            "premium_growth": Input("Growth in net premiums over a year", 50, "%", up(0, 18)),
            "expense_ratio": Input("Running costs against premiums, latest quarter", 50, "%", down(10, 25))}),
        "governance": GOVERNANCE},
}
NOT_COVERED = {
    "company": "Estimate revisions, related-party deals and debt due dates are not in the files.",
    "bank": "New bad loans in the quarter are not in the files.",
    "lender": "Bad-loan ratios and the regulatory capital ratio are not in the files, so loan losses and net worth stand in for them.",
    "insurer": "Embedded value and the value of new business are not in the files.",
}
NOT_COVERED["heavy"] = NOT_COVERED["company"]

MEASURES = {"earnings": "Price to earnings, without one-off items", "ebitda": "Enterprise value to operating profit",
            "fcf": "Price to free cash flow", "book": "Price to book"}
# Which measures count for each kind, by weight.
PRICED_ON = {"company": {"earnings": 40, "ebitda": 35, "fcf": 25}, "finance_arm": {"earnings": 60, "book": 40},
             "bank": {"book": 60, "earnings": 40}, "lender": {"book": 60, "earnings": 40}}
PRICED_ON["heavy"] = PRICED_ON["company"]
VALUATION_PARTS = {"own": ("Against its own past 3 years", 40), "peers": ("Against its peers", 30), "support": ("Growth and strength behind the price", 30)}
GROWTH = Input("Yearly profit before one-off items, change over a year", 40, "%", up(-10, 20))


def points(scale, x: float) -> float:
    if x <= scale[0][0]:
        return float(scale[0][1])
    for (a, sa), (b, sb) in zip(scale, scale[1:]):
        if x <= b:
            return sa + (sb - sa) * (x - a) / (b - a)
    return float(scale[-1][1])


@dataclass
class Got:
    raw: float | None = None
    as_of: date | None = None
    note: str = ""  # shown in place of the number, or why it is missing
    score: float | None = None


def missing(why: str) -> Got:
    return Got(note=why)


# ---------- filings ----------
KEYS = {
    "OneD": ["RevenueFromOperations", "ProfitBeforeExceptionalItemsAndTax", "ProfitBeforeTax", "FinanceCosts", "OtherIncome", "ExceptionalItemsBeforeTax",
             "DepreciationDepletionAndAmortisationExpense", "ProfitOrLossAttributableToOwnersOfParent", "ProfitLossForPeriod",
             "ProfitLossFromDiscontinuedOperationsAfterTax", "ImpairmentOnFinancialInstruments", "InterestEarned", "Income",
             "ProfitLossForThePeriod", "ProfitLossFromOrdinaryActivitiesBeforeTax", "ExceptionalItems", "ProvisionsOtherThanTaxAndContingencies",
             "ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",
             "GrossNonPerformingAssets", "NonPerformingAssets", "PercentageOfGrossNpa", "PercentageOfNpa", "CET1Ratio", "NetPremiumIncome",
             "ProfitLossAfterTaxAndExtraordinaryItems", "ProfitLossBeforeTax", "SolvencyRatio", "PersistencyRatio13ThMonth", "PersistencyRatio61ThMonth",
             "ExpensesOfManagementRatio"],
    "FourD": ["CashFlowsFromUsedInOperatingActivities", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
              "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities", "PurchaseOfIntangibleAssetsUnderDevelopment",
              "PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities", "RevenueFromOperations", "ProfitBeforeExceptionalItemsAndTax",
              "ProfitBeforeTax", "ExceptionalItemsBeforeTax", "FinanceCosts", "OtherIncome", "DepreciationDepletionAndAmortisationExpense",
              "ProfitLossForPeriod", "ProfitLossFromDiscontinuedOperationsAfterTax"],
    "OneI": ["Equity", "EquityAttributableToOwnersOfParent", "NonControllingInterest", "Assets", "CurrentAssets", "CurrentLiabilities",
             "BorrowingsCurrent", "BorrowingsNoncurrent", "Borrowings", "DebtSecurities", "SubordinatedLiabilities", "Deposits",
             "CashAndCashEquivalents", "BankBalanceOtherThanCashAndCashEquivalents", "CurrentInvestments", "TradeReceivablesCurrent",
             "Inventories", "TradePayablesCurrent", "Loans", "Advances", "Capital", "ReservesAndSurplus", "ShareholdersFunds"],
}
OPINION = "DeclarationOfUnmodifiedOpinionOrStatementOnImpactOfAuditQualification"
CAPEX = KEYS["FourD"][1:5]
SQL = """
    select f.id, f.instrument_id, f.basis, f.template, f.period_end, f.published_at, f.xbrl_url,
           (select jsonb_object_agg(k, d -> k) from unnest(cast(:one as text[])) k where d ? k) q,
           (select jsonb_object_agg(k, y -> k) from unnest(cast(:four as text[])) k where y ? k) y,
           (select jsonb_object_agg(k, i -> k) from unnest(cast(:inst as text[])) k where i ? k) i,
           d ->> 'DateOfStartOfFinancialYear' fy_start, d ->> :opinion opinion,
           array(select g.kind from result_flag g where g.filing_id = f.id) flags
    from financial_filing f
    cross join lateral (select f.raw_facts -> 'OneD' d, f.raw_facts -> 'FourD' y, f.raw_facts -> 'OneI' i offset 0) r
    where f.status = 'parsed' and f.instrument_id = any(:ids)
    order by f.published_at, f.id"""


@dataclass
class Report:
    basis: str
    end: date
    known: date  # first session that could use it
    published: datetime
    q: dict = field(default_factory=dict)
    y: dict = field(default_factory=dict)
    i: dict = field(default_factory=dict)
    template: str = "company"
    year_start: date | None = None
    opinion: str = ""
    url: str | None = None
    shares: float | None = None


def known_from(moment: datetime) -> date:
    local = moment.astimezone(IST)
    return local.date() + timedelta(days=local.time() > V.MARKET_CLOSE)


@dataclass
class Company:
    id: int
    symbol: str
    name: str
    industry: str
    reports: list[Report] = field(default_factory=list)  # in order of publication
    holdings: list[tuple] = field(default_factory=list)  # (known, period end, promoter %, pledged % or None, url)
    demergers: list[date] = field(default_factory=list)  # only those large enough to break comparisons
    dates: list[date] = field(default_factory=list)
    closes: list[float] = field(default_factory=list)
    peer: bool = True  # whether others are compared with it. A share you hold outside the Nifty 500 is not


def back(day: date, months: int) -> tuple[int, int]:
    n = day.year * 12 + day.month - 1 - months
    return n // 12, n % 12 + 1


class View:
    """What was known about one company on a given day."""

    def __init__(self, c: Company, day: date):
        self.c, self.day = c, day
        self.known = [r for r in c.reports if r.known <= day]
        self.latest = {(r.basis, r.end): r for r in self.known}  # a later file for the same period replaces the earlier one
        self.by_month = {(b, e.year, e.month): r for (b, e), r in self.latest.items()}
        self.split = max((d for d in c.demergers if d <= day), default=None)
        self.basis = self.pick(8, "standalone" if c.symbol in FINANCE_ARM else None)
        self.template = self.known[-1].template if self.known else None

    def pick(self, quarters: int, forced: str | None = None) -> str:
        """Consolidated accounts, unless they are a quarter behind or too short a history compared with the standalone ones."""
        if forced:
            return forced
        ends = {b: sorted(e for x, e in self.latest if x == b) for b in ("consolidated", "standalone")}
        a, b = ends["consolidated"], ends["standalone"]
        if not a or not b:
            return "consolidated" if a else "standalone"
        return "standalone" if (b[-1] - a[-1]).days > 100 or (len(a) < quarters < len(b) + 1) else "consolidated"

    def at(self, months: int = 0, basis: str | None = None) -> Report | None:
        basis = basis or self.basis
        ends = [e for b, e in self.latest if b == basis]
        return self.by_month.get((basis, *back(max(ends), months))) if ends else None

    @cached_property
    def last(self) -> date | None:
        r = self.at()
        return r.end if r else None

    def flow(self, get, shift: int = 0, basis: str | None = None) -> float | None:
        """Four quarters added up, ending `shift` months before the latest. Nothing if one is missing."""
        rows = [self.at(shift + m, basis) for m in (0, 3, 6, 9)]
        values = [get(r) if r else None for r in rows]
        return None if None in values else sum(values)

    def comparable(self, months: int = 12, basis: str | None = None) -> bool:
        """False if the year that ended `months` before the latest quarter includes a business that has since left."""
        r = self.at(0, basis)
        return not (self.split and r and self.split > r.end - timedelta(days=round((months + 12) * 30.44) + 5))

    def rolling(self, get) -> list[float]:
        """Yearly totals for each quarter end of the past three years, oldest first; stops at the first gap or large demerger."""
        out = []
        for shift in range(0, 27, 3):
            v = self.flow(get, shift)
            if v is None or not self.comparable(shift):
                break
            out.append(v)
        return out[::-1]

    def sheet(self, months: int = 0, need: str = "Assets", basis: str | None = None) -> Report | None:
        """The latest balance sheet, or the one a year or so before it."""
        basis = basis or self.basis
        ends = sorted((e for (b, e), r in self.latest.items() if b == basis and r.i.get(need) is not None), reverse=True)
        if not ends or (self.day - ends[0]).days > 400:
            return None
        return self.by_month.get((basis, *back(ends[0], months)), None) if not months or self.by_month.get(
            (basis, *back(ends[0], months)), Report("", self.day, self.day, None)).i.get(need) is not None else None

    def years(self, basis: str | None = None) -> list[Report]:
        """Up to three full financial years with a cash-flow statement, latest first."""
        out = [r for (b, e), r in self.latest.items() if b == (basis or self.basis) and r.year_start
               and 350 <= (e - r.year_start).days <= 380 and "CashFlowsFromUsedInOperatingActivities" in r.y]
        out.sort(key=lambda r: r.end, reverse=True)
        return out[:3] if out and (self.day - out[0].end).days < 550 else []


# ---------- figures read from one report ----------
def ordinary(d: dict) -> float | None:
    """Profit before tax and one-off items. A few files leave this line out."""
    p, total = d.get("ProfitBeforeExceptionalItemsAndTax"), d.get("ProfitBeforeTax")
    return p if p is not None or total is None else total - d.get("ExceptionalItemsBeforeTax", 0)


def before_one_offs(r: Report) -> float | None:
    if r.template == "company":
        return ordinary(r.q)
    pbt = r.q.get("ProfitLossFromOrdinaryActivitiesBeforeTax", r.q.get("ProfitLossBeforeTax"))
    return None if pbt is None else pbt - (r.q.get("ExceptionalItems") or 0)


def ebit(d: dict) -> float | None:
    p = ordinary(d)
    return None if p is None else p + d.get("FinanceCosts", 0)


def ebitda(d: dict) -> float | None:
    p = ebit(d)
    return None if p is None else p + d.get("DepreciationDepletionAndAmortisationExpense", 0) - d.get("OtherIncome", 0)


def profit(r: Report) -> float | None:
    q = r.q
    if r.template == "bank":
        return q.get("ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates") or q.get("ProfitLossForThePeriod")
    if r.template == "insurer":
        return q.get("ProfitLossAfterTaxAndExtraordinaryItems")
    return q.get("ProfitOrLossAttributableToOwnersOfParent") or q.get("ProfitLossForPeriod")


def core_profit(r: Report) -> float | None:
    """Owners' profit without one-off items (after an assumed 25% tax) and without businesses being closed or sold."""
    p = profit(r)
    if p is None:
        return None
    return p - 0.75 * (r.q.get("ExceptionalItemsBeforeTax" if r.template == "company" else "ExceptionalItems") or 0) \
        - (r.q.get("ProfitLossFromDiscontinuedOperationsAfterTax") or 0)


def cash_profit(r: Report) -> float | None:
    """The year's profit without one-off gains, which bring no operating cash."""
    p = r.y.get("ProfitLossForPeriod")
    return None if p is None else p - 0.75 * r.y.get("ExceptionalItemsBeforeTax", 0) - r.y.get("ProfitLossFromDiscontinuedOperationsAfterTax", 0)


def debt(r: Report) -> float:
    return sum(r.i.get(k) or 0 for k in ("BorrowingsCurrent", "BorrowingsNoncurrent", "Borrowings", "DebtSecurities", "SubordinatedLiabilities"))


def cash(r: Report) -> float:
    return sum(r.i.get(k) or 0 for k in ("CashAndCashEquivalents", "BankBalanceOtherThanCashAndCashEquivalents", "CurrentInvestments"))


def free_cash(r: Report) -> float:
    return r.y["CashFlowsFromUsedInOperatingActivities"] - sum(abs(r.y.get(k) or 0) for k in CAPEX)


def net_worth(r: Report) -> float | None:
    if r.template == "bank":
        a, b = r.i.get("Capital"), r.i.get("ReservesAndSurplus")
        return None if a is None or b is None else a + b
    return r.i.get("ShareholdersFunds") if r.template == "insurer" else r.i.get("EquityAttributableToOwnersOfParent") or r.i.get("Equity")


def swing(values: list[float], trend: bool) -> float | None:
    """Usual distance from the average (or from a straight trend), as % of the average."""
    m = fmean(values)
    if m <= 0:
        return None
    if trend:
        n, mid = len(values), (len(values) - 1) / 2
        slope = sum((i - mid) * v for i, v in enumerate(values)) / sum((i - mid) ** 2 for i in range(n))
        values = [v - slope * (i - mid) for i, v in enumerate(values)]
    return 100 * pstdev(values) / m


# ---------- quality inputs ----------
NEED_YEAR, NEED_TWO = "Needs four quarters of results in a row", "Needs results a year earlier"
NEED_LONG = "Needs eight quarters of results in a row, without a large demerger"
LEFT = "Last year's figures include business that has since been demerged"
NO_SHEET, NO_OLD_SHEET, NO_CASH = "No recent balance sheet", "No balance sheet a year earlier", "No full-year cash-flow statement"


def profit_swing(v: View) -> Got:
    years = v.rolling(before_one_offs)
    if len(years) < 5:
        return missing(NEED_LONG)
    x = swing(years, True)
    return Got(None, v.last, "Losses", 0) if x is None else Got(x, v.last)


def per_average(v: View, top: float | None, get, need: str) -> Got:
    """A yearly figure against the average of the latest balance sheet and the one a year before."""
    a, b = v.sheet(0, need), v.sheet(12, need)
    if top is None:
        return missing(NEED_YEAR)
    base = [x for x in (get(a) if a else None, get(b) if b else None) if x is not None]
    if not a or not base:
        return missing(NO_SHEET)
    m = fmean(base)
    return Got(None, v.last, "Net worth is negative", 0) if m <= 0 else Got(100 * top / m, v.last)


def governance(v: View) -> dict[str, Got]:
    out = {"audit": missing("No audited accounts yet"), "pledge": missing("No shareholding file yet"), "on_time": missing("Needs four quarters")}
    said = [r for r in v.known if "unmodified" in r.opinion or "impact" in r.opinion]
    if said:
        end = max(r.end for r in said)
        bad = [r for r in said if r.end == end and "impact" in r.opinion and v.latest[r.basis, r.end] is r]
        out["audit"] = Got(None, end, f"Qualified ({' and '.join(sorted({r.basis for r in bad}))} accounts)", 0) if bad else Got(None, end, "Clean", 100)
    rows = [h for h in v.c.holdings if h[0] <= v.day]
    if rows:
        _, end, held, pledged, _ = max(rows, key=lambda h: (h[1], h[0]))
        if (v.day - end).days > STALE_DAYS:
            out["pledge"] = missing(f"The latest shareholding file is for {end}")
        elif pledged is not None:
            out["pledge"] = Got(None, end, "No promoter", 100) if not held else Got(pledged, end)
        else:
            out["pledge"] = missing("The file does not say")
    first: dict[date, date] = {}
    for r in v.known:
        first.setdefault(r.end, r.published.astimezone(IST).date())
    ends = sorted(first, reverse=True)[:8]
    if len(ends) >= 4:
        # 45 days after a quarter and 60 after the year end, plus a day for files sent around midnight.
        year_ends = {r.end for r in v.known if r.year_start and (r.end - r.year_start).days > 350}
        ok = [(first[e] - e).days <= (61 if e in year_ends else 46) for e in ends]
        out["on_time"] = Got(100 * sum(ok) / len(ok), ends[0])
    return out


def company_inputs(v: View) -> dict[str, Got]:
    out = {}
    year = v.flow(lambda r: ebit(r.q))
    before = v.flow(lambda r: ebit(r.q), 12)
    op = v.flow(lambda r: ebitda(r.q))
    employed = lambda r: (r.i.get("Equity") or 0) + debt(r)
    out["roce"] = per_average(v, year, employed, "Equity")
    a, b = v.sheet(0, "Equity"), v.sheet(12, "Equity")
    if before is None:
        out["roce_change"] = missing(NEED_TWO)
    elif not v.comparable():
        out["roce_change"] = missing(LEFT)
    elif not b or out["roce"].raw is None:
        out["roce_change"] = missing(NO_OLD_SHEET)
    else:
        # Each year against its closing capital, so that both are measured alike.
        now, then = employed(a), employed(b)
        out["roce_change"] = Got(100 * year / now - 100 * before / then, v.last) if now > 0 and then > 0 else missing("Net worth is negative")
    ops, sales = v.rolling(lambda r: ebitda(r.q)), v.rolling(lambda r: r.q.get("RevenueFromOperations"))
    margins = [100 * x / y for x, y in zip(ops, sales) if y > 0] if len(ops) == len(sales) else []
    if len(margins) < 5:
        out["margin_swing"] = missing(NEED_LONG)
    else:
        x = swing(margins, False)
        out["margin_swing"] = Got(None, v.last, "Operating losses", 0) if x is None else Got(x, v.last)

    years = v.years()
    if not years:
        out.update({k: missing(NO_CASH) for k in ("cash_conversion", "free_cash", "accruals")})
    else:
        end, flow = years[0].end, sum(r.y["CashFlowsFromUsedInOperatingActivities"] for r in years)
        ops = [ebitda(r.y) for r in years]
        sales = [r.y.get("RevenueFromOperations") for r in years]
        out["cash_conversion"] = missing("No operating profit in the file") if None in ops else \
            Got(100 * flow / sum(ops), end) if sum(ops) > 0 else Got(None, end, "Operating losses", 0)
        out["free_cash"] = missing("No revenue in the file") if None in sales or sum(sales) <= 0 else \
            Got(100 * sum(map(free_cash, years)) / sum(sales), end)
        pairs = [(cash_profit(r), r.i.get("Assets")) for r in years]
        out["accruals"] = missing("No profit or assets in the file") if any(None in p for p in pairs) else \
            Got(100 * (sum(p for p, _ in pairs) - flow) / sum(x for _, x in pairs), end)

    if not a or op is None:
        out["net_debt"] = missing(NO_SHEET if not a else NEED_YEAR)
    else:
        net = debt(a) - cash(a)
        out["net_debt"] = Got(None, a.end, "Net cash", 100) if net <= 0 else Got(None, a.end, "Debt and operating losses", 0) if op <= 0 else Got(net / op, a.end)
    interest = v.flow(lambda r: r.q.get("FinanceCosts"))
    if year is None or interest is None:
        out["cover"] = missing(NEED_YEAR)
    else:
        out["cover"] = Got(None, v.last, "Losses", 0) if year <= 0 else Got(None, v.last, "Hardly any interest", 100) if interest <= year / 100 else Got(year / interest, v.last)
    s = v.sheet(0, "CurrentAssets")
    out["current"] = Got(s.i["CurrentAssets"] / s.i["CurrentLiabilities"], s.end) if s and s.i.get("CurrentLiabilities") else missing("Not in this company's balance sheet")

    out["profit_swing"] = profit_swing(v)
    total, odd = v.flow(before_one_offs), v.flow(lambda r: abs(r.q.get("ExceptionalItemsBeforeTax") or 0))
    out["one_offs"] = missing(NEED_YEAR) if total is None else Got(None, v.last, "Losses", 0) if total <= 0 else Got(100 * odd / total, v.last)
    tied = lambda r: r.i["TradeReceivablesCurrent"] + (r.i.get("Inventories") or 0) - (r.i.get("TradePayablesCurrent") or 0)
    s, old = v.sheet(0, "TradeReceivablesCurrent"), v.sheet(12, "TradeReceivablesCurrent")
    revenue = lambda r: r.q.get("RevenueFromOperations")
    if not s or not old or not v.comparable():
        out["working_capital"] = missing(LEFT if s and old else "Not in this company's balance sheet" if a and not s else NO_OLD_SHEET)
    else:
        # Sales for the year up to each balance sheet, which may be a quarter older than the latest results.
        lag = (v.last.year - s.end.year) * 12 + v.last.month - s.end.month
        now, then = v.flow(revenue, lag), v.flow(revenue, lag + 12)
        out["working_capital"] = Got(365 * (tied(s) / now - tied(old) / then), s.end) if now and then and min(now, then) > 0 else missing(NEED_TWO)
    return out


def bank_inputs(v: View) -> dict[str, Got]:
    r, old = v.at(), v.at(12)
    pct = lambda x, k: 100 * x.q[k] if x and x.q.get(k) else None  # 0 means "not given"
    give = lambda x: Got(x, v.last) if x is not None else missing("Not given in the latest results")
    out = {"gross_npa": give(pct(r, "PercentageOfGrossNpa")), "net_npa": give(pct(r, "PercentageOfNpa")), "cet1": give(pct(r, "CET1Ratio"))}
    a, b = pct(r, "PercentageOfGrossNpa"), pct(old, "PercentageOfGrossNpa")
    out["npa_change"] = Got(a - b, v.last) if a and b else missing(NEED_TWO)
    gross, net = (r.q.get("GrossNonPerformingAssets"), r.q.get("NonPerformingAssets")) if r else (None, None)
    out["provision_cover"] = give(100 * (1 - net / gross) if gross and net else None)
    out["credit_cost"] = per_average(v, v.flow(lambda x: x.q.get("ProvisionsOtherThanTaxAndContingencies")), lambda x: x.i.get("Advances"), "Advances")
    year = v.flow(profit)
    out["roa"] = per_average(v, year, lambda x: x.i.get("Assets"), "Assets")
    out["roe"] = per_average(v, year, net_worth, "ReservesAndSurplus")
    out["profit_swing"] = profit_swing(v)
    s, past = v.sheet(0, "Advances"), v.sheet(12, "Advances")
    d, w = (s.i.get("Deposits"), s.i.get("Borrowings")) if s else (None, None)
    out["deposit_share"] = Got(100 * d / (d + w), s.end) if d and w is not None else missing(NO_SHEET)
    out["loan_growth"] = Got(100 * (s.i["Advances"] / past.i["Advances"] - 1), s.end) if s and past else missing(NO_OLD_SHEET)
    return out


def lender_inputs(v: View) -> dict[str, Got]:
    out = lender_figures(v)
    for months in (0, 12):  # IRFC's assets were mostly leases until 2025
        r = v.sheet(months, "Loans")
        if r and r.i["Loans"] < 0.5 * (r.i.get("Assets") or 0):
            for k in ("credit_cost", "credit_cost_change", "loan_growth")[months // 12:]:
                out[k] = missing("Loans were less than half of its assets")
    return out


def lender_figures(v: View) -> dict[str, Got]:
    lost, before = v.flow(lambda r: r.q.get("ImpairmentOnFinancialInstruments")), v.flow(lambda r: r.q.get("ImpairmentOnFinancialInstruments"), 12)
    out = {"credit_cost": per_average(v, lost, lambda r: r.i.get("Loans"), "Loans")}
    s, past = v.sheet(0, "Loans"), v.sheet(12, "Loans")
    out["credit_cost_change"] = Got(100 * (lost / s.i["Loans"] - before / past.i["Loans"]), v.last) if s and past and None not in (lost, before) else missing(NEED_TWO)
    year = v.flow(profit)
    a, b = v.sheet(0, "Equity"), v.sheet(12, "Equity")
    out["equity_share"] = Got(100 * a.i["Equity"] / a.i["Assets"], a.end) if a and a.i.get("Assets") else missing(NO_SHEET)
    out["roa"] = per_average(v, year, lambda r: r.i.get("Assets"), "Assets")
    out["roe"] = per_average(v, year, net_worth, "Equity")
    out["profit_swing"] = profit_swing(v)
    owed = lambda r: debt(r) + (r.i.get("Deposits") or 0)
    income, interest = v.flow(lambda r: r.q.get("RevenueFromOperations")), v.flow(lambda r: r.q.get("FinanceCosts"))
    if a and b and None not in (income, interest) and owed(a) + owed(b) > 0:
        out["spread"] = Got(100 * (2 * income / (a.i["Assets"] + b.i["Assets"]) - 2 * interest / (owed(a) + owed(b))), v.last)
    else:
        out["spread"] = missing(NO_OLD_SHEET)
    out["loan_growth"] = Got(100 * (s.i["Loans"] / past.i["Loans"] - 1), s.end) if s and past else missing(NO_OLD_SHEET)
    return out


def insurer_inputs(v: View) -> dict[str, Got]:
    r = v.at()

    def ratio(key, size):
        """Some files divide these ratios by 100, and older ones then round them away (0.02 for 1.97)."""
        x = r.q.get(key) if r else None
        if x and x < 0.05:
            x = None if round(x, 2) == x else x * 100
        return Got(x * size, v.last) if x else missing("Not given in the latest results")
    out = {"solvency": ratio("SolvencyRatio", 1), "persistency13": ratio("PersistencyRatio13ThMonth", 100), "persistency61": ratio("PersistencyRatio61ThMonth", 100),
           "expense_ratio": ratio("ExpensesOfManagementRatio", 100)}
    out["roe"] = per_average(v, v.flow(profit), net_worth, "ShareholdersFunds")
    out["profit_swing"] = profit_swing(v)
    a, b = (v.flow(lambda x: x.q.get("NetPremiumIncome"), n) for n in (0, 12))
    out["premium_growth"] = Got(100 * (a / b - 1), v.last) if a and b else missing(NEED_TWO)
    return out


INPUTS = {"company": company_inputs, "heavy": company_inputs, "bank": bank_inputs, "lender": lender_inputs, "insurer": insurer_inputs}


# ---------- putting inputs together ----------
def weigh(items: list[tuple[float, float | None]]) -> float | None:
    """The weighted average of what is known, if enough of it is."""
    have = [(w, x) for w, x in items if x is not None]
    known, total = sum(w for w, _ in have), sum(w for w, _ in items)
    return sum(w * x for w, x in have) / known if have and known >= ENOUGH * total else None


def score_input(spec: Input, g: Got) -> Got:
    if g.score is None and g.raw is not None:
        g.score = points(spec.scale, g.raw)
    return g


@dataclass
class Quality:
    model: str | None
    why: str = ""
    score: float | None = None
    parts: dict[str, float | None] = field(default_factory=dict)
    inputs: dict[str, Got] = field(default_factory=dict)
    basis: str = ""
    period_end: date | None = None


def quality(c: Company, day: date) -> Quality:
    v = View(c, day)
    model, why = model_of(c.symbol, c.industry, v.template)
    if model in ("bank", "insurer"):  # only the standalone files give bad loans, capital and solvency for all
        v.basis = "standalone"
    if not model or v.last is None:
        return Quality(model, why or "No readable results yet.")
    got = INPUTS[model](v) | governance(v)
    parts = {}
    for key, (_, _, inputs) in METHODS[model].items():
        parts[key] = weigh([(spec.weight, score_input(spec, got[k]).score) for k, spec in inputs.items()])
    short = [METHODS[model][k][0].lower() for k, x in parts.items() if x is None]
    total = None if short else sum(METHODS[model][k][1] * x for k, x in parts.items()) / 100
    return Quality(model, f"Too little data for {names(short)}." if short else "", total, parts, got, v.basis, v.last)


def names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


# ---------- valuation ----------
@dataclass
class Worth:
    """Per-share figures known from a given day, on today's share basis."""
    start: date
    basis: str = ""
    period_end: date | None = None
    earnings: float | None = None
    ebitda: float | None = None
    net_debt: float | None = None  # includes minority owners' share
    fcf: float | None = None
    book: float | None = None
    growth: Got = field(default_factory=lambda: missing(NEED_TWO))
    falling: bool = False
    demerged: date | None = None


def growth_of(v: View, basis: str) -> tuple[Got, bool]:
    now, year, two = (v.flow(before_one_offs, n, basis) for n in (0, 12, 24))
    end = v.at(0, basis)
    if now is None or year is None or end is None:
        return missing(NEED_TWO), False
    if not v.comparable(12, basis):
        return missing(LEFT), False
    # Down two years running, and by more than a tenth in all.
    falling = two is not None and now < year < two and now < 0.9 * two and v.comparable(24, basis)
    if year <= 0:
        return Got(None, end.end, "From loss to profit" if now > 0 else "Losses", 100 if now > 0 else 0), falling
    return Got(100 * (now / year - 1), end.end), falling


def worth(c: Company, day: date, model: str) -> Worth:
    v = View(c, day)
    basis = v.pick(4)
    out, r = Worth(day, basis), v.at(0, basis)
    if not r:
        return out
    out.period_end = r.end
    out.demerged = max((d for d in c.demergers if d <= day and d > r.end - timedelta(days=365)), default=None)
    out.growth, out.falling = growth_of(v, basis)
    n = r.shares
    if not n:
        return out
    per = lambda x: x / n if x is not None else None
    out.earnings = per(v.flow(core_profit, 0, basis))
    need = {"bank": "ReservesAndSurplus"}.get(model, "Equity")
    s = v.sheet(0, need, basis)
    out.book = per(net_worth(s)) if s else None
    if model in ("company", "heavy") and c.symbol not in FINANCE_ARM:
        out.ebitda = per(v.flow(lambda x: ebitda(x.q), 0, basis))
        out.net_debt = per(debt(s) - cash(s) + (s.i.get("NonControllingInterest") or 0)) if s else None
        years = v.years(basis)
        out.fcf = per(free_cash(years[0])) if years else None
    return out


def cheapness(w: Worth, price: float) -> dict[str, float]:
    """Each measure as a yield, so that more is always cheaper and losses rank last."""
    out = {k: x / price for k, x in (("earnings", w.earnings), ("fcf", w.fcf), ("book", w.book)) if x is not None}
    if w.ebitda is not None and w.net_debt is not None and price + w.net_debt > 0:
        out["ebitda"] = w.ebitda / (price + w.net_debt)
    return out


def rank(ordered: list[float], x: float) -> float:
    """The share of values below x, with equal ones sharing the middle. x is one of them."""
    a, b = bisect_left(ordered, x), bisect_right(ordered, x)
    return 50 * (a + b) / len(ordered)


def peer_group(c: Company, model: str | None) -> str | None:
    if model == "bank":
        return "Public-sector banks" if c.symbol in PUBLIC_BANKS else "Private banks"
    if model == "lender":
        return "Lenders (NBFCs)"
    return c.industry if model in ("company", "heavy") and c.industry != "Financial Services" else None


@dataclass
class Priced:
    score: float | None = None
    why: str = ""
    parts: dict[str, float | None] = field(default_factory=dict)
    detail: dict = field(default_factory=dict)
    capped: bool = False


class Track:
    """One company through time: its yields for each session, and where each stood in its own past."""

    def __init__(self, c: Company, sessions: list[date]):
        self.c = c
        self.q_steps = self._steps({r.known for r in c.reports} | {h[0] for h in c.holdings}, lambda d: quality(c, d))
        self.model = self.q_steps[-1][1].model if self.q_steps else model_of(c.symbol, c.industry, None)[0]
        self.w_steps = self._steps({r.known for r in c.reports} | set(c.demergers), lambda d: worth(c, d, self.model)) if self.model else []
        self.yields: dict[date, dict[str, float]] = {}
        self.own: dict[date, dict[str, tuple]] = {}  # measure -> (rank, middle yield, sessions)
        windows, order = defaultdict(list), defaultdict(list)
        at = -1
        for day, close in zip(c.dates, c.closes):
            while at + 1 < len(self.w_steps) and self.w_steps[at + 1][0] <= day:
                at += 1
            if at < 0:
                continue
            got = self.yields[day] = cheapness(self.w_steps[at][1], close)
            own = self.own[day] = {}
            for k, x in got.items():
                line, seen = order[k], windows[k]
                insort(line, x)
                seen.append(x)
                if len(seen) > OWN_WINDOW:
                    del line[bisect_left(line, seen[-OWN_WINDOW - 1])]
                own[k] = (rank(line, x), line[len(line) // 2], len(line))

    @staticmethod
    def _steps(days: set[date], make) -> list[tuple]:
        return [(d, make(d)) for d in sorted(days)]

    @staticmethod
    def _on(steps, day):
        n = bisect_right([d for d, _ in steps], day)
        return steps[n - 1][1] if n else None

    def quality(self, day: date) -> Quality:
        q = self._on(self.q_steps, day) or Quality(None, "No readable results yet.")
        if q.score is not None and (day - q.period_end).days > STALE_DAYS:
            return Quality(q.model, f"The latest results are for {q.period_end:%b %Y}, which is too old.", None, q.parts, q.inputs, q.basis, q.period_end)
        return q

    def worth(self, day: date) -> Worth | None:
        return self._on(self.w_steps, day)


def price_kind(t: Track) -> str:
    return "finance_arm" if t.c.symbol in FINANCE_ARM else t.model


def value_day(t: Track, day: date, q: Quality, groups: dict) -> Priced:
    """`groups` holds, for the day, each peer group's sorted yields by measure."""
    if not t.model or t.model == "insurer":
        return Priced(why="Insurers are priced on embedded value, which is not in the exchange files." if t.model else q.why)
    w, got = t.worth(day), t.yields.get(day)
    if not w or not got:
        return Priced(why="No results to compare the price with yet.")
    if w.period_end and (day - w.period_end).days > STALE_DAYS:
        return Priced(why=f"The latest results are for {w.period_end:%b %Y}, which is too old.")
    if w.demerged:
        return Priced(why=f"The last four quarters include business that left in the demerger of {w.demerged.day} {w.demerged:%b %Y}, but the price does not.")
    weights, own, group = PRICED_ON[price_kind(t)], t.own[day], peer_group(t.c, t.model)
    rows, own_scores, peer_scores = {}, [], []
    for k, weight in weights.items():
        x, (place, middle, n) = got.get(k), own.get(k, (None, None, 0))
        others = groups.get((group, k), []) if group else []
        enough = x is not None and len(others) > MIN_PEERS
        a, b = place if n >= OWN_MIN else None, rank(others, x) if enough else None
        own_scores.append((weight, a))
        peer_scores.append((weight, b))
        rest = list(others)
        if enough and t.c.peer:
            rest.remove(x)
        rows[k] = {"yield": x, "own": a, "own_middle": middle if n >= OWN_MIN else None, "sessions": n, "peers": b,
                   "peer_middle": median(rest) if enough else None}
    has_group = group and any(len(groups.get((group, k), [])) > MIN_PEERS for k in weights)
    strength = [q.parts.get(k) for k in ("returns", "balance" if "balance" in q.parts else "assets")]
    parts = {"own": weigh(own_scores), "support": weigh([(GROWTH.weight, score_input(GROWTH, w.growth).score), (30, strength[0]), (30, strength[1])])}
    if has_group:
        parts["peers"] = weigh(peer_scores)
    reasons = {"own": "less than a year of its own history", "peers": "too few peers with figures", "support": "no growth figures yet"}
    short = [reasons[k] for k, x in parts.items() if x is None]
    detail = {"measures": rows, "group": group if has_group else None, "basis": w.basis, "period_end": w.period_end}
    if short:
        return Priced(None, f"Not enough to go on: {names(short)}.", parts, detail)
    used = sum(VALUATION_PARTS[k][1] for k in parts)
    total = sum(VALUATION_PARTS[k][1] * x for k, x in parts.items()) / used
    capped = w.falling and total > TRAP_CAP
    return Priced(TRAP_CAP if capped else total, "", parts, detail, capped)


# ---------- loading ----------
def floats(d: dict | None) -> dict[str, float]:
    return {k: x for k, v in (d or {}).items() if (x := V.number(v)) is not None}


def iso(x) -> date | None:
    try:
        return date.fromisoformat((x or "")[:10])
    except ValueError:
        return None


def load(s, wide: bool = False, only: int | None = None) -> tuple[list[Company], list[date]]:
    """`wide` takes the Nifty 500, with any share you hold outside it, instead of the Nifty 100, and `only` a single company of either."""
    out = {i: Company(i, symbol, name, industry or "", peer=peer) for i, symbol, name, industry, peer in s.execute(text(
        f"select id, symbol, name, industry, is_active or in_500 from instrument where kind = 'stock' and {'id = :i' if only else '(in_500 or id in (select instrument_id from holding))' if wide else 'is_active'} order by symbol"), {"i": only})}
    ids = list(out)
    splits = defaultdict(list)
    for i, day, factor in s.execute(text("""select instrument_id, ex_date, price_factor from corporate_action
            where instrument_id = any(:ids) and ex_date <= current_date and price_factor is not null"""), {"ids": ids}):
        splits[i].append((day, float(factor)))
    # A demerger counts as large if the price opened at least 10% lower. Hindustan Unilever, ITC and Reliance parted with little.
    for i, day in s.execute(text("""select g.instrument_id, g.session_date from price_flag g join market_bar b
            on (b.instrument_id, b.interval, b.ts) = (g.instrument_id, g.interval, g.ts)
            cross join lateral (select close from market_bar p where p.instrument_id = b.instrument_id and p.interval = 'day'
                                and p.ts < b.ts order by ts desc limit 1) p
            where g.kind = 'demerger' and g.instrument_id = any(:ids) and b.open < 0.9 * p.close order by 2"""), {"ids": ids}):
        out[i].demergers.append(day)
    by_stock, shares = defaultdict(list), {}
    for r in s.execute(text(V.FILINGS), {"ids": ids, "since": date(2000, 1, 1), "bank_eps": V.BANK_EPS, "insurer_eps": V.INSURER_EPS}):
        by_stock[r.instrument_id].append(r)
    for i, rows in by_stock.items():
        shares |= {x.filing_id: x.shares for x in V.read(rows, splits[i], hindsight=False)}
    for r in s.execute(text(SQL), {"ids": ids, "one": KEYS["OneD"], "four": KEYS["FourD"], "inst": KEYS["OneI"], "opinion": OPINION}):
        if "scale" in r.flags:
            continue
        q = floats(r.q)
        if "profit_split" in r.flags:
            q.pop("ProfitOrLossAttributableToOwnersOfParent", None)
        out[r.instrument_id].reports.append(Report(
            r.basis, r.period_end, known_from(r.published_at), r.published_at, q, {} if "year_to_date" in r.flags else floats(r.y), floats(r.i),
            r.template, iso(r.fy_start), (r.opinion or "").lower(), r.xbrl_url, shares.get(r.id)))
    for i, moment, end, held, pledged, url in s.execute(text("""select instrument_id, published_at, period_end, promoter_pct, pledged_pct, source_url
            from shareholding where status = 'parsed' and instrument_id = any(:ids) order by published_at"""), {"ids": ids}):
        out[i].holdings.append((known_from(moment), end, float(held), None if pledged is None else float(pledged), url))
    for i, day, close in s.execute(text("""select instrument_id, session_date, close from market_bar
            where interval = 'day' and instrument_id = any(:ids) order by ts"""), {"ids": ids}):
        out[i].dates.append(day)
        out[i].closes.append(float(close))
    return list(out.values()), list(s.scalars(text("select session_date from trading_session order by 1")))


def peers_on(tracks: list[Track], day: date) -> dict:
    groups = defaultdict(list)
    for t in tracks:
        if t.c.peer and (g := peer_group(t.c, t.model)) and not ((w := t.worth(day)) and w.demerged):
            for k, x in t.yields.get(day, {}).items():
                if k in PRICED_ON[price_kind(t)]:
                    groups[g, k].append(x)
    return {k: sorted(v) for k, v in groups.items()}


# ---------- one session, for every company ----------
@dataclass
class Row:
    track: Track
    quality: Quality
    priced: Priced


def score_day(tracks: list[Track], day: date) -> list[Row]:
    groups, out = peers_on(tracks, day), []
    for t in tracks:
        q = t.quality(day)
        out.append(Row(t, q, value_day(t, day, q, groups)))
    return out


def tidy(x: float | None, digits: int = 1) -> float | None:
    return None if x is None else round(x, digits)


def parts_of(r: Row) -> dict:
    return {"quality": {k: tidy(x, 0) for k, x in r.quality.parts.items()}, "valuation": {k: tidy(x, 0) for k, x in r.priced.parts.items()}}


def described_input(spec: Input, g: Got, peer: float | None = None) -> dict:
    return {"name": spec.name, "weight": spec.weight, "unit": spec.unit, "raw": tidy(g.raw, 2), "note": g.note, "score": tidy(g.score, 0),
            "as_of": g.as_of and g.as_of.isoformat(), "peer": tidy(peer, 2),
            "zero_at": next((x for x, s in spec.scale if s == 0), None), "full_at": next((x for x, s in spec.scale if s == 100), None)}


def details(rows: list[Row], checks: dict[int, list[dict]], facts: dict[int, dict]) -> dict[int, dict]:
    """Everything behind each score, with the middle value of its peers beside each input."""
    groups = defaultdict(list)
    for r in rows:
        groups[peer_group(r.track.c, r.quality.model)].append(r)
    out = {}
    for r in rows:
        q, p, c = r.quality, r.priced, r.track.c
        group = peer_group(c, q.model)
        others = [o for o in groups[group] if o is not r and o.track.c.peer and o.quality.model == q.model] if group else []

        def peer(k):
            have = [o.quality.inputs[k].raw for o in others if k in o.quality.inputs and o.quality.inputs[k].raw is not None]
            return median(have) if len(have) >= MIN_PEERS else None
        parts = [{"key": k, "name": name, "weight": weight, "score": tidy(q.parts.get(k)),
                  "inputs": [described_input(spec, q.inputs[i], peer(i)) for i, spec in inputs.items()]}
                 for k, (name, weight, inputs) in METHODS[q.model].items()] if q.model and q.inputs else []
        value = None
        if p.detail:
            total = sum(VALUATION_PARTS[k][1] for k in p.parts)
            times = lambda y: tidy(1 / y, 1) if y and y > 0 else None
            weights = PRICED_ON[price_kind(r.track)]
            growth = r.track.worth(c.dates[-1])
            value = {"group": p.detail["group"], "basis": p.detail["basis"], "period_end": p.detail["period_end"].isoformat() if p.detail["period_end"] else None,
                     "capped": p.capped,
                     "parts": [{"key": k, "name": VALUATION_PARTS[k][0], "weight": round(100 * VALUATION_PARTS[k][1] / total), "score": tidy(p.parts[k])}
                               for k in VALUATION_PARTS if k in p.parts],
                     "measures": [{"name": MEASURES[k], "weight": weights[k], "now": times(m["yield"]), "loss": m["yield"] is not None and m["yield"] <= 0,
                                   "own_middle": times(m["own_middle"]), "own": tidy(m["own"], 0), "peer_middle": times(m["peer_middle"]),
                                   "peers": tidy(m["peers"], 0), "sessions": min(m["sessions"], OWN_WINDOW)} for k, m in p.detail["measures"].items()],
                     "growth": described_input(GROWTH, growth.growth) if growth else None}
        found = checks.get(c.id, [])
        out[c.id] = {"model": MODELS.get(q.model), "why_quality": q.why if q.score is None else "", "why_valuation": p.why, "basis": q.basis,
                     "period_end": q.period_end and q.period_end.isoformat(), "not_covered": NOT_COVERED.get(q.model, ""), "group": group if others else None,
                     "quality": parts, "valuation": value, "checks": found, "facts": facts.get(c.id, {}), "result": result(q.score, p.score, found)}
    return out


def result(q: float | None, v: float | None, checks: list[dict]) -> str:
    if q is None or v is None:
        return "none"
    # Rounded first, so the result always agrees with the numbers shown.
    if round(q, 1) < QUALITY_MARK or round(v, 1) < VALUATION_MARK:
        return "below"
    levels = {c["level"] for c in checks}
    return "hold" if "hold" in levels else "check" if levels else "meets"


# ---------- things to know before acting on a score ----------
def sessions_until(day: date, target: date, holidays: set[date]) -> int:
    n = 0
    while day < target:
        day += timedelta(days=1)
        n += day.weekday() < 5 and day not in holidays
    return n


def live_checks(s, companies: list[Company], day: date, now: datetime, holidays: set[date]) -> tuple[dict, dict]:
    """Checks and facts as of now. `hold` is a reason to wait; `check` is something for a person to read first."""
    checks, facts = defaultdict(list), defaultdict(dict)

    def add(i, level, kind, words, url=None):
        checks[i].append({"level": level, "kind": kind, "text": words, "url": url})
    seen = s.execute(text("select max(started_at) from ingestion_run where name = 'notices' and status = 'succeeded'")).scalar()
    if seen is None or now - seen > timedelta(days=4):
        for c in companies:
            add(c.id, "check", "notices", "Results dates and surveillance lists have not been checked in the last four days.")
    else:
        for i, kind, on, note in s.execute(text("""select instrument_id, kind, on_date, note from exchange_notice
                where last_seen_at >= :seen order by on_date"""), {"seen": seen}):
            if kind == "surveillance":
                add(i, "hold", kind, f"On an exchange surveillance list: {note}")
            elif on > day and "results_on" not in facts[i]:
                facts[i]["results_on"] = on.isoformat()
                if (n := sessions_until(day, on, holidays)) <= RESULTS_WINDOW:
                    add(i, "hold", kind, f"Results are due on {on.day} {on:%b}, {n} session{'s' if n > 1 else ''} away.")
    for i, traded in s.execute(text("""select instrument_id, percentile_cont(0.5) within group (order by close * volume) from (
            select instrument_id, close, volume, row_number() over (partition by instrument_id order by ts desc) n from market_bar
            where interval = 'day' and session_date <= :day and session_date > cast(:day as date) - 60) b where n <= 20 group by 1"""), {"day": day}):
        facts[i]["traded"] = round(float(traded))
        if traded < MIN_TRADED:
            add(i, "hold", "liquidity", f"Only ₹{float(traded) / 1e7:.0f} crore changes hands on a usual day.")
    for i, spread, n in s.execute(text("""select instrument_id, percentile_cont(0.5) within group (order by spread_bps), count(*) from quote_snapshot
            where spread_bps is not null and captured_at > :since group by 1"""), {"since": now - timedelta(days=14)}):
        facts[i]["spread_bps"] = round(float(spread), 1)
        if n >= 5 and spread > MAX_SPREAD_BPS:
            add(i, "hold", "liquidity", f"The usual gap between bid and offer is {float(spread):.0f} basis points.")
    for i, payload, url in s.execute(text("""select instrument_id, payload, source_url from research_assessment
            where kind = 'filing' and instrument_id is not null and review_status <> 'rejected' and not (needs_review and review_status = 'pending')
              and payload ->> 'impact' = 'negative' and payload ->> 'materiality' = 'high'
              and (payload ->> 'published_at')::timestamptz > :since order by payload ->> 'published_at' desc"""), {"since": now - timedelta(days=30)}):
        add(i, "check", "filing", (payload.get("reported_facts") or [payload.get("category") or "Negative filing"])[0], url)
    for c in companies:
        v = View(c, day)
        if (g := governance(v)["audit"]).score == 0:
            bad = next((r for r in reversed(v.known) if r.end == g.as_of and "impact" in r.opinion), None)
            add(c.id, "check", "audit", f"The accounts to {g.as_of.day} {g.as_of:%b %Y} were filed with a statement on audit qualifications.", bad and bad.url)
        if held := [h for h in c.holdings if h[0] <= day]:
            _, end, promoter, pledged, url = max(held, key=lambda h: (h[1], h[0]))
            facts[c.id] |= {"promoter_pct": promoter, "pledged_pct": pledged, "holding_url": url, "holding_on": end.isoformat()}
    return dict(checks), dict(facts)


# ---------- for the Companies page ----------
def overview(s) -> dict:
    """The newest scores of every company, all compared with peers from the whole Nifty 500, as for the buy list."""
    day = s.execute(text("select max(session_date) from wide_score where version = :v and detail is not null"), {"v": VERSION}).scalar()
    rows = [] if not day else [dict(r) for r in s.execute(text("""
        select i.symbol, i.name, i.industry, i.is_active large, x.quality, x.valuation, x.detail ->> 'result' result, x.detail ->> 'model' model,
               x.detail ->> 'why_quality' why_quality, x.detail ->> 'why_valuation' why_valuation, x.detail -> 'checks' checks
        from wide_score x join instrument i on i.id = x.instrument_id
        where x.session_date = :d and x.version = :v order by i.symbol"""), {"d": day, "v": VERSION}).mappings()]
    return {"date": day, "version": VERSION, "quality_mark": QUALITY_MARK, "valuation_mark": VALUATION_MARK, "rows": rows,
            "methods": [{"model": MODELS[m], "parts": [{"name": name, "weight": w} for name, w, _ in METHODS[m].values()], "not_covered": NOT_COVERED[m]} for m in METHODS]}


def one(s, instrument_id: int) -> dict:
    """The latest scores with everything behind them, and where they stood three months or so before."""
    rows = s.execute(text("""select session_date as date, quality, valuation, detail from wide_score
        where instrument_id = :i and version = :v order by session_date desc limit 64"""), {"i": instrument_id, "v": VERSION}).mappings().all()
    if not rows or not rows[0]["detail"]:
        return {"date": None}
    before = rows[-1] if len(rows) == 64 else None
    return {**rows[0], "quality_mark": QUALITY_MARK, "valuation_mark": VALUATION_MARK, "before": before and {k: before[k] for k in ("date", "quality", "valuation")}}
