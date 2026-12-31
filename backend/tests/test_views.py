"""Your own view of a company: a lower price you wait for, or why you are not interested."""
import asyncio
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select, text

from app import buy_page as P
from app import views as V
from app.core.timeutil import IST
from app.jobs import live as L
from app.models import BuyIdea, BuyOrder, Instrument, LivePrice, MarketBar, StockView

from test_buys import TODAY, client, idea, quarter  # noqa: F401
from test_live import Kite

HEAD = {"X-App": "nifty100"}
AFTER = TODAY + timedelta(days=1)
at = lambda h, m=0, d=TODAY: datetime.combine(d, time(h, m), IST)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """15:05 on the day of the list, for every part of the app. Move it with the returned function."""
    now = [at(15, 5)]
    for module in (P, V):
        monkeypatch.setattr(module, "now_ist", lambda: now[0])
    monkeypatch.setattr(V, "now_utc", lambda: now[0])
    monkeypatch.setattr(P, "now_utc", lambda: now[0])
    monkeypatch.setitem(L._asked, "at", None)
    monkeypatch.setitem(L._asked, "ids", frozenset())
    return lambda t: now.__setitem__(0, t)


@pytest.fixture
def priced(db, idea):  # noqa: F811
    """RELIANCE closed at 100 the day before."""
    with db() as s:
        d = TODAY - timedelta(days=1)
        s.add(MarketBar(instrument_id=idea.stock, interval="day", ts=at(0, 0, d), session_date=d, open=100, high=101, low=80, close=100, volume=1000, source="kite"))
        s.execute(text("insert into trading_session (session_date) values (:d)"), {"d": d})
    return idea


@pytest.fixture
def page(client, priced):  # noqa: F811
    class Page:
        put = staticmethod(lambda symbol="RELIANCE", **x: client.post(f"/api/v1/instruments/{symbol}/view", headers=HEAD, json=x))
        end = staticmethod(lambda symbol="RELIANCE": client.post(f"/api/v1/instruments/{symbol}/view/end", headers=HEAD))
        undo = staticmethod(lambda key: client.post(f"/api/v1/views/{key}/undo", headers=HEAD))
        views = staticmethod(lambda: client.get("/api/v1/views").json())
        left = staticmethod(lambda: client.get("/api/v1/pulse").json()["list"]["left"])
        idea = staticmethod(lambda: client.get("/api/v1/buys").json()["groups"][0]["ideas"][0])
        approve = staticmethod(lambda: client.post(f"/api/v1/buys/{priced.id}/approve", headers=HEAD, json={"quantity": 10}))
        cancel = staticmethod(lambda key: client.post(f"/api/v1/buys/orders/{key}/undo", headers=HEAD))
    return Page


def test_waiting_for_a_price(page):
    assert page.left() == 1
    x = page.put(kind="wait", level=95, why=["dropped"], note=" Next support ")
    assert x.status_code == 201
    [v] = page.views()
    assert (v["symbol"], v["kind"], v["level"], v["note"], v["why"], v["price"], v["now"]) == ("RELIANCE", "wait", 95, "Next support", [], 100, 100)
    assert v["away"] == pytest.approx(100 * (100 / 95 - 1)) and not v["reached"] and v["since"] is None and v["ended_at"] is None
    assert page.left() == 0 and page.idea()["skipped_at"]  # it no longer counts as undecided, and the record knows it was passed on


@pytest.mark.parametrize("body, status, words", [
    ({"kind": "wait"}, 409, "Enter a price"), ({"kind": "wait", "level": 100}, 409, "already at or below"), ({"kind": "wait", "level": 39}, 409, "60% lower"), ({"kind": "wait", "level": -5}, 422, ""),
    ({"kind": "maybe"}, 422, ""), ({"kind": "no", "why": ["x" * 61]}, 422, ""), ({"kind": "no", "note": "x" * 2001}, 422, ""), ({"kind": "no", "why": [str(n) for n in range(11)]}, 422, "")])
