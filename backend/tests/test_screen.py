from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app import screen as S
from app.core.timeutil import IST
from app.jobs import Context, notices as notices_job, screen as job, shareholding as holding_job
from app.models import (ExchangeNotice, FinancialFiling, IngestionRun, Instrument, Job, MarketBar, ResearchAssessment, ResearchRun, Shareholding,
                        StockScore, TradingSession)
from app.sources import SourceError
from app.sources.nse import Holding, Notice, parse_calendar, parse_shareholdings, parse_surveillance
from app.sources.shareholding import parse

ENDS = [date(y, m, d) for y in range(2023, 2027) for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))][:15]  # to Sep 2026
DAY = date(2026, 12, 28)
CR = 1e7


def report(n, scale=1.0, basis="consolidated", **more):
    """One quarter of a steadily growing, healthy company."""
    end, g = ENDS[n], scale * 1.03 ** n * CR
    q = {"RevenueFromOperations": 1000 * g, "ProfitBeforeExceptionalItemsAndTax": 200 * g, "FinanceCosts": 5 * g, "OtherIncome": 10 * g,
         "DepreciationDepletionAndAmortisationExpense": 30 * g, "ProfitLossForPeriod": 150 * g, "ProfitOrLossAttributableToOwnersOfParent": 148 * g,
         "ExceptionalItemsBeforeTax": 0}
    i = {"Equity": 3000 * g, "EquityAttributableToOwnersOfParent": 2950 * g, "Assets": 5000 * g, "CurrentAssets": 1800 * g, "CurrentLiabilities": 1000 * g,
         "BorrowingsCurrent": 100 * g, "BorrowingsNoncurrent": 200 * g, "CashAndCashEquivalents": 400 * g, "TradeReceivablesCurrent": 500 * g,
         "Inventories": 300 * g, "TradePayablesCurrent": 400 * g} if end.month in (3, 9) else {}
    y = {k: 3.8 * v for k, v in q.items()} | {"CashFlowsFromUsedInOperatingActivities": 700 * g, S.CAPEX[0]: 200 * g} if end.month == 3 else {}
    published = datetime.combine(end + timedelta(days=30), datetime.min.time(), IST) + timedelta(hours=18)
    r = S.Report(basis, end, S.known_from(published), published, q, y, i, "company", date(end.year - (end.month < 4), 4, 1),
                 "declaration of unmodified opinion" if end.month == 3 else "", None, 100 * CR)
    for k, v in more.items():
        setattr(r, k, v)
    return r


def firm(symbol="A", scale=1.0, industry="Capital Goods", price=100.0, **more):
    days = [d for n in range(1100) if (d := DAY - timedelta(days=1099 - n)).weekday() < 5]
    c = S.Company(1, symbol, symbol, industry, [report(n, scale) for n in range(15)], [(date(2026, 10, 15), date(2026, 9, 30), 50.0, 0.0, "u")], [],
                  days, [price] * len(days))
    for k, v in more.items():
        setattr(c, k, v)
    return c


def scored(companies, day=DAY):
    return S.score_day([S.Track(c, c.dates) for c in companies], day)


# ---------- the method ----------
def test_weights_add_up():
    for m in S.METHODS.values():
        assert sum(w for _, w, _ in m.values()) == 100
        assert all(sum(i.weight for i in inputs.values()) == 100 for _, _, inputs in m.values())
        assert all([x for x, _ in i.scale] == sorted(x for x, _ in i.scale) for _, _, inputs in m.values() for i in inputs.values())
    assert sum(w for _, w in S.VALUATION_PARTS.values()) == 100 and all(sum(p.values()) == 100 for p in S.PRICED_ON.values())
    assert set(S.METHODS) == set(S.MODELS) == set(S.INPUTS) == set(S.NOT_COVERED)


