import time

import httpx

from . import SourceBlocked, SourceError, Throttle

USER_AGENT = "nifty-data-client/0.1"


class PoliteClient:
    """Throttled GET with a few retries for network errors and 5xx/429.

    A 401/403 is treated as a refusal: it stops the job instead of being retried.
    """

    def __init__(self, min_interval: float, transport=None, sleep=time.sleep):
        self.throttle = Throttle(min_interval)
        self.sleep = sleep
        self.http = httpx.Client(headers={"User-Agent": USER_AGENT, "Accept": "*/*"}, timeout=45,
                                 follow_redirects=True, transport=transport)

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        last = ""
        for attempt in range(4):
            if attempt:
                self.sleep(3 * 2 ** (attempt - 1))
            self.throttle.wait()
            try:
                r = self.http.get(url, params=params)
            except httpx.HTTPError as e:
                last = type(e).__name__
                continue
            if r.status_code == 200:
                return r
            if r.status_code in (401, 403):
                raise SourceBlocked(f"{r.status_code} from {r.url.host}")
            last = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break
        raise SourceError(f"{last} for {url}")