def test_what_is_not_accepted(page, body, status, words):
    r = page.put(**body)
    assert r.status_code == status and words in str(r.json()["detail"]) and page.views() == [] and page.left() == 1


def test_it_is_saved_before_the_answer_is_sent(db, priced):
    """A page asks for the new state as soon as it has the answer."""
    from app.main import app
    seen = []

    async def send(message):
        if message["type"] == "http.response.start":
            with db() as s:
                seen.append((message["status"], len(s.scalars(select(StockView)).all())))

    async def receive():
        return {"type": "http.request", "body": b'{"kind": "no"}', "more_body": False}
    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": "/api/v1/instruments/RELIANCE/view", "raw_path": b"", "root_path": "", "scheme": "http", "query_string": b"",
                     "headers": [(b"host", b"testserver"), (b"x-app", b"nifty100"), (b"content-type", b"application/json")], "client": ("127.0.0.1", 1), "server": ("testserver", 80)}, receive, send))
    assert seen == [(201, 1)]


def test_only_companies_and_only_from_the_app(client, page):  # noqa: F811
    assert page.put("NIFTY 50", kind="no").status_code == 409 and page.put("NOPE", kind="no").status_code == 404
    assert client.post("/api/v1/instruments/RELIANCE/view", json={"kind": "no"}).status_code == 403
    assert page.end().status_code == 409 and page.undo(99).status_code == 409


def test_not_interested_is_only_kept(page, db, priced):
    assert page.put(kind="no", why=["Too much debt"], note="Not for me").status_code == 201
    [v] = page.views()
    assert (v["kind"], v["why"], v["note"], v["level"], v["away"], v["reached"], v["since"]) == ("no", ["Too much debt"], "Not for me", None, None, False, None)
    x = page.idea()
    assert x["conviction"] == 62 and page.left() == 0  # still on the list with the same score, not counted as undecided
    with db() as s:
        i = s.get(Instrument, priced.stock)
        assert i not in L.wanted(s) or s.scalar(select(BuyIdea.id).where(BuyIdea.instrument_id == i.id))  # it is not followed for the view
        assert V.touch(s, {i.id: {"price": 1, "low": 1, "quoted_at": at(15, 6)}}, at(15, 6)) == [] and V.follow(s) == 0


def test_changing_and_taking_back(page, clock):
    page.put(kind="wait", level=95)
    clock(at(15, 6))
    page.put(kind="no", note="No after all")
    now, before = page.views()
    assert (now["kind"], now["ended_at"]) == ("no", None) and (before["level"], before["ended_how"]) == (95, "changed")
    assert page.undo(now["id"]).json()["id"] == before["id"]
    [v] = page.views()
    assert (v["id"], v["ended_at"], v["ended_how"]) == (before["id"], None, None) and page.left() == 0
    assert page.undo(v["id"]).json()["id"] is None and page.views() == [] and page.left() == 1 and page.idea()["skipped_at"] is None


def test_removing_and_taking_that_back(page):
    page.put(kind="wait", level=95)
    key = page.end().json()["id"]
    assert page.views()[0]["ended_how"] == "removed" and page.left() == 1 and page.idea()["skipped_at"] is None
    assert page.undo(key).json()["id"] == key and page.views()[0]["ended_at"] is None and page.left() == 0
    page.end()
    page.put(kind="no")
    assert page.undo(key).status_code == 409  # there is a newer one


def test_buying_ends_the_view_and_an_undone_purchase_brings_it_back(page):
    page.put(kind="wait", level=95)
    order = page.approve()
    [v] = page.views()
    assert order.status_code == 201 and v["ended_how"] == "bought" and page.idea()["skipped_at"] is None and page.left() == 0
    assert page.undo(v["id"]).status_code == 409
    assert page.cancel(order.json()["id"]).status_code == 200 and page.views()[0]["ended_at"] is None


