from datetime import date, datetime, timezone
from decimal import Decimal as D

import httpx
import pytest

from app.core.timeutil import IST, date_chunks, last_final_date, parse_nse_datetime
from app.quality import expected_quarters
from app.sources import SourceBlocked, SourceError
from app.sources.fred import parse_csv
from app.sources.http import PoliteClient
from app.sources.kite import parse_candles, token_expiry
from app.sources.nse import (parse_actions, parse_constituents, parse_integrated_results, parse_legacy_results,
                              parse_subject)
from app.sources.xbrl import parse


def facts(p):
    return {(f.metric, f.period_type): f for f in p.facts}


def test_year_to_date_is_not_mistaken_for_the_quarter(xbrl):
    # This older file labels nine-month figures with the quarter's own dates.
    p = parse(xbrl("INFY_old"))
    f = facts(p)
    assert (p.template, p.period_end, p.basis) == ("company", date(2024, 12, 31), "standalone")
    assert f["revenue", "quarter"].value == D("349150000000")
    assert f["revenue", "quarter"].period_start == date(2024, 10, 1)
    assert f["revenue", "ytd"].value == D("1024550000000")
    assert f["revenue", "ytd"].period_start == date(2024, 4, 1)


@pytest.mark.parametrize("name,template,revenue,profit,eps", [
    ("INFY_new", "company", "492440000000", "78380000000", "19.32"),
    ("BAJFINANCE_old", "company", "180351100000", "43081900000", "68.63"),
    ("BAJFINANCE_new", "company", "245463700000", "63665700000", "10.07"),
    ("HDFCBANK_old", "bank", "850401700000", "183401100000", "23.11"),
    ("HDFCBANK_new", "bank", "951316300000", "207000300000", "13.43"),
    ("SBILIFE_new", "insurer", "268776966000", "5492318000", None),
])
def test_each_company_type(xbrl, name, template, revenue, profit, eps):
    p = parse(xbrl(name))
    f = facts(p)
    assert p.template == template
    assert f["revenue", "quarter"].value == D(revenue)
    assert f["net_profit", "quarter"].value == D(profit)
    assert (("eps_basic", "quarter") in f) == (eps is not None)
    if eps:
        assert f["eps_basic", "quarter"].value == D(eps)


def test_zero_bank_ratio_means_not_given(xbrl):
    p = parse(xbrl("HDFCBANK_old"))
    assert p.raw["OneD"]["CET1Ratio"] == "0.00"
    assert ("cet1_pct", "quarter") not in facts(p)


def test_hostile_or_broken_xml_is_refused():
    bomb = b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    for content in (bomb, b"<html>blocked", b"<a/>"):
        with pytest.raises(SourceError):
            parse(content)


@pytest.mark.parametrize("subject,types,factor,cash", [
    ("Bonus 1:1", ["bonus"], "0.5", None),
    ("Scheme Of Arrangement - Bonus Ncrps 4:1", ["other"], None, None),
    ("Dividend - Rs 5.5 Per Share", ["dividend"], None, "5.5"),
    ("Interim Dividend - Re 1 Per Share", ["dividend"], None, "1"),
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share", ["split"], "0.1", None),
    ("Bonus 4:1 / Face Value Split (Sub-Division) - From Rs 2 Per Share To Re 1 Per Share", ["bonus", "split"], "0.1", None),
    ("Dividend - Rs 8 Per Share/Special Dividend - Rs 10 Per Share", ["dividend"], None, "18"),
    ("Demerger", ["demerger"], None, None),
    ("Rights 1:12 @ Premium Rs 100", ["rights"], None, None),
    ("Annual General Meeting", ["other"], None, None),
])
def test_corporate_action_text(subject, types, factor, cash):
    assert parse_subject(subject) == (types, factor and D(factor), cash and D(cash))


def test_actions_skip_rows_without_a_date():
    row = {"exDate": "28-Oct-2024", "recDate": "-", "subject": "Bonus 1:1", "caBroadcastDate": None}
    out = parse_actions([row, row | {"exDate": "-"}])
    assert [(a.ex_date, a.record_date) for a in out] == [(date(2024, 10, 28), None)]


def test_results_feed_that_ignores_the_symbol_filter():
    row = {"symbol": "INFY", "type": "Integrated Filing- Financials", "qe_Date": "30-SEP-2026", "seq_Id": "1",
           "broadcast_Date": "23-Oct-2026 16:00:00", "consolidated": "Consolidated", "type_Sub": "Original",
           "xbrl": "https://x/a.xml"}
    rows = [row, row | {"symbol": "OTHER", "seq_Id": "2"}, row | {"type": "Integrated Filing- Governance"}]
    out = parse_integrated_results(rows, "INFY")
    assert [(f.source_key, f.period_end, f.basis) for f in out] == [("1", date(2026, 9, 30), "consolidated")]