@pytest.mark.parametrize("x,expected", [(-5, 20), (5, 60), (12, 100), (26.5, 60), (99, 20)])
def test_scale_with_a_healthy_middle(x, expected):
    assert S.points(S.METHODS["bank"]["funding"][2]["loan_growth"].scale, x) == pytest.approx(expected)


def test_scale_directions():
    assert [S.points(S.up(0, 10), x) for x in (-1, 5, 11)] == [0, 50, 100] and [S.points(S.down(0, 10), x) for x in (-1, 5, 11)] == [100, 50, 0]


@pytest.mark.parametrize("symbol,industry,template,model", [
    ("TCS", "Information Technology", "company", "company"), ("NTPC", "Power", "company", "heavy"), ("SBIN", "Financial Services", "bank", "bank"),
    ("PFC", "Financial Services", "company", "lender"), ("BSE", "Financial Services", "company", "company"), ("BAJAJFINSV", "Financial Services", "company", None),
    ("NEWCO", "Financial Services", "company", None), ("NEWCO", "Power", None, None)])
def test_method_for_each_kind(symbol, industry, template, model):
    got, why = S.model_of(symbol, industry, template)
    assert got == model and bool(why) == (model is None)


# ---------- quality ----------
def test_healthy_company():
    q = S.quality(firm(), DAY)
    raw = {k: g.raw for k, g in q.inputs.items()}
    year = sum(1.03 ** n for n in range(11, 15))
    assert raw["roce"] == pytest.approx(100 * 205 * year / (3300 * (1.03 ** 14 + 1.03 ** 10) / 2))
    assert raw["cash_conversion"] == pytest.approx(100 * 700 / (3.8 * 225)) and raw["free_cash"] == pytest.approx(100 * 500 / 3800)
    assert q.inputs["net_debt"].note == "Net cash" and raw["current"] == pytest.approx(1.8) and raw["on_time"] == 100
    assert q.inputs["audit"].score == q.inputs["pledge"].score == 100 and q.period_end == ENDS[-1]
    assert q.score == pytest.approx(sum(S.METHODS["company"][k][1] * x for k, x in q.parts.items()) / 100) and q.score > 70


def test_only_published_figures_count():
    c = firm()
    known = c.reports[-1].known
    assert known == ENDS[-1] + timedelta(days=31)  # it came out after the close
    assert S.quality(c, known - timedelta(days=1)).period_end == ENDS[-2] and S.quality(c, known).period_end == ENDS[-1]
    early = firm()
    early.reports = [r for r in early.reports if r.known <= date(2026, 3, 2)]
    assert S.quality(c, date(2026, 3, 2)).score == S.quality(early, date(2026, 3, 2)).score


def test_gap_gives_no_score_and_says_why():
    c = firm()
    del c.reports[11]
    q = S.quality(c, DAY)
    assert q.score is None and "profitability" in q.why and q.inputs["roce"].note == S.NEED_YEAR
    assert S.weigh([(50, 80), (50, None)]) is None and S.weigh([(60, 80), (40, None)]) == 80


def test_corrected_file_replaces_the_first():
    c = firm()
    late = report(14, basis="consolidated")
    late.q = late.q | {"ProfitBeforeExceptionalItemsAndTax": 0}
    late.known = date(2026, 12, 1)
    c.reports.append(late)
    assert S.quality(c, date(2026, 11, 30)).inputs["roce"].raw > S.quality(c, DAY).inputs["roce"].raw


def test_governance():
    c = firm(holdings=[(date(2026, 10, 15), date(2026, 9, 30), 50.0, 12.5, "u")])
    c.reports[12].opinion = "statement on impact of audit qualification"
    q = S.quality(c, DAY)
    assert q.inputs["audit"].score == 0 and "Qualified" in q.inputs["audit"].note and q.inputs["pledge"].score == 50
    c.holdings = [(date(2026, 10, 15), date(2026, 9, 30), 0.0, 0.0, "u")]
    assert S.quality(c, DAY).inputs["pledge"].note == "No promoter"
    c.holdings = [(date(2025, 10, 15), date(2025, 9, 30), 50.0, 0.0, "u")]
    assert S.quality(c, DAY).inputs["pledge"].score is None


