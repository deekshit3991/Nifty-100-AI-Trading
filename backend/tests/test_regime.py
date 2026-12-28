from datetime import date, datetime, timedelta
from math import sin

import pytest
from sqlalchemy import select

from app import regime as R
from app.core.timeutil import IST
from app.jobs import Context, regime as job
from app.models import (Instrument, MacroObservation, MacroSeries, MarketBar, PriceFlag, RegimeScore, TradingHoliday,
                        TradingSession)

DAYS = [d for n in range(500) if (d := date(2023, 1, 2) + timedelta(days=n)).weekday() < 5]
INDICES = ["NIFTY 50", "NIFTY 100", "INDIA VIX", *sorted(set(R.SECTORS.values()))]
CODES = ["SP500", "US10Y", "USDINR", "BRENT", "VIX_US"]


def wave(k, drift=0.0005):
    return [100 * (1 + drift) ** n * (1 + 0.03 * sin(n / 7 + k)) for n in range(len(DAYS))]


def market(days=len(DAYS), stocks=10):
    """A made-up market, cut off after `days` sessions."""
    cut = DAYS[:days]
    series = lambda k: R.Series(list(cut), wave(k)[:days])
    macro = {c: R.Series(list(cut), wave(k)[:days], [R.usable_from(c, d) for d in cut], 14) for k, c in enumerate(CODES)}
    names = [f"S{n}" for n in range(stocks)]
    return R.Market(list(cut), {n: series(k) for k, n in enumerate(INDICES)}, macro, {n: series(k) for k, n in enumerate(names)},
                    {n: list(R.SECTORS)[k % len(R.SECTORS)] for k, n in enumerate(names)}, {})


def test_method_weights_add_up():
    assert sum(w for _, w, _ in R.METHOD.values()) == 100
    assert all(sum(i[1] for i in inputs.values()) == 100 for _, _, inputs in R.METHOD.values())


def test_score_is_the_weighted_sum_and_label_matches():
    r = R.score_day(market(), DAYS[-1])
    total = sum(R.METHOD[k][1] * c["score"] / 100 for k, c in r["components"].items())
    assert r["score"] == pytest.approx(total, abs=0.02) and r["regime"] == R.regime_of(r["score"])
    for key, c in r["components"].items():
        assert not c["missing"] and set(c["inputs"]) == set(R.METHOD[key][2])
        assert all(0 <= i["score"] <= 100 for i in c["inputs"].values())


@pytest.mark.parametrize("score,label", [(None, "UNKNOWN"), (65, "GREEN"), (64.99, "AMBER"), (45, "AMBER"), (44.99, "RED")])
def test_labels(score, label):
    assert R.regime_of(score) == label


def test_no_look_ahead():
    """Later data must not change an earlier score."""
    day = DAYS[319]
    assert R.score_day(market(), day) == R.score_day(market(320), day)


def test_trend_scale():
    c = wave(0, 0)
    flat = R.trend(c[:-1] + [R.mean_last(c, 200)])
    assert R.trend(c[:R.WINDOW]) is None and flat["above200"][1] == pytest.approx(50, abs=2)
    up, down = (R.trend(c[:-1] + [c[-1] * k]) for k in (1.1, 0.9))
    assert all(down[k][1] < up[k][1] for k in up)
    assert R.trend([100.0] * 300) is None  # a frozen series is not a calm market


def test_percentile_and_calm():
    assert R.percentile([1, 2, 3, 4]) == 87.5 and R.percentile([5, 5]) == 50
    assert R.calm([1, 2, 3, 4], DAYS[0])[1] == 12.5


@pytest.mark.parametrize("damage,component", [
    (lambda m: m.indices.pop("INDIA VIX"), "volatility"),
    (lambda m: m.indices["NIFTY 50"].dates.pop() and m.indices["NIFTY 50"].values.pop(), "trend"),
    (lambda m: m.indices.pop("NIFTY REALTY"), "sectors"),
    (lambda m: m.macro.pop("BRENT"), "global"),
    (lambda m: setattr(m.macro["SP500"], "max_age", 0), "global"),
    (lambda m: [m.stocks[k].dates.pop() and m.stocks[k].values.pop() for k in ("S0", "S1")], "breadth")])
def test_any_gap_makes_it_unknown(damage, component):
    m = market()
    damage(m)
    r = R.score_day(m, DAYS[-1])
    assert (r["score"], r["regime"]) == (None, "UNKNOWN")
    assert r["components"][component]["score"] is None and r["components"][component]["missing"]


def test_one_missing_stock_in_ten_is_accepted():
    m = market()
    m.stocks["S0"].dates.pop(), m.stocks["S0"].values.pop()
    assert R.score_day(m, DAYS[-1])["regime"] != "UNKNOWN"


def test_demerger_day_is_not_a_price_move():
    m = market()
    m.stocks["S0"].values[-10:] = [v * 0.6 for v in m.stocks["S0"].values[-10:]]
    m.breaks = {"S0": {DAYS[-10]}}
    own = R.stock_moves(m, DAYS[-1])[0]["S0"]
    assert "share20" not in own and "share50" not in own and "share_up5" in own and "seen" in own
    # The first bar in the window may be the demerger day itself: every price after it is comparable.
    m.breaks = {"S0": {DAYS[-20]}}
    assert "share20" in R.stock_moves(m, DAYS[-1])[0]["S0"]


