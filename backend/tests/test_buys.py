"""The buy list: the rules at 15:00, the order, the argument, the live run and the purchases with pretend money."""
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select, text

from app import buy_page as P
from app import buys as B
from app import support as S
from app.core.timeutil import IST
from app.jobs import buys as J
from app.models import BuyDay, BuyIdea, BuyOrder, Instrument, MarketBar

from test_support import DAYS, NEW, SLOTS, TOUCH, VISIT, chart, index_chart

K, FLAT = NEW + 5, (102, 102, 102, 102)
NONE = B.News({}, [], None, None)


def stock(days=None, candles=None, quality=80.0, value=60.0, until=NEW + 40, volume=1_000_000, **k):
    c = chart(VISIT | (days or {}), {K: TOUCH | (candles or {})}, until=until, **k)
    c.s.v = [volume] * until
    c.quality, c.scores = {DAYS[K - 1]: quality}, {DAYS[K - 1]: value}
    return c


def test_decided_at_three_and_bought_at_a_quarter_past():
    c = stock()
    [p] = B.scan(c)
    assert (p.k, p.price, p.quality, p.value, p.traded, p.ups) == (K, 102, 80, 60, 1.1e8, 6) and c.bars[p.buy][0] == datetime.combine(DAYS[K], time(15, 15)) and B.lacking(p) is None
    [(_, t)] = B.play(c, [p], B.RULES)
    assert t.n == p.buy and (t.stop, t.target) == (pytest.approx(91.8), pytest.approx(112.2))
    late = {n: FLAT for n in range(23)} | {2: (102, 102, 101.8, 102)}
    assert not B.scan(stock(candles=late | {22: (101.3, 101.4, 100.8, 101.2), 23: (101.2, 102, 101.2, 101.9), 24: FLAT}))  # the green candle ends at 15:15
    assert B.scan(stock(candles=late | {21: (101.3, 101.4, 100.8, 101.2), 22: (101.2, 102, 101.2, 101.9)}))  # ends at 15:00, just in time
    assert not B.scan(stock(candles={22: (102, 104, 102, 103.5)})) and not B.scan(stock(candles={22: (102, 102, 99, 99.5)}))  # by 15:00 it had run away, or fallen through


def test_what_keeps_a_company_off_the_list():
    lack = lambda **k: B.lacking(B.scan(stock(**k))[0])
    assert "quality score was 69.9" in lack(quality=69.9) and lack(quality=69.96) is None and "no quality" in lack(quality=None) and "valuation score was 54.0" in lack(value=54.0)
    assert "crore" in lack(volume=100_000) and "same day" in lack(releases=[(datetime.combine(DAYS[K], time(17)), None)])
    [p] = B.scan(stock(quality=10.0, value=None))
    assert B.lacking(p, None, None) is None and "sector index" in B.lacking(p, None, None, index=True)
    c = stock()
    c.sector = index_chart()
    [p] = B.scan(c)
    assert p.index and B.lacking(p, index=True) is None and B.points(p)["sector"] == 100


def test_at_three_it_sees_what_the_evening_shows():
    """The live list is built from the charts of the evening before and today's candles."""
    full, eve = stock(until=K + 1), stock(until=K + 1)
    full.sector = index_chart(until=K + 1)
    today = [(*b[:5], 40_000) for b in full.bars if b[5] == K and b[0].time() < B.DECIDE]
    x = eve.s
    for f in ("dates", "o", "h", "l", "c", "v"):
        setattr(x, f, getattr(x, f)[:-1])
    before = S.Chart(x.prepare(), [b for b in eve.bars if b[5] < K], [], {}, eve.scores, index_chart(until=K), eve.quality)
    before.sector = B.with_today(before.sector, DAYS[K], [(datetime.combine(DAYS[K], t), 102, 102, 102, 102, 0) for t in SLOTS[:23]])
    [a], [b] = B.scan(full, DAYS[K]), B.scan(B.with_today(before, DAYS[K], today), DAYS[K])
    same = lambda p: (p.k, p.price, p.quality, p.value, p.traded, p.signal.level, p.signal.other, p.signal.touch, p.signal.sign, p.index, p.below, p.blocked)
    assert same(a) == same(b) and a.buy and b.buy is None


