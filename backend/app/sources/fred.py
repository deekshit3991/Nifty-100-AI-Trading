"""FRED's public CSV download. It needs no key, but it does not carry release dates."""
import csv
import io
from datetime import date
from decimal import Decimal

from . import SourceError
from .http import PoliteClient

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def parse_csv(text: str, series_id: str) -> list[tuple[date, Decimal]]:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or rows[0] != ["observation_date", series_id]:
        raise SourceError(f"FRED returned an unexpected file for {series_id}")
    # Market holidays are blank or '.', which means no observation.
    return [(date.fromisoformat(d), Decimal(v)) for d, v in rows[1:] if v not in ("", ".")]


class FredClient:
    def __init__(self, client: PoliteClient | None = None):
        self.http = client or PoliteClient(1.0)

    def observations(self, series_id: str, start: date):
        r = self.http.get(URL, {"id": series_id, "cosd": start.isoformat()})
        return parse_csv(r.text, series_id), str(r.url), r.content
