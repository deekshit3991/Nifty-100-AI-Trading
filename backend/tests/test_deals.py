"""Bulk and block deals, and the share held by mutual funds."""
from datetime import date, datetime, time

import pytest
from sqlalchemy import select

from app.core.timeutil import IST
from app.jobs import Context, deals
from app.jobs.shareholding import fill_mutual_funds
from app.models import Instrument, LargeDeal, Shareholding
from app.sources import SourceError
from app.sources.nse import Deal, parse_deals, parse_symbol_changes
from app.sources.shareholding import parse

HEAD = '"Date ","Symbol ","Security Name ","Client Name ","Buy / Sell ","Quantity Traded ","Trade Price / Wght. Avg. Price ","Remarks "\n'


def test_deals_file():
    row = '"24-DEC-2026","INFY","Infosys Limited","SBI  MUTUAL FUND","BUY","12,34,567","1,081.50","-"\n'
    x, = parse_deals("\ufeff" + HEAD + row + "\n", "bulk")
    assert x == Deal("bulk", date(2026, 12, 24), "INFY", "SBI MUTUAL FUND", "BUY", 1234567, x.price) and float(x.price) == 1081.5
    assert parse_deals(HEAD, "block") == []
    for bad in ("", "<html>", HEAD + row.replace("BUY", "HOLD")):
        with pytest.raises(SourceError):
            parse_deals(bad, "bulk")


def test_symbol_changes_follow_to_the_newest_name():
    names = parse_symbol_changes("A Ltd,AA,BB,01-JAN-2020\nA Ltd,BB,CC,01-JAN-2022\nRound,X,Y,01-JAN-2020\nRound,Y,X,01-JAN-2021\n")
    assert names["AA"] == names["BB"] == "CC" and names["X"] in ("X", "Y")
    with pytest.raises(SourceError):
        parse_symbol_changes("<html></html>")


@pytest.mark.parametrize("client,yes", [("SBI MUTUAL FUND", True), ("LIFE INSURANCE CORPORATION OF INDIA", True), ("GOVERNMENT OF SINGAPORE", True), ("GRAVITON RESEARCH CAPITAL LLP", False),
                                        ("MORGAN STANLEY ASIA SINGAPORE PTE", True), ("HRTI PRIVATE LIMITED", False), ("XYZ SECURITIES PVT LTD", False), ("RAMESH KUMAR HUF", False)])
def test_which_clients_are_institutions(client, yes):
    assert deals.is_institution(client) is yes


def test_deals_job(db, stocks):
    class Nse:
        asked = []

        def symbol_changes(self):
            return {"OLDINFY": "INFY", "RELIANCE": "INFY"}

        def large_deals(self, kind, a, b):
            self.asked.append((kind, a, b))
            twice = [Deal(kind, date(2023, 5, 2), "OLDINFY", "SBI MUTUAL FUND", "BUY", 100, 10)] * 2 + [Deal(kind, date(2023, 5, 2), "RELIANCE", "SOMEONE", "SELL", 5, 10), Deal(kind, date(2023, 5, 2), "OTHER", "SOMEONE", "SELL", 5, 10)]
            return (twice if kind == "bulk" and a.year == 2023 else []), f"https://x/{kind}{a}", f"{kind}{a}".encode()
    deals.run(Context(), Nse())
    deals.run(Context(), Nse())  # the second run reads the last days again
    with db() as s:
        got = s.execute(select(Instrument.symbol, LargeDeal.copy, LargeDeal.institution).join(LargeDeal).order_by(LargeDeal.id)).all()
    assert got == [("INFY", 1, True), ("INFY", 2, True), ("RELIANCE", 1, False)]
    assert all(a.year == b.year for _, a, b in Nse.asked) and Nse.asked[0][1] == date(2023, 1, 1)


def owners_file(member, funds="0.08"):
    ctx = "".join(f'<xbrli:context id="{k}"><xbrli:scenario><xbrldi:explicitMember dimension="d">in:{m}</xbrldi:explicitMember></xbrli:scenario></xbrli:context>'
                  for k, m in (("P", "ShareholdingOfPromoterAndPromoterGroupMember"), ("D", "InstitutionsDomesticMember"), ("M", member)))
    pct = lambda k, v: f'<a:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="{k}">{v}</a:ShareholdingAsAPercentageOfTotalNumberOfShares>'
    return (f'<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:a="x">{ctx}{pct("P", "0.60")}{pct("D", "0.12")}{pct("M", funds)}'
            '<a:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged contextRef="M">false</a:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged></xbrli:xbrl>').encode()


@pytest.mark.parametrize("member,expected", [("MutualFundsOrUtiMember", 8), ("MutualFundsOrUTIMember", 8), ("SomeoneElseMember", 0)])
def test_mutual_fund_share(member, expected):
    got = parse(owners_file(member), 60)
    assert got.domestic_pct == 12 and got.mutual_pct == expected


def test_mutual_funds_are_filled_from_saved_files(db, stocks):
    from app.jobs.artifacts import save_artifact
    with db() as s:
        i = s.scalar(select(Instrument.id).where(Instrument.symbol == "INFY"))
        save_artifact(s, "nse", "https://x/owners.xml", owners_file("MutualFundsOrUtiMember"), None)
        for n, url in ((6, "https://x/owners.xml"), (9, "https://x/gone.xml")):
            s.add(Shareholding(instrument_id=i, period_end=date(2026, n, 30), published_at=datetime.combine(date(2026, n, 30), time(10), IST), is_revision=False, promoter_pct=60, domestic_pct=12, foreign_pct=5, status="parsed", source_url=url))
    fill_mutual_funds(Context())
    with db() as s:
        assert [x and float(x) for x in s.scalars(select(Shareholding.mutual_pct).order_by(Shareholding.period_end))] == [8, None]