def test_the_price_is_reached_and_you_are_told_whether_it_turned(page, db, clock, priced):
    page.put(kind="wait", level=95)
    poll = lambda price, low, t: L.poll(t, Kite(RELIANCE=(price, t, low, 101)))
    poll(96, 90, at(15, 10))  # the low of the day may be from before you set the price
    assert not page.views()[0]["reached"] and page.left() == 0
    clock(at(9, 20, AFTER))
    poll(95.5, 95.2, at(9, 20, AFTER))
    assert not page.views()[0]["reached"] and page.views()[0]["now"] == 95.5
    poll(95.4, 94.9, at(9, 21, AFTER))  # between two looks it was there
    [v] = page.views()
    assert v["reached"] and datetime.fromisoformat(v["reached_at"]) == at(9, 21, AFTER) and v["since"] == "up"
    for price, since in (95, "at"), (94.1, "at"), (94, "through"), (97, "up"):
        t = at(10, 0, AFTER) + timedelta(minutes=price)
        poll(price, 94, t)
        assert page.views()[0]["since"] == since, price
    assert datetime.fromisoformat(page.views()[0]["reached_at"]) == at(9, 21, AFTER)  # the first touch stays
    clock(at(15, 5))
    assert page.left() == 1  # it asks for a decision again


def test_the_companies_you_wait_for_are_followed(db, stocks):
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.symbol == "INFY"))
        assert i not in L.wanted(s)
        s.add(StockView(instrument_id=i.id, kind="wait", level=90, reasons=[], note="", made_at=at(15, 5)))
        s.flush()
        assert i in L.wanted(s)


def test_the_evening_catches_what_was_missed(db, priced):
    with db() as s:
        V.save(s, s.get(Instrument, priced.stock), "wait", 95, [], "")
        quarter(s, priced.stock, TODAY, time(15, 0), 100, 100, 90, 100)  # the candle in which you set it
        quarter(s, priced.stock, AFTER, time(9, 15), 100, 100, 96, 97)
        s.flush()
        assert V.follow(s) == 0
        quarter(s, priced.stock, AFTER, time(9, 30), 97, 98, 94, 96)
        quarter(s, priced.stock, AFTER, time(9, 45), 96, 98, 93, 96)
        s.flush()
        assert V.follow(s) == 1 and V.follow(s) == 0
        x = V.current(s, priced.stock)
        assert x.reached_at == at(9, 30, AFTER) and x.reached_price == 95


def test_a_split_moves_your_price(db, priced, clock):
    with db() as s:
        i = s.get(Instrument, priced.stock)
        V.save(s, i, "wait", 90, [], "")
        s.execute(text("insert into corporate_action (instrument_id, ex_date, subject, action_types, price_factor, source_url) values (:i, :d, 'Split', '[\"split\"]', 0.5, 'x')"), {"i": i.id, "d": AFTER})
        clock(at(10, 0, AFTER))
        p = {"price": 50, "low": 49, "quoted_at": at(10, 0, AFTER)}
        assert V.touch(s, {i.id: p}, at(10, 0, AFTER)) == []  # 50 is no fall: every share became two
        s.add(LivePrice(instrument_id=i.id, price=50, low=49, high=51, previous_close=50, quoted_at=at(10, 0, AFTER), fetched_at=at(10, 0, AFTER)))
        s.flush()
        [v] = V.listing(s)
        assert (v["level"], v["price"], v["now"]) == (45, 50, 50) and not v["reached"]
        assert V.touch(s, {i.id: p | {"low": 45}}, at(10, 0, AFTER))


def test_an_older_list_is_not_marked(db, priced, clock):
    clock(datetime(2027, 1, 4, 10, 0, tzinfo=IST))
    with db() as s:
        V.save(s, s.get(Instrument, priced.stock), "no", None, [], "")
        assert s.get(BuyIdea, priced.id).skipped_at is None and not s.scalars(select(BuyOrder)).all()