def test_what_comes_after_three_changes_nothing():
    a, b = stock(), stock(candles={23: (102, 109, 90, 95), 24: (95, 96, 80, 81)}, days={k: (50, 60, 40, 55) for k in range(K + 1, NEW + 40)})
    [p], [q] = B.scan(a), [p for p in B.scan(b) if p.k == K]
    assert (p.price, p.signal.level, p.traded, B.conviction(p)) == (q.price, q.signal.level, q.traded, B.conviction(q))


def test_the_order_of_the_list():
    [p] = B.scan(stock())
    assert B.points(p) == {"quality": 80, "valuation": 60, "support": 60, "sector": 0} and B.conviction(p) == pytest.approx(.35 * 140 + .15 * 60) and sum(B.WEIGHTS.values()) == pytest.approx(1)
    p.below = .06
    assert B.points(p)["sector"] == 50
    c = stock()
    c.sector = index_chart(low=102, close=102.5)
    c.sector.s.h[K - 20] = 120
    [p] = B.scan(c)
    assert p.index is None and p.below == pytest.approx(1 - 102 / 120)


def item(impact="positive", importance="high", fact="Won an order"):
    return {"impact": impact, "importance": importance, "fact": fact, "meaning": "More sales.", "on": "2026-12-20", "url": "https://x"}


def test_research_moves_a_company_only_so_far():
    run = {"date": date(2026, 12, 29), "summary": "", "macro": ""}
    news = lambda items, themes=(): B.News({1: items}, list(themes), run, None)
    assert B.moved(news([item(), item("negative", "medium"), item("neutral"), item(importance="low")]), 1, "X")[0] == 5
    assert B.moved(news([item()] * 4), 1, "X")[0] == 15 and B.moved(news([item("negative")] * 4), 1, "X")[0] == -15 and B.moved(news([item()]), 2, "Y") == (0, [])
    theme = {"theme": "Oil", "outlook": "headwind", "symbols": ["X"], "why_it_matters": "Costs rise."}
    assert B.moved(news([], [theme, theme | {"outlook": "mixed"}, theme | {"symbols": ["Y"]}]), 1, "X")[0] == -3


DETAIL = {"quality": [{"key": "returns", "name": "Returns", "score": 91, "inputs": [{"name": "Return on equity", "raw": 24.2, "unit": "%", "peer": 13.5, "score": 88}]}, {"key": "debt", "name": "Debt", "score": 41, "inputs": []}],
          "valuation": {"group": "Chemicals", "measures": [{"name": "Price to earnings, last 12 months", "now": 18.2, "own_middle": 24.0, "peer_middle": 31.0}], "growth": {"raw": -4.0},
                        "parts": [{"key": "peers", "score": 22}]}, "checks": [{"kind": "audit", "text": "The auditor changed", "url": None}]}


def test_the_argument_has_both_sides():
    c = stock()
    [p] = B.scan(c)
    news = B.News({1: [item()]}, [], None, {"date": DAYS[K], "score": 31.0, "regime": "RED"})
    good, bad = B.argue(c, p, DETAIL, news, B.moved(news, 1, "X"), DAYS[K + 4])
    text_of = lambda got: " ".join(x["text"] for x in got)
    assert "quality score 80 of 100, strongest in returns (91). Return on equity: 24%, against 14% for its peers." in text_of(good)
    assert "Price to earnings is 18.2, against 24 usually and 31 for its peers." in text_of(good) and "₹100.00 to ₹101.00" in text_of(good) and "Won an order" in text_of(good)
    for part in ("Weak in debt (41)", "Dearer than most of its peers (Chemicals)", "fell 4.0%", "The auditor changed", "Results are due on", "Market score 31 of 100, Red", "closes below ₹100"):
        assert part in text_of(bad)
    assert B.thesis(p, DETAIL) == "A good company that trades 24% below its usual price to earnings and has just turned up from a price level that held 3 times before."
    assert "attractive for its record" in B.thesis(p, None) and "₹120.10 to ₹120.90" == B.zone(replace(p.signal.level, low=120.1, high=120.9))
    assert B.argue(c, p, None, NONE, (0, []))[0]  # nothing known beyond the scores