def test_losses_score_zero_not_unknown():
    c = firm()
    for r in c.reports:
        r.q["ProfitBeforeExceptionalItemsAndTax"] *= -1
    q = S.quality(c, DAY)
    assert q.inputs["cover"].score == q.inputs["profit_swing"].score == q.inputs["one_offs"].score == 0 and q.inputs["roce"].raw < 0


def test_missing_line_is_rebuilt_from_the_total():
    assert S.ordinary({"ProfitBeforeTax": 90, "ExceptionalItemsBeforeTax": -10}) == 100 and S.ordinary({}) is None


def test_large_demerger_stops_comparisons():
    c = firm(demergers=[date(2026, 4, 30)])
    q = S.quality(c, DAY)
    assert q.score is None and q.inputs["roce_change"].note == q.inputs["working_capital"].note == S.LEFT and q.inputs["profit_swing"].note == S.NEED_LONG
    assert "demerger of 30 Apr 2026" in scored([c])[0].priced.why
    assert S.quality(c, date(2026, 4, 29)).score is not None


def test_bank_and_insurer_inputs():
    def bank(n):
        q = {"ProfitLossForThePeriod": 100, "ProfitLossFromOrdinaryActivitiesBeforeTax": 130, "PercentageOfGrossNpa": 0.03 - n / 1000, "PercentageOfNpa": 0.005,
             "CET1Ratio": 0.15, "GrossNonPerformingAssets": 300, "NonPerformingAssets": 60, "ProvisionsOtherThanTaxAndContingencies": 20}
        i = {"Assets": 30000, "Advances": 20000 + 500 * n, "Deposits": 24000, "Borrowings": 3000, "Capital": 100, "ReservesAndSurplus": 2900} if ENDS[n].month in (3, 9) else {}
        return report(n, basis="standalone", template="bank", q=q, i=i, y={})
    c = firm("SBIN", industry="Financial Services", reports=[bank(n) for n in range(15)])
    q = S.quality(c, DAY)
    assert q.model == "bank" and q.score is not None and q.basis == "standalone"
    assert q.inputs["gross_npa"].raw == pytest.approx(1.6) and q.inputs["npa_change"].raw == pytest.approx(-0.4)
    assert q.inputs["provision_cover"].raw == pytest.approx(80) and q.inputs["roe"].raw == pytest.approx(100 * 400 / 3000)
    assert q.inputs["loan_growth"].raw == pytest.approx(100 * (27000 / 25000 - 1))
    # Some insurers' files divide ratios by 100, and older ones then round them away.
    for stated, expected in ((1.97, 1.97), (0.0197, 1.97), (0.02, None)):
        c = firm("SBILIFE", industry="Financial Services", reports=[report(n, basis="standalone", template="insurer", q={"SolvencyRatio": stated}, i={}, y={}) for n in range(15)])
        assert S.quality(c, DAY).inputs["solvency"].raw == (expected and pytest.approx(expected))


# ---------- valuation ----------
def test_cheaper_than_its_past_and_peers():
    dear, *others = [firm(x, price=p) for x, p in (("A", 400.0), ("B", 100.0), ("C", 150.0), ("D", 200.0))]
    cheap = others[0]
    cheap.closes[-1] = 60.0
    rows = {r.track.c.symbol: r.priced for r in scored([dear, *others])}
    assert rows["B"].parts["own"] > 95 and rows["B"].parts["peers"] == 87.5 and rows["A"].parts["peers"] == 12.5
    m = rows["B"].detail["measures"]["earnings"]
    assert 1 / m["yield"] == pytest.approx(60 / (148 * sum(1.03 ** n for n in range(11, 15)) / 100))
    assert m["peer_middle"] == pytest.approx(1 / 200 * 148 * sum(1.03 ** n for n in range(11, 15)) / 100)


