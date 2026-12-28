import threading
import time


class SourceError(Exception):
    """A source failed in a way that retrying later may fix."""


class SourceBlocked(SourceError):
    """The site refused us. Stop the job rather than keep asking."""


class LoginRequired(Exception):
    """Kite needs the owner to log in again."""


class Throttle:
    def __init__(self, min_interval: float):
        self.min_interval, self._next, self._lock = min_interval, 0.0, threading.Lock()

    def wait(self):
        with self._lock:
            delay = self._next - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._next = time.monotonic() + self.min_interval