def test_explanation_agrees_with_the_score():
    m, day = market(), DAYS[-1]
    parts, why = R.score_day(m, day)["components"], R.explain(m, day)
    raw = lambda part, key: parts[part]["inputs"][key]["raw"]
    part = lambda flags: 100 * sum(flags) / len(flags)
    sectors, stocks = why["sectors"]["rows"], why["breadth"]["rows"]
    assert set(R.SECTOR_NAMES) == set(R.SECTORS.values()) == {r["symbol"] for r in sectors}
    assert part([r["above20"] > 0 for r in sectors]) == pytest.approx(raw("sectors", "sector_share"), abs=1e-3)
    assert sum(r["relative"] for r in sectors) / len(sectors) == pytest.approx(raw("sectors", "sector_strength"), abs=1e-3)
    assert part([x["above20"] > 0 for r in sectors if r["leader"] for x in r["members"]]) == pytest.approx(raw("sectors", "leaders"), abs=1e-3)
    assert part([r["above50"] > 0 for r in stocks]) == pytest.approx(raw("breadth", "share50"), abs=1e-3)
    assert part([r["move5"] > 0 for r in stocks]) == pytest.approx(raw("breadth", "share_up5"), abs=1e-3)
    assert why["volatility"]["rows"][0]["change"] == pytest.approx(raw("volatility", "vix_change"), abs=1e-3)
    assert why["global"]["rows"][1]["change"] == pytest.approx(raw("global", "us10y"), abs=1e-3)
    assert all(v["summary"] for v in why.values())


def test_explanation_survives_missing_data():
    m = market()
    m.indices, m.macro = {}, {}
    why = R.explain(m, DAYS[-1])
    assert all(v["summary"] for v in why.values()) and why["sectors"]["rows"] == []


@pytest.mark.parametrize("code,seen,usable", [
    ("SP500", date(2026, 12, 23), date(2026, 12, 24)), ("SP500", date(2026, 12, 24), date(2026, 12, 25)),
    ("SP500", date(2026, 12, 25), date(2026, 12, 28)), ("US10Y", date(2026, 12, 24), date(2026, 12, 28)),
    ("USDINR", date(2026, 12, 18), date(2026, 12, 23)), ("USDINR", date(2026, 12, 14), date(2026, 12, 23)),
    ("BRENT", date(2026, 12, 22), date(2026, 12, 25)), ("BRENT", date(2026, 12, 23), date(2027, 1, 1))])
def test_macro_waits_for_publication(code, seen, usable):
    assert R.usable_from(code, seen) == usable


def test_expected_session():
    closed = {date(2026, 12, 25)}
    at = lambda *a: R.expected_session(datetime(*a, tzinfo=IST), closed)
    assert at(2026, 12, 28, 16, 59) == date(2026, 12, 24) and at(2026, 12, 28, 17, 0) == date(2026, 12, 28)
    assert R.next_open(date(2026, 12, 24), closed) == datetime(2026, 12, 28, 9, 15, tzinfo=IST)


def test_job_keeps_the_published_score(db, stocks, monkeypatch):
    evening = datetime.combine(DAYS[-1], datetime.min.time(), IST) + timedelta(hours=18)
    clock = [evening]
    monkeypatch.setattr(job, "now_utc", lambda: clock[0])
    with db() as s:
        for n in INDICES:
            if not s.scalar(select(Instrument.id).where(Instrument.symbol == n)):
                s.add(Instrument(kind="index", symbol=n, name=n))
        s.flush()
        s.add_all(TradingSession(session_date=d, bars_15m=25) for d in DAYS)
        s.add(TradingHoliday(holiday_date=date(2020, 1, 1), description="x"))
        s.add_all(Instrument(kind="stock", symbol=f"S{n}", name="x", industry=k) for n, k in enumerate(R.SECTORS))
        s.flush()
        names = INDICES + [c.symbol for c in stocks] + [f"S{n}" for n in range(len(R.SECTORS))]
        ids = dict(s.execute(select(Instrument.symbol, Instrument.id)).all())
        s.execute(MarketBar.__table__.insert(), [dict(
            instrument_id=ids[n], interval="day", ts=datetime.combine(d, datetime.min.time(), IST), session_date=d, open=v, high=v,
            low=v, close=v, volume=1, source="kite") for k, n in enumerate(names) for d, v in zip(DAYS, wave(k))])
        codes = set(s.scalars(select(MacroSeries.code).where(MacroSeries.source == "fred")))
        assert codes == set(CODES)
        s.execute(MacroObservation.__table__.insert(), [dict(series_code=c, observation_date=d, value=v, source_url="x")
                                                        for k, c in enumerate(CODES) for d, v in zip(DAYS, wave(k))])
    job.run(Context())
    with db() as s:
        rows = s.scalars(select(RegimeScore).order_by(RegimeScore.session_date)).all()
        assert len(rows) == len(DAYS) - R.WARMUP + 1 and all(r.score is not None for r in rows)
        assert [r.published_at is not None for r in rows[-2:]] == [False, True]
        first = rows[-1].published_score
        assert first == rows[-1].score
        page = R.market(s, None, evening)
        assert page["current"] and page["day"]["date"] == DAYS[-1] and page["previous"]["date"] == DAYS[-2]
        assert len(page["day"]["components"]) == 5 and sum(r["sessions"] for r in page["record"]) == len(rows) - 20
        assert not R.market(s, None, evening + timedelta(days=5))["current"]
        assert R.market(s, date(2020, 1, 1), evening)["day"] is None
    # The official close arrives overnight and moves the score. What was shown stays.
    clock[0] = evening + timedelta(days=4)
    with db() as s:
        b = s.scalar(select(MarketBar).where(MarketBar.instrument_id == ids["INDIA VIX"], MarketBar.session_date == DAYS[-1]))
        b.close *= 2
    ctx = Context()
    job.run(ctx)
    with db() as s:
        last = s.get(RegimeScore, (DAYS[-1], R.VERSION))
        assert ctx.details["changed"] == 1 and last.published_score == first and last.score < first