def test_no_peers_shares_the_weight():
    p = scored([firm()])[0].priced
    assert "peers" not in p.parts and p.score == pytest.approx((40 * p.parts["own"] + 30 * p.parts["support"]) / 70)


def test_two_falling_years_hold_the_score_down():
    c = firm()
    for n, r in enumerate(c.reports):
        r.q["ProfitBeforeExceptionalItemsAndTax"] *= 1.25 if n < 7 else 1.0 if n < 11 else 0.6
    c.closes[-1] = 5.0
    p = scored([c])[0].priced
    assert p.capped and p.score == S.TRAP_CAP


def test_one_off_gain_does_not_make_a_stock_cheap():
    a, b = report(14), report(14)
    b.q["ExceptionalItemsBeforeTax"] = 1000 * CR
    b.q["ProfitOrLossAttributableToOwnersOfParent"] += 750 * CR
    assert S.core_profit(a) == pytest.approx(S.core_profit(b))


def test_later_prices_do_not_change_a_score():
    full = firm()
    full.closes = [100 + 30 * (n % 17) for n in range(len(full.closes))]
    n = len(full.dates) - 60
    cut = firm(dates=full.dates[:n], closes=full.closes[:n])
    day = full.dates[n - 1]
    assert scored([full], day)[0].priced.score == scored([cut], day)[0].priced.score


def test_insurers_and_holdings_have_no_valuation():
    a = scored([firm("BAJAJFINSV", industry="Financial Services")])[0]
    assert a.quality.score is a.priced.score is None and "holding" in a.priced.why


# ---------- results and checks ----------
@pytest.mark.parametrize("q,v,levels,expected", [(70, 55, [], "meets"), (69.96, 55, [], "meets"), (69.9, 55, [], "below"), (80, None, [], "none"),
                                                 (80, 60, ["check"], "check"), (80, 60, ["check", "hold"], "hold"), (50, 60, ["hold"], "below")])
def test_result(q, v, levels, expected):
    assert S.result(q, v, [{"level": x} for x in levels]) == expected


def test_sessions_until():
    friday = date(2027, 1, 8)
    assert S.sessions_until(friday, date(2027, 1, 12), set()) == 2 and S.sessions_until(friday, date(2027, 1, 12), {date(2027, 1, 11)}) == 1


# ---------- feeds ----------
def holding_file(new: bool, pledged: str | None, flag: str, held="0.60") -> bytes:
    tag, any_ = ("EncumberedShareUnderPledgedAsPercentageOfTotalNumberOfShares", "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged") if new else \
        ("PledgedOrEncumberedSharesHeldAsPercentageOfTotalNumberOfShares", "WhetherAnySharesHeldByPromotersArePledgeOrOtherwiseEncumbered")
    ctx = "".join(f'<xbrli:context id="{k}"><xbrli:scenario><xbrldi:explicitMember dimension="d">in:{m}</xbrldi:explicitMember></xbrli:scenario></xbrli:context>'
                  for k, m in (("P", "ShareholdingOfPromoterAndPromoterGroupMember"), ("F", "InstitutionsForeignMember")))
    return (f'<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:a="x">{ctx}'
            f'<a:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="P">{held}</a:ShareholdingAsAPercentageOfTotalNumberOfShares>'
            f'<a:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="F">{"0.2" if new else "20"}</a:ShareholdingAsAPercentageOfTotalNumberOfShares>'
            + (f'<a:{tag} contextRef="P">{pledged}</a:{tag}>' if pledged else "") + f'<a:{any_} contextRef="M">{flag}</a:{any_}></xbrli:xbrl>').encode()


@pytest.mark.parametrize("content,expected", [
    (holding_file(True, "0.1225", "true"), 12.25), (holding_file(False, "12.25", "true", "60"), 12.25),
    (holding_file(True, None, "false"), 0), (holding_file(True, None, "true"), None)])
