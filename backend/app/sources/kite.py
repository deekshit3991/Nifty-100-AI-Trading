"""Kite Connect: login, instrument list, prices and the shares you hold. Reading only: there are no order functions."""
import csv
import hashlib
import io
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlencode

import httpx

from ..core.config import settings
from ..core.timeutil import IST, UTC
from . import LoginRequired, SourceError, Throttle

ROOT = "https://api.kite.trade"
# Longest range per request, in days.
CHUNK_DAYS = {"day": 2000, "15minute": 200}


@dataclass(frozen=True)
class Bar:
    ts: datetime
    session_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


def exchange_of(inst) -> str:
    return "NSE" if inst.kind != "global" else "NSEIX" if inst.symbol == "GIFT NIFTY" else "GLOBAL"


def quote_key(inst) -> str:
    return f"{exchange_of(inst)}:{inst.symbol}"


def login_url(state: str) -> str:
    return "https://kite.zerodha.com/connect/login?" + urlencode(
        {"v": 3, "api_key": settings().kite_api_key, "redirect_params": urlencode({"state": state})})


def token_expiry(login_at: datetime) -> datetime:
    """Kite ends the session at about 06:00 IST the next morning."""
    local = login_at.astimezone(IST)
    end = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local >= end:
        end += timedelta(days=1)
    return end.astimezone(UTC)


def exchange_token(request_token: str, transport=None) -> str:
    s = settings()
    checksum = hashlib.sha256((s.kite_api_key + request_token + s.kite_api_secret).encode()).hexdigest()
    with httpx.Client(timeout=20, transport=transport) as c:
        r = c.post(f"{ROOT}/session/token", headers={"X-Kite-Version": "3"},
                   data={"api_key": s.kite_api_key, "request_token": request_token, "checksum": checksum})
    if r.status_code != 200:
        raise SourceError(f"Kite login was refused (HTTP {r.status_code})")
    return r.json()["data"]["access_token"]


def parse_candles(payload: dict) -> list[Bar]:
    out = []
    for c in payload["data"]["candles"]:
        ts = datetime.strptime(c[0], "%Y-%m-%dT%H:%M:%S%z")
        o, h, l, cl = (Decimal(str(x)) for x in c[1:5])
        out.append(Bar(ts.astimezone(UTC), ts.astimezone(IST).date(), o, h, l, cl, int(c[5] or 0)))
    return out


class KiteClient:
    def __init__(self, access_token: str, transport=None, sleep=time.sleep):
        self.sleep = sleep
        self.throttle = Throttle(settings().kite_min_interval)
        self.http = httpx.Client(base_url=ROOT, timeout=45, transport=transport, headers={
            "X-Kite-Version": "3", "Authorization": f"token {settings().kite_api_key}:{access_token}"})

    def _get(self, path: str, params: dict | None = None, tries: int = 5) -> httpx.Response:
        last = ""
        for attempt in range(tries):
            if attempt:
                self.sleep(2 ** attempt)
            self.throttle.wait()
            try:
                r = self.http.get(path, params=params)
            except httpx.HTTPError as e:
                last = type(e).__name__
                continue
            if r.status_code == 200:
                return r
            try:
                body = r.json()
            except ValueError:
                body = {}
            kind, last = body.get("error_type", ""), f"HTTP {r.status_code} {body.get('message', '')}".strip()
            if kind == "TokenException":
                raise LoginRequired("The Kite session has expired")
            if r.status_code == 403:
                raise SourceError(f"Kite refused the request: {last}")
            if r.status_code < 500 and r.status_code != 429:
                break
        raise SourceError(f"Kite: {last} for {path}")

    def instruments(self, exchange: str = "NSE") -> tuple[list[dict], bytes]:
        r = self._get(f"/instruments/{exchange}")
        return list(csv.DictReader(io.StringIO(r.text))), r.content

    def candles(self, token: str, interval: str, start: date, end: date) -> tuple[list[Bar], bytes]:
        r = self._get(f"/instruments/historical/{token}/{interval}",
                      {"from": f"{start} 00:00:00", "to": f"{end} 23:59:59"})
        return parse_candles(r.json()), r.content

    def futures(self, token: str, start: date, end: date) -> tuple[list[dict], bytes]:
        """Daily futures bars with open interest. Expired contracts are joined on, so this can go back years."""
        r = self._get(f"/instruments/historical/{token}/day",
                      {"from": f"{start} 00:00:00", "to": f"{end} 23:59:59", "continuous": 1, "oi": 1})
        return [{"session_date": date.fromisoformat(c[0][:10]), "close": Decimal(str(c[4])), "volume": int(c[5] or 0),
                 "oi": int(c[6] or 0)} for c in r.json()["data"]["candles"]], r.content

    def holdings(self) -> list[dict]:
        return self._get("/portfolio/holdings").json()["data"]

    def quotes(self, keys: list[str], tries: int = 5) -> tuple[dict[str, dict], list[bytes]]:
        """Full quotes. Kite accepts up to 500 instruments a request, but long option
        names then make the address too long (HTTP 400), so ask for 400. It leaves out any it does not know."""
        out, raw = {}, []
        for i in range(0, len(keys), 400):
            if i:
                self.sleep(0.7)  # Kite allows about one quote request a second
            r = self._get("/quote", {"i": keys[i:i + 400]}, tries)
            out |= r.json()["data"]
            raw.append(r.content)
        return out, raw
