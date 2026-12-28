from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc
# Bars for a session are treated as final from this time.
SESSION_FINAL = time(15, 45)


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_ist() -> datetime:
    return datetime.now(IST)


def ist_to_utc(d: datetime) -> datetime:
    return d.replace(tzinfo=IST).astimezone(UTC)


def parse_nse_datetime(text: str | None) -> datetime | None:
    """NSE writes IST wall-clock times such as '16-Jan-2025 20:20:21'."""
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return ist_to_utc(datetime.strptime((text or "").strip(), fmt))
        except ValueError:
            continue
    return None


def parse_nse_date(text: str | None) -> date | None:
    try:
        return datetime.strptime((text or "").strip().title(), "%d-%b-%Y").date()
    except ValueError:
        return None


def last_final_date(now: datetime | None = None) -> date:
    """Latest calendar date whose session, if any, has finished."""
    n = (now or now_ist()).astimezone(IST)
    return n.date() if n.time() >= SESSION_FINAL else n.date() - timedelta(days=1)


def date_chunks(start: date, end: date, days: int) -> list[tuple[date, date]]:
    """Inclusive, non-overlapping ranges of at most `days` days."""
    out = []
    while start <= end:
        stop = min(start + timedelta(days=days - 1), end)
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


def last_settled_date(now: datetime | None = None) -> date:
    """Latest date whose official close is out. Kite updates daily bars overnight."""
    return ((now or now_ist()).astimezone(IST) - timedelta(hours=6)).date() - timedelta(days=1)
