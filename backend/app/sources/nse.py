"""NSE's public website feeds. They are undocumented, so every shape is checked here."""
import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ..core.config import settings
from ..core.timeutil import parse_nse_date, parse_nse_datetime
from . import SourceError
from .http import PoliteClient

API = "https://www.nseindia.com/api/"
CONSTITUENTS_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv"


@dataclass(frozen=True)
class Constituent:
    symbol: str
    isin: str
    name: str
    industry: str


@dataclass(frozen=True)
class Action:
    ex_date: date
    record_date: date | None
    subject: str
    types: list[str]
    price_factor: Decimal | None
    cash_amount: Decimal | None
    published_at: datetime | None


@dataclass(frozen=True)
class Filing:
    feed: str
    source_key: str
    period_end: date
    basis: str
    is_revision: bool
    published_at: datetime
    xbrl_url: str | None


@dataclass(frozen=True)
class Holding:
    period_end: date
    published_at: datetime
    is_revision: bool
    promoter_pct: Decimal
    source_url: str


@dataclass(frozen=True)
class Notice:
    symbol: str
    kind: str
    on_date: date
    note: str


def parse_constituents(text: str) -> list[Constituent]:
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    try:
        out = [Constituent(r["Symbol"].strip(), r["ISIN Code"].strip(), r["Company Name"].strip(),
                           r["Industry"].strip()) for r in rows]
    except KeyError as e:
        raise SourceError(f"Constituent file has no column {e}")
    # Demergers can briefly add extra lines, so allow a little slack around 100.
    if not 95 <= len(out) <= 110 or len({c.isin for c in out}) != len(out):
        raise SourceError(f"Constituent file looks wrong: {len(out)} rows")
    return out


_NUM = r"(\d+(?:\.\d+)?)"


def parse_subject(subject: str) -> tuple[list[str], Decimal | None, Decimal | None]:
    """Return (types, price factor, cash per share).

    The factor turns an old price into today's share basis: 0.5 for a 1:1 bonus.
    Rights and demergers have no factor, because one cannot be read from the text.
    """
    s = subject.lower()
    types, factor, cash = [], Decimal(1), None
    if "bonus" in s and re.search(r"ncrps|preference|debenture", s):
        types.append("other")  # paid in another security, so the share count is unchanged
    elif m := re.search(rf"bonus\D*?{_NUM}\s*:\s*{_NUM}", s):
        new, held = Decimal(m[1]), Decimal(m[2])
        types.append("bonus")
        factor *= held / (new + held)
    elif "bonus" in s:
        types.append("bonus")
        factor = None
    if "split" in s or "sub-division" in s:
        types.append("split")
        m = re.search(rf"from\s+r[es]\.?\s*{_NUM}.*?to\s+r[es]\.?\s*{_NUM}", s)
        factor = factor * Decimal(m[2]) / Decimal(m[1]) if m and factor is not None else None
    if "dividend" in s:
        types.append("dividend")
        amounts = re.findall(rf"dividend\s*-?\s*r[es]\.?\s*{_NUM}", s)
        cash = sum(map(Decimal, amounts)) if amounts else None
    for word, name in (("rights", "rights"), ("demerger", "demerger"), ("buy", "buyback")):
        if word in s:
            types.append(name)
    has_ratio = "bonus" in types or "split" in types
    return types or ["other"], factor if has_ratio else None, cash


def parse_actions(rows: list[dict]) -> list[Action]:
    out = []
    for r in rows:
        ex = parse_nse_date(r.get("exDate"))
        if ex and r.get("subject"):
            subject = " ".join(r["subject"].split())
            out.append(Action(ex, parse_nse_date(r.get("recDate")), subject, *parse_subject(subject),
                              parse_nse_datetime(r.get("caBroadcastDate"))))
    return out


def _xbrl(url) -> str | None:
    return url if isinstance(url, str) and url.startswith("https://") and url.lower().endswith(".xml") else None


def parse_legacy_results(rows: list[dict], feed: str) -> list[Filing]:
    out = []
    for r in rows:
        # The insurance feed names this field differently.
        end, pub = parse_nse_date(r.get("toDate") or r.get("periodEnd")), parse_nse_datetime(r.get("broadCastDate"))
        if not end or not pub:
            continue
        key = str(r.get("seqNumber") or r.get("xbrl"))
        basis = "consolidated" if r.get("consolidated") == "Consolidated" else "standalone"
        out.append(Filing(feed, key, end, basis, False, pub, _xbrl(r.get("xbrl"))))
    if rows and not out:
        raise SourceError(f"No row in the {feed} results feed could be read")
    return out