def test_shareholding_file(content, expected):
    got = parse(content, Decimal(60))
    assert got.foreign_pct == 20 and (got.pledged_pct is None if expected is None else float(got.pledged_pct) == expected)


def test_shareholding_file_that_disagrees_is_refused():
    with pytest.raises(SourceError, match="listing"):
        parse(holding_file(True, None, "false"), Decimal(40))


def test_exchange_lists():
    meets = [{"symbol": "TCS", "purpose": "Financial Results/Dividend", "date": "12-Jan-2027"}, {"symbol": "X", "purpose": "Fund Raising", "date": "12-Jan-2027"}]
    assert parse_calendar(meets) == [Notice("TCS", "results", date(2027, 1, 12), "Results due")]
    assert parse_surveillance([{"symbol": "X", "survDesc": "Stage I", "gsmTime": "28-Dec-2026 08:05:02"}], "gsmTime")[0].on_date == DAY
    with pytest.raises(SourceError):
        parse_surveillance([{"symbol": "X"}], "gsmTime")
    row = {"symbol": "TCS", "date": "30-SEP-2026", "broadcastDate": "12-OCT-2026 18:48:24", "revisedStatus": "Revised", "pr_and_prgrp": "71.77", "xbrl": "https://x/a.xml"}
    assert parse_shareholdings([row], "TCS")[0].is_revision
    with pytest.raises(SourceError):
        parse_shareholdings([row], "INFY")


class FakeNse:
    def notices(self):
        return [([Notice("INFY", "results", date(2026, 12, 30), "Results due"), Notice("OTHER", "results", date(2026, 12, 30), "Results due")], "u1", b"1"),
                ([Notice("RELIANCE", "surveillance", DAY, "Stage I")], "u2", b"2"), ([], "u3", b"3")]

    def shareholdings(self, symbol):
        at = lambda y: datetime(y, 10, 12, 18, tzinfo=IST)
        return [Holding(date(2026, 9, 30), at(2026), False, Decimal(60), f"https://x/{symbol}.xml"), Holding(date(2022, 9, 30), at(2022), False, Decimal(60), f"https://x/{symbol}0.xml")]

    def document(self, url):
        return b"broken" if "INFY" in url else holding_file(True, "0.1", "true")