def test_sector_indices():
    assert B.index_of("CUB", "Financial Services") == "NIFTY PVT BANK" and B.index_of("SBIN", "Financial Services") == "NIFTY PSU BANK" and B.index_of("NOBODY", "No such industry") == S.FALLBACK


def test_when_a_price_is_already_fixed():
    at = lambda h, m, d=30: datetime(2026, 12, d, h, m, tzinfo=IST)  # the 30th is a Wednesday
    assert not P.candle_since(at(15, 5), at(15, 14)) and P.candle_since(at(15, 5), at(15, 15))
    assert not P.candle_since(at(20, 0), at(23, 0)) and P.candle_since(at(20, 0), at(9, 15, 31))
    friday = datetime(2027, 1, 1, 15, 20, tzinfo=IST)
    assert not P.candle_since(friday, friday + timedelta(days=2)) and P.candle_since(friday, datetime(2027, 1, 4, 9, 15, tzinfo=IST))


# ---------- in the database ----------
TODAY = date(2026, 12, 30)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The page decides by the time of day."""
    monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY, time(15, 5), IST))


@pytest.fixture
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app
    return TestClient(app)


def quarter(s, i, day, t, o, h, l, c):
    s.add(MarketBar(instrument_id=i, interval="15minute", ts=datetime.combine(day, t, IST), session_date=day, open=o, high=h, low=l, close=c, volume=1000, source="kite"))


@pytest.fixture
def idea(db, stocks):
    """One entry of today's list, and the function that carries out what was asked."""
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "RELIANCE"))
        s.add(BuyDay(session_date=TODAY, version=B.VERSION, live=True, decided_at=datetime.combine(TODAY, time(15, 1), IST), companies=1, background={"market": None, "research": None, "themes": []}, near=[]))
        x = BuyIdea(version=B.VERSION, instrument_id=i, session_date=TODAY, live=True, given_at=datetime.combine(TODAY, time(15, 1), IST), price=100, stop=90, target=110, quality=80, valuation=60, base=62, research=0, conviction=62,
                    index_ok=False, reasons={"for": [], "against": []}, facts={"points": {}, "levels": [], "index": None, "traded": 1e8})
        s.add(x)
        s.flush()
        return NS(id=x.id, stock=i)


def approved(s, idea, quantity=100, t=time(15, 5)):
    o = P.approve(s, idea.id, quantity)
    o.approved_at = datetime.combine(TODAY, t, IST)
    s.flush()
    return o


def test_a_purchase_takes_the_next_price_and_is_followed(db, idea):
    with db() as s:
        o = approved(s, idea)
        quarter(s, idea.stock, TODAY, time(15, 0), 99, 99, 99, 99)
        P.follow_order(s, o)
        assert o.status == "waiting" and o.entry is None
        quarter(s, idea.stock, TODAY, time(15, 15), 100, 101, 99, 100.5)
        s.flush()
        P.follow_order(s, o)
        assert (o.status, float(o.entry), round(o.stop, 2), round(o.target, 2), float(o.last_price)) == ("held", 100, 90, 110, 100.5) and o.touched is None and o.profit < 50
        after = TODAY + timedelta(days=1)
        quarter(s, idea.stock, after, time(9, 15), 100, 111, 99, 108)
        s.flush()
        P.follow_order(s, o)
        assert (o.status, o.touched, o.touched_on) == ("held", "target", after)  # the owner decides, nothing is sold
        P.sell(s, o.id)
        o.sell_asked_at = datetime.combine(after, time(9, 20), IST)
        quarter(s, idea.stock, after, time(9, 30), 107, 107, 80, 85)
        s.flush()
        P.follow_order(s, o)
        assert (o.status, float(o.exit), o.touched) == ("sold", 107, "target")  # what comes after the sale does not count
        assert float(o.profit) == pytest.approx(700 - float(o.costs), abs=.02) and 20 < o.costs < 80
        with pytest.raises(P.Refused):
            P.sell(s, o.id)