def parse_integrated_results(rows: list[dict], symbol: str) -> list[Filing]:
    out = []
    for r in rows:
        # The feed has been seen to ignore the symbol filter, so check it again here.
        if r.get("symbol") != symbol or "Financial" not in (r.get("type") or ""):
            continue
        end, pub = parse_nse_date(r.get("qe_Date")), parse_nse_datetime(r.get("broadcast_Date"))
        if end and pub:
            basis = "consolidated" if r.get("consolidated") == "Consolidated" else "standalone"
            out.append(Filing("integrated", str(r["seq_Id"]), end, basis,
                              (r.get("type_Sub") or "Original") != "Original", pub, _xbrl(r.get("xbrl"))))
    return out


def parse_shareholdings(rows: list[dict], symbol: str) -> list[Holding]:
    out = []
    for r in rows:
        end, pub, url = parse_nse_date(r.get("date")), parse_nse_datetime(r.get("broadcastDate")), _xbrl(r.get("xbrl"))
        if r.get("symbol") == symbol and end and pub and url:
            out.append(Holding(end, pub, r.get("revisedStatus") == "Revised", Decimal(r.get("pr_and_prgrp") or "0"), url))
    if rows and not out:
        raise SourceError(f"No shareholding row for {symbol} could be read")
    return out


def parse_calendar(rows: list[dict]) -> list[Notice]:
    """Board meetings that will approve results."""
    return [Notice(r["symbol"], "results", d, "Results due") for r in rows
            if "financial results" in (r.get("purpose") or "").lower() and (d := parse_nse_date(r.get("date")))]


def parse_surveillance(rows: list[dict], stamp: str) -> list[Notice]:
    out = [Notice(r["symbol"], "surveillance", d, r.get("survDesc") or r.get("survCode") or "Surveillance") for r in rows
           if (d := parse_nse_date((r.get(stamp) or "")[:11]))]
    if rows and not out:
        raise SourceError("The surveillance list could not be read")
    return out


class NseClient:
    def __init__(self, client: PoliteClient | None = None):
        self.http = client or PoliteClient(settings().nse_min_interval)

    def _json(self, path: str, params: dict):
        r = self.http.get(API + path, params)
        try:
            return r.json(), str(r.url), r.content
        except ValueError:
            raise SourceError(f"NSE did not return JSON for {path}")

    def _list(self, path: str, params: dict):
        d, url, raw = self._json(path, params)
        if not isinstance(d, list):
            raise SourceError(f"NSE returned an unexpected shape for {path}")
        return d, url, raw

    def constituents(self):
        r = self.http.get(CONSTITUENTS_URL)
        return parse_constituents(r.text), CONSTITUENTS_URL, r.content

    def holidays(self) -> list[tuple[date, str]]:
        d, _, _ = self._json("holiday-master", {"type": "trading"})
        return [(parse_nse_date(h["tradingDate"]), h.get("description") or "") for h in d["CM"]]

    def actions(self, symbol: str, start: date, end: date):
        rows, url, raw = self._list("corporates-corporateActions", {
            "index": "equities", "symbol": symbol, "from_date": f"{start:%d-%m-%Y}", "to_date": f"{end:%d-%m-%Y}"})
        return parse_actions([r for r in rows if r.get("symbol") == symbol]), url, raw

    def announcements(self, day: date):
        d = f"{day:%d-%m-%Y}"
        return self._list("corporate-announcements", {"index": "equities", "from_date": d, "to_date": d})

    def result_filings(self, symbol: str) -> list[Filing]:
        out = []
        for index, feed in (("equities", "legacy"), ("insurance", "insurance")):
            rows, _, _ = self._list("corporates-financial-results",
                                    {"index": index, "symbol": symbol, "period": "Quarterly"})
            out += parse_legacy_results(rows, feed)
        page = 1
        while True:
            d, _, _ = self._json("integrated-filing-results", {"symbol": symbol, "page": page, "size": 100})
            rows = d.get("data") or []
            out += parse_integrated_results(rows, symbol)
            if len(rows) < 100 or page >= 5:
                return out
            page += 1

    def shareholdings(self, symbol: str) -> list[Holding]:
        rows, _, _ = self._list("corporate-share-holdings-master", {"index": "equities", "symbol": symbol})
        return parse_shareholdings(rows, symbol)

    def notices(self) -> list[tuple[list[Notice], str, bytes]]:
        """Coming results dates and the two surveillance lists, each with its address and original."""
        calendar, *a = self._list("event-calendar", {"index": "equities"})
        additional, *b = self._json("reportASM", {"json": "true"})
        graded, *c = self._list("reportGSM", {"json": "true"})
        try:
            asm = [r for term in ("longterm", "shortterm") for r in additional[term]["data"]]
        except (KeyError, TypeError):
            raise SourceError("NSE returned an unexpected shape for reportASM")
        return [(parse_calendar(calendar), *a), (parse_surveillance(asm, "asmTime"), *b),
                (parse_surveillance(graded, "gsmTime"), *c)]

    def document(self, url: str) -> bytes:
        return self.http.get(url).content