def test_feeds_and_daily_scores(db, stocks, monkeypatch):
    clock = [datetime(2026, 12, 28, 18, tzinfo=IST)]
    monkeypatch.setattr(job, "now_utc", lambda: clock[0])
    for run in (lambda: notices_job.run(Context(), FakeNse()), lambda: holding_job.run(Context(), FakeNse())):
        run(), run()  # twice: nothing is doubled
    with db() as s:
        assert len(s.scalars(select(ExchangeNotice)).all()) == 2 and {j.name for j in s.scalars(select(Job))} == {"screen", "wide"}
        files = {i: st for i, st in s.execute(select(Instrument.symbol, Shareholding.status).join(Shareholding))}
        assert files == {"RELIANCE": "parsed", "INFY": "failed", "HDFCBANK": "parsed"}
        run = IngestionRun(name="notices", status="succeeded", started_at=clock[0] - timedelta(hours=9))
        s.add(run)
        s.execute(text("update exchange_notice set last_seen_at = :t"), {"t": clock[0] - timedelta(hours=8)})
        s.execute(text("update instrument set in_500 = true where kind = 'stock'"))
        ids = dict(s.execute(select(Instrument.symbol, Instrument.id).where(Instrument.kind == "stock")).all())
        days = firm().dates
        s.execute(TradingSession.__table__.insert(), [{"session_date": d} for d in days])
        for symbol in ("INFY", "RELIANCE"):
            s.execute(MarketBar.__table__.insert(), [dict(instrument_id=ids[symbol], interval="day", ts=datetime.combine(d, datetime.min.time(), IST), session_date=d,
                                                          open=100, high=100, low=100, close=100, volume=10_000_000, source="kite") for d in days])
            for n in range(15):
                r = report(n)
                capital = {"PaidUpValueOfEquityShareCapital": 100 * CR, "FaceValueOfEquityShareCapital": 1, "DateOfStartOfFinancialYear": r.year_start.isoformat(), S.OPINION: r.opinion}
                s.add(FinancialFiling(instrument_id=ids[symbol], feed="t", source_key=f"{symbol}{n}", period_end=r.end, basis=r.basis, published_at=r.published, status="parsed",
                                      template="company", raw_facts={"OneD": {k: str(v) for k, v in (r.q | capital).items()}, "FourD": {k: str(v) for k, v in r.y.items()},
                                                                     "OneI": {k: str(v) for k, v in r.i.items()}}))
        study = ResearchRun(run_date=DAY, content_hash="h", file_name="f")
        s.add(study)
        s.flush()
        for impact, words in (("negative", "The auditor has resigned."), ("positive", "A new order.")):
            s.add(ResearchAssessment(run_id=study.id, kind="filing", instrument_id=ids["RELIANCE"], source_url="https://x/f", review_status="pending", needs_review=False,
                                     payload={"impact": impact, "materiality": "high", "published_at": "2026-12-20T10:00:00+05:30", "reported_facts": [words]}))
    job.run(Context())
    job.run_wide(Context())
    with db() as s:
        page = S.overview(s)
        rows = {r["symbol"]: r for r in page["rows"]}
        assert page["date"] == DAY and len(rows) == 3 and rows["HDFCBANK"]["result"] == "none"
        assert [(c["level"], c["kind"]) for c in rows["INFY"]["checks"]] == [("hold", "results")] and "2 sessions" in rows["INFY"]["checks"][0]["text"]
        assert [(c["level"], c["text"]) for c in rows["RELIANCE"]["checks"]] == [("hold", "On an exchange surveillance list: Stage I"), ("check", "The auditor has resigned.")]
        got, shown = S.one(s, ids["RELIANCE"]), lambda: s.scalar(select(StockScore.published_quality).where(StockScore.session_date == DAY, StockScore.instrument_id == ids["RELIANCE"]))
        assert got["quality"] == shown() == rows["RELIANCE"]["quality"] and rows["RELIANCE"]["large"] and got["before"]["date"] == days[-64]
        d = got["detail"]
        assert float(got["quality"]) == pytest.approx(sum(p["score"] * p["weight"] for p in d["quality"]) / 100, abs=0.1)
        assert d["facts"]["pledged_pct"] == 10 and d["facts"]["traded"] == 1e9
        assert S.one(s, ids["INFY"])["detail"]["facts"]["results_on"] == "2026-12-30"
        assert s.scalar(select(StockScore.detail).where(StockScore.session_date == days[-2], StockScore.instrument_id == ids["INFY"])) is None
    job.run(again := Context())
    assert again.details["changed"] == 3  # only the latest session is written again
    # A correction after the next session opened: the score moves, what was shown stays.
    first, clock[0] = float(got["quality"]), clock[0] + timedelta(days=1)
    with db() as s:
        f = s.scalar(select(FinancialFiling).where(FinancialFiling.source_key == "RELIANCE14"))
        f.raw_facts = f.raw_facts | {"OneI": f.raw_facts["OneI"] | {"BorrowingsNoncurrent": str(9000 * CR)}}
    job.run(Context())
    job.run_wide(Context())
    with db() as s:
        assert float(S.one(s, ids["RELIANCE"])["quality"]) < first == float(shown())


def test_screen_api(db, stocks):
    from fastapi.testclient import TestClient
    from app.main import app
    web = TestClient(app)
    empty = web.get("/api/v1/screen").json()
    assert empty["date"] is None and empty["rows"] == [] and len(empty["methods"]) == 5
    assert web.get("/api/v1/instruments/INFY/screen").json() == {"date": None}
    assert web.get("/api/v1/instruments/NOPE/screen").status_code == 404