def test_short_constituent_file_is_refused():
    with pytest.raises(SourceError):
        parse_constituents("Company Name,Industry,Symbol,Series,ISIN Code\nA,B,C,EQ,INE1\n")


def test_candles_keep_the_ist_session_date():
    bars = parse_candles({"data": {"candles": [["2023-01-02T00:00:00+0530", 1, 2, 0.5, 1.5, 10]]}})
    assert bars[0].session_date == date(2023, 1, 2)
    assert bars[0].ts == datetime(2023, 1, 1, 18, 30, tzinfo=timezone.utc)


def test_time_rules():
    assert parse_nse_datetime("16-Jan-2025 20:20:21") == datetime(2025, 1, 16, 14, 50, 21, tzinfo=timezone.utc)
    assert parse_nse_datetime("-") is None
    assert last_final_date(datetime(2026, 12, 28, 15, 0, tzinfo=IST)) == date(2026, 12, 27)
    assert last_final_date(datetime(2026, 12, 28, 16, 0, tzinfo=IST)) == date(2026, 12, 28)
    assert token_expiry(datetime(2026, 12, 28, 9, 0, tzinfo=IST)) == datetime(2026, 12, 29, 6, 0, tzinfo=IST)
    assert token_expiry(datetime(2026, 12, 28, 1, 0, tzinfo=IST)) == datetime(2026, 12, 28, 6, 0, tzinfo=IST)


def test_chunks_cover_every_day_once():
    chunks = date_chunks(date(2023, 1, 1), date(2026, 12, 28), 200)
    assert chunks[0][0] == date(2023, 1, 1) and chunks[-1][1] == date(2026, 12, 28)
    assert all((b[0] - a[1]).days == 1 for a, b in zip(chunks, chunks[1:]))
    assert max((z - a).days + 1 for a, z in chunks) == 200


def test_expected_quarters():
    q = expected_quarters(date(2023, 1, 1), date(2026, 12, 28))
    assert (q[0], q[-1], len(q)) == (date(2022, 12, 31), date(2026, 9, 30), 16)


def test_fred_blanks_are_not_values():
    assert parse_csv("observation_date,X\n2026-01-01,.\n2026-01-02,\n2026-01-05,4.5\n", "X") == [(date(2026, 1, 5), D("4.5"))]
    with pytest.raises(SourceError):
        parse_csv("<html>", "X")


def test_refusal_is_not_retried_but_outage_is():
    calls = []

    def reply(code):
        def handler(request):
            calls.append(code)
            return httpx.Response(code)
        return PoliteClient(0, httpx.MockTransport(handler), sleep=lambda _: None)
    with pytest.raises(SourceBlocked):
        reply(403).get("https://x/")
    assert calls == [403]
    with pytest.raises(SourceError):
        reply(503).get("https://x/")
    assert calls.count(503) == 4


def test_insurance_feed_uses_its_own_date_field():
    row = {"broadCastDate": "17-Jan-2025 18:46:17", "consolidated": "Non-Consolidated", "periodEnd": "31-Dec-2024",
           "xbrl": "https://x/LI_1.xml"}
    out = parse_legacy_results([row], "insurance")
    assert [(f.period_end, f.basis, f.source_key) for f in out] == [(date(2024, 12, 31), "standalone", "https://x/LI_1.xml")]
    with pytest.raises(SourceError):
        parse_legacy_results([{"renamed": "31-Dec-2024"}], "insurance")


def test_rounded_away_solvency_ratio_is_not_stored(xbrl):
    content = xbrl("SBILIFE_new")
    assert facts(parse(content))["solvency_ratio", "quarter"].value == D("1.97")
    assert b">1.97<" in content
    assert ("solvency_ratio", "quarter") not in facts(parse(content.replace(b">1.97<", b">0.02<")))


def test_standard_sections_may_be_undefined_but_must_be_dated(xbrl):
    import re
    whole = xbrl("INFY_old")
    bare = re.sub(rb'<(\w+:)?context id="(OneD|FourD|OneI)".*?</(\w+:)?context>', b"", whole, flags=re.S)
    assert bare != whole and parse(bare).facts == parse(whole).facts
    undated = re.sub(rb"<[\w-]+:DateOfEndOfReportingPeriod .*?</[\w-]+:DateOfEndOfReportingPeriod>", b"", bare, flags=re.S)
    with pytest.raises(SourceError, match="no period end"):
        parse(undated)