def test_an_approval_can_be_refused_or_taken_back(db, idea, monkeypatch):
    with db() as s:
        for quantity in (0, 20_000):
            with pytest.raises(P.Refused, match="at most"):
                P.approve(s, idea.id, quantity)
        o = approved(s, idea)
        with pytest.raises(P.Refused, match="already hold"):
            P.approve(s, idea.id, 1)
        monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY, time(15, 15), IST))
        with pytest.raises(P.Refused, match="already fixed"):
            P.undo(s, o.id)
        monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY, time(15, 14), IST))
        assert P.undo(s, o.id).status == "cancelled"
        s.flush()
        assert P.approve(s, idea.id, 1).status == "waiting"
        s.scalar(select(BuyOrder).where(BuyOrder.status == "waiting")).status = "cancelled"
        s.flush()
        monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY + timedelta(days=1), time(9, 14), IST))
        assert P.current(s, idea.id)  # tonight the list can still be used; it would be bought at the next open
        monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY + timedelta(days=1), time(9, 15), IST))
        with pytest.raises(P.Refused, match="out of date"):
            P.approve(s, idea.id, 1)
        monkeypatch.setattr(P, "now_ist", lambda: datetime.combine(TODAY, time(15, 5), IST))
        s.add(BuyDay(session_date=TODAY + timedelta(days=1), version=B.VERSION, live=True, decided_at=datetime.combine(TODAY, time(15, 1), IST), companies=0, background={}, near=[]))
        s.flush()
        with pytest.raises(P.Refused, match="out of date"):
            P.approve(s, idea.id, 1)


def test_skipping(client, db, idea):
    head = {"X-App": "nifty100"}
    post = lambda path: client.post(f"/api/v1/buys/{path}", headers=head, json={"quantity": 10} if "approve" in path else None).status_code
    first = lambda: client.get("/api/v1/buys").json()["groups"][0]["ideas"][0]
    left = lambda: client.get("/api/v1/pulse").json()["list"]["left"]
    assert first()["skipped_at"] is None and left() == 1
    assert post(f"{idea.id}/skip") == 200 and first()["skipped_at"] and left() == 0
    assert post(f"{idea.id}/unskip") == 200 and first()["skipped_at"] is None and left() == 1
    assert post(f"{idea.id}/skip") == 200 and post(f"{idea.id}/approve") == 201  # a changed mind
    x = first()
    assert x["skipped_at"] is None and x["held"] == "waiting" and x["approved"] and left() == 0 and post(f"{idea.id}/skip") == 409 and post("999/skip") == 409


def test_a_split_restates_the_number_of_shares(db, idea):
    with db() as s:
        o = approved(s, idea, 50)
        quarter(s, idea.stock, TODAY, time(15, 15), 100, 100, 100, 100)
        s.flush()
        P.follow_order(s, o)
        s.execute(text("update market_bar set open = 50, high = 50, low = 50, close = 50"))
        P.follow_order(s, o)
        assert (o.quantity, float(o.entry), float(o.stop)) == (100, 50, 45) and o.touched is None


