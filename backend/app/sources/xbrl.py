"""Turn an NSE results file into a small common set of metrics.

Traps handled here, all seen in real files:
* Context `FourD` is year to date, but older files give it the quarter's own dates.
* Banks and insurers use different field names from other companies.
* A bank ratio of exactly 0 means "not given", not zero.
* Some files from early 2023 use the standard contexts without defining them. They still state their own dates.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree

from . import SourceError

XBRLI = "{http://www.xbrl.org/2003/instance}"
XBRLDI = "{http://xbrl.org/2006/xbrldi}"

COMMON = {
    "total_income": ["Income"],
    "total_assets": ["Assets"],
    "borrowings": ["Borrowings"],
    "cash_from_operations": ["CashFlowsFromUsedInOperatingActivities"],
    "cash_from_investing": ["CashFlowsFromUsedInInvestingActivities"],
    "cash_from_financing": ["CashFlowsFromUsedInFinancingActivities"],
}
METRICS = {
    "company": COMMON | {
        "revenue": ["RevenueFromOperations"],
        "employee_cost": ["EmployeeBenefitExpense"],
        "finance_cost": ["FinanceCosts"],
        "depreciation": ["DepreciationDepletionAndAmortisationExpense"],
        "profit_before_tax": ["ProfitBeforeTax"],
        "net_profit": ["ProfitLossForPeriod"],
        "net_profit_owners": ["ProfitOrLossAttributableToOwnersOfParent"],
        "eps_basic": ["BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations"],
        "eps_diluted": ["DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations"],
        "equity": ["Equity"],
    },
    "bank": COMMON | {
        "revenue": ["InterestEarned"],
        "interest_expended": ["InterestExpended"],
        "employee_cost": ["EmployeesCost"],
        "operating_profit": ["OperatingProfitBeforeProvisionAndContingencies"],
        "provisions": ["ProvisionsOtherThanTaxAndContingencies"],
        "profit_before_tax": ["ProfitLossFromOrdinaryActivitiesBeforeTax"],
        "net_profit": ["ProfitLossForThePeriod"],
        "net_profit_owners": ["ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates"],
        "eps_basic": ["BasicEarningsPerShareAfterExtraordinaryItems"],
        "eps_diluted": ["DilutedEarningsPerShareAfterExtraordinaryItems"],
        "deposits": ["Deposits"],
        "advances": ["Advances"],
        "gross_npa_pct": ["PercentageOfGrossNpa"],
        "net_npa_pct": ["PercentageOfNpa"],
        "cet1_pct": ["CET1Ratio"],
        "return_on_assets_pct": ["ReturnOnAssets"],
    },
    "insurer": COMMON | {
        "revenue": ["NetPremiumIncome", "NetPremiumWritten", "PremiumEarnedNet", "NetPremiumEarned"],
        "gross_premium": ["GrossPremiumIncome", "GrossPremiumsWritten", "GrossPremiumWritten"],
        "profit_before_tax": ["ProfitLossBeforeTax", "ProfitLossFromOrdinaryActivitiesBeforeTax"],
        "net_profit": ["ProfitLossAfterTaxAndExtraordinaryItems", "ProfitLossAfterTax"],
        "solvency_ratio": ["SolvencyRatio"],
    },
}
NOT_GIVEN_IF_ZERO = {"gross_npa_pct", "net_npa_pct", "cet1_pct", "return_on_assets_pct", "solvency_ratio",
                     "deposits", "advances", "total_assets"}
CONTEXTS = {"OneD": "quarter", "FourD": "ytd", "OneI": "instant"}


@dataclass(frozen=True)
class Fact:
    metric: str
    period_type: str
    period_start: date | None
    period_end: date
    value: Decimal
    unit: str
    source_tag: str


@dataclass(frozen=True)
class Parsed:
    template: str
    period_end: date
    basis: str | None
    facts: list[Fact]
    raw: dict


def _date(text) -> date | None:
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None


def _unit(metric: str) -> str:
    if metric.startswith("eps"):
        return "INR/share"
    if metric.endswith("_pct"):
        return "percent"
    return "ratio" if metric == "solvency_ratio" else "INR"


def parse(content: bytes) -> Parsed:
    try:
        root = ElementTree.fromstring(content)
    except Exception as e:
        raise SourceError(f"Results file is not readable XML: {type(e).__name__}")
    periods, defined = {}, set()
    for c in root.iter(XBRLI + "context"):
        defined.add(c.get("id"))
        if any(True for tag in ("explicitMember", "typedMember") for _ in c.iter(XBRLDI + tag)):
            continue  # a breakdown (segment, expense line), not a company total
        p = c.find(XBRLI + "period")
        if p is not None:
            periods[c.get("id")] = {e.tag.replace(XBRLI, ""): _date(e.text) for e in p}

    raw: dict[str, dict[str, str]] = {}
    for e in root:
        ctx = e.get("contextRef")
        text = (e.text or "").strip()
        if ctx in CONTEXTS and (ctx in periods or ctx not in defined) and text and len(text) <= 300:
            raw.setdefault(ctx, {})[e.tag.split("}")[-1]] = text
    q = raw.get("OneD", {})
    if not q:
        raise SourceError("Results file has no current-quarter section")

    if "InterestExpended" in q or "NameOfBank" in q:
        template = "bank"
    elif any(k in q for k in ("TypeOfInsurance", "SolvencyRatio", "NetPremiumIncome", "GrossPremiumsWritten",
                              "NetPremiumWritten", "PremiumEarnedNet")):
        template = "insurer"
    else:
        template = "company"

    one = periods.get("OneD", {})
    q_start = _date(q.get("DateOfStartOfReportingPeriod")) or one.get("startDate")
    q_end = _date(q.get("DateOfEndOfReportingPeriod")) or one.get("endDate")
    if not q_end:
        raise SourceError("Results file has no period end date")
    fy_start = _date(q.get("DateOfStartOfFinancialYear"))

    facts = []
    for ctx, kind in CONTEXTS.items():
        values = raw.get(ctx, {})
        start = {"quarter": q_start, "ytd": fy_start, "instant": None}[kind]
        for metric, tags in METRICS[template].items():
            tag = next((t for t in tags if t in values), None)
            if tag is None:
                continue
            try:
                value = Decimal(values[tag].replace(",", ""))
            except InvalidOperation:
                continue
            if not value.is_finite() or (value == 0 and metric in NOT_GIVEN_IF_ZERO):
                continue
            if metric == "solvency_ratio" and value < Decimal("0.1"):
                continue  # older files round 1.97 to 0.02, which cannot be recovered
            facts.append(Fact(metric, kind, start, q_end, value, _unit(metric), tag))
    nature = q.get("NatureOfReportStandaloneConsolidated", "").lower()
    return Parsed(template, q_end, nature if nature in ("standalone", "consolidated") else None, facts, raw)