def test_the_page(client, db, idea):
    head = {"X-App": "nifty100"}
    d = client.get("/api/v1/buys").json()
    assert d["day"]["live"] and [(g["industry"], [x["symbol"] for x in g["ideas"]]) for g in d["groups"]] == [("Oil", ["RELIANCE"])] and d["groups"][0]["ideas"][0]["quantity"] == 1000 and d["orders"] == []
    assert client.post(f"/api/v1/buys/{idea.id}/approve", json={"quantity": 10}).status_code == 403  # another site cannot press the button
    assert client.post(f"/api/v1/buys/{idea.id}/approve", json={"quantity": 0}, headers=head).status_code in (409, 422)
    o = client.post(f"/api/v1/buys/{idea.id}/approve", json={"quantity": 10}, headers=head)
    assert o.status_code == 201 and client.post(f"/api/v1/buys/{idea.id}/approve", json={"quantity": 10}, headers=head).status_code == 409
    d = client.get("/api/v1/buys").json()
    assert d["orders"][0]["status"] == "waiting" and d["groups"][0]["ideas"][0]["held"] == "waiting" and d["mine"]["open"] == 1
    assert client.post(f"/api/v1/buys/orders/{d['orders'][0]['id']}/sell", headers=head).status_code == 409 and client.get("/api/v1/buys/999/charts").status_code == 404


def test_grouped_by_industry_with_the_highest_first():
    x = lambda symbol, industry, conviction: {"symbol": symbol, "industry": industry, "conviction": conviction}
    got = P.grouped([x("A", "Oil", 60), x("B", "Banks", 70), x("C", "Oil", 65), x("D", "Banks", 50)])
    assert [(g["industry"], [v["symbol"] for v in g["ideas"]]) for g in got] == [("Banks", ["B", "D"]), ("Oil", ["C", "A"])]


class Ctx:
    run_id = None

    def __init__(self):
        self.details, self.said = {}, []

    def step(self, what, *_):
        self.said.append(what)


@pytest.mark.parametrize("now, says", [(datetime(2026, 12, 29, 15, 1), "live from"), (datetime(2026, 12, 30, 14, 59), "Not between"), (datetime(2026, 12, 30, 15, 25), "Not between"), (datetime(2027, 1, 2, 15, 1), "Not between")])
def test_the_live_list_is_given_only_at_three(db, now, says):
    ctx = Ctx()
    J.live(ctx, kite=NS(), now=now.replace(tzinfo=IST), wait=0)
    assert says in ctx.said[-1]


def test_the_live_list_needs_the_evening_before(db, stocks):
    ctx = Ctx()
    with db() as s:
        s.execute(text("insert into trading_session (session_date) values ('2026-12-28')"))
    J.live(ctx, kite=NS(), now=datetime(2026, 12, 30, 15, 1, tzinfo=IST), wait=0)
    assert "2026-12-29 are not loaded" in ctx.said[-1]
    with db() as s:
        assert s.get(BuyDay, (TODAY, B.VERSION)) is None


def test_giving_a_list(db, stocks, monkeypatch):
    """Good and at support: on the list. Good and near: in the second table. What was given at 15:00 is not rewritten."""
    with db() as s:
        a, b = (s.scalar(select(Instrument).where(Instrument.symbol == n)) for n in ("RELIANCE", "INFY"))
        s.expunge_all()
    here, near = stock(until=K + 1), stock(until=K + 1, candles={n: FLAT for n in range(25)}, days={K: (102, 102.5, 101.9, 102)})
    monkeypatch.setattr(B, "news", lambda s, d: NONE)
    ctx, day = Ctx(), DAYS[K]
    assert J.give(ctx, day, DAYS[K - 1], True, [(a, here), (b, near)]) == 1
    with db() as s:
        x, d = s.scalars(select(BuyIdea)).one(), s.get(BuyDay, (day, B.VERSION))
        assert x.instrument_id == a.id and x.live and x.price == 102 and x.conviction == Decimal("58.0") and x.reasons["for"] and [n["symbol"] for n in d.near] == ["INFY"] and d.companies == 2
    J.give(ctx, day, DAYS[K - 1], False, [(a, here)])
    with db() as s:
        assert s.scalars(select(BuyIdea.live)).all() == [True]
