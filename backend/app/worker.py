"""Runs the schedule, the job queue and the research inbox. Only one worker may run."""
import importlib
import logging
import signal
import threading
import time
from dataclasses import dataclass
from datetime import datetime, time as clock, timedelta

from sqlalchemy import select, text, update

from .core.db import engine, session_scope
from .core.timeutil import IST, now_utc
from . import business, deep_research
from .jobs import JOBS, LANES, Context, More, Stopped, enqueue
from .jobs.live import poll as poll_prices
from .jobs.research_import import poll_inbox
from .jobs.research_sync import poll as poll_repo
from .jobs.seed import load_seed
from .models import IngestionRun, Job
from .sources import LoginRequired, SourceBlocked, SourceError

log = logging.getLogger("worker")
WEEKDAYS, SATURDAY = range(5), (5,)
MAX_ATTEMPTS, RETRY_MINUTES = 3, 10


@dataclass(frozen=True)
class Slot:
    job: str
    at: clock
    days: tuple | range = WEEKDAYS


SCHEDULE = [
    Slot("universe", clock(6, 45)), Slot("macro", clock(6, 50)), Slot("filings", clock(7, 0)),
    Slot("notices", clock(7, 5)),
    Slot("research_sync", clock(8, 30)),
    *(Slot("quotes", clock(h, m)) for h, m in ((9, 45), (11, 0), (12, 30), (14, 0), (15, 15))),
    Slot("holdings", clock(9, 20)), Slot("holdings", clock(15, 40)),  # shares bought or sold today show the next morning
    Slot("macro", clock(16, 5)), Slot("prices", clock(16, 15)), Slot("derivatives", clock(16, 20)),
    Slot("corporate_actions", clock(18, 30)), Slot("results", clock(18, 40)),
    Slot("companies", clock(19, 0)), Slot("shareholding", clock(14, 20)), Slot("buys_live", clock(15, 0)),  # the files have to be in before 15:00
    Slot("deals", clock(18, 50)), Slot("quality", clock(10, 0), SATURDAY),
]


def last_due(slot: Slot, now: datetime) -> datetime:
    """Most recent time this slot should have run, even if the PC was asleep."""
    local = now.astimezone(IST)
    for back in range(8):
        day = local.date() - timedelta(days=back)
        due = datetime.combine(day, slot.at, IST)
        if day.weekday() in slot.days and due <= local:
            return due
    raise AssertionError("every slot runs at least weekly")


def enqueue_due(now: datetime):
    """One catch-up run is enough, because jobs load everything since their last date."""
    for slot in SCHEDULE:
        with session_scope() as s:
            if not s.scalar(select(Job.id).where(Job.name == slot.job, Job.created_at >= last_due(slot, now)).limit(1)):
                if enqueue(s, slot.job, "schedule"):
                    log.info("queued %s", slot.job)


def claim(lane: str) -> tuple[Job, int] | None:
    with session_scope() as s:
        job = s.scalar(select(Job).where(Job.lane == lane, Job.status == "queued", Job.run_after <= now_utc())
                       .order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True))
        if not job:
            return None
        job.status, job.attempts = "running", job.attempts + 1
        run = IngestionRun(job_id=job.id, name=job.name)
        s.add(run)
        s.flush()
        return job, run.id


def execute(job: Job, run_id: int, stop: threading.Event):
    ctx = Context(run_id=run_id, stop=stop)
    status, error, again, params = "succeeded", None, None, {}
    try:
        module, fn = JOBS[job.name][1].split(":")
        getattr(importlib.import_module(f"app.jobs.{module}"), fn)(ctx, **job.params)
    except Stopped:
        status, again = "interrupted", now_utc()
    except More as e:
        again, params = now_utc(), {"params": e.params, "attempts": 0}
    except LoginRequired as e:
        status, error = "needs_login", str(e)
    except SourceBlocked as e:
        status, error = "failed", f"The site refused the request ({e}). Not retrying; use a manual file if it persists."
    except SourceError as e:
        status, error = "failed", str(e)
        if job.attempts < MAX_ATTEMPTS:
            again = now_utc() + timedelta(minutes=RETRY_MINUTES)
    except Exception as e:
        log.exception("%s failed", job.name)
        status, error = "failed", f"{type(e).__name__}: {str(e)[:500]}"
    with session_scope() as s:
        s.execute(update(IngestionRun).where(IngestionRun.id == run_id).values(
            status=status, error=error, finished_at=now_utc(), rows_written=ctx.rows, details=ctx.details))
        values = {"status": "queued", "run_after": again} if again else {"status": status}
        if status == "interrupted":
            values["attempts"] = Job.attempts - 1
        s.execute(update(Job).where(Job.id == job.id).values(**values, **params))
    log.info("%s %s (%s rows)", job.name, status, ctx.rows)


def recover():
    """After a crash, put unfinished jobs back in the queue."""
    with session_scope() as s:
        s.execute(update(IngestionRun).where(IngestionRun.status == "running").values(
            status="interrupted", finished_at=now_utc()))
        s.execute(update(Job).where(Job.status == "running").values(status="queued", run_after=now_utc()))


def loop(work, stop: threading.Event, pause: float):
    while not stop.is_set():
        try:
            busy = work()
        except Exception:
            log.exception("loop error")
            busy = False
        if not busy:
            stop.wait(pause)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # httpx logs full URLs, so keep it quiet.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    guard = engine().connect()
    while not guard.scalar(text("select pg_try_advisory_lock(100100)")):
        log.info("another worker is running; waiting")
        guard.rollback()
        if stop.wait(5):
            return
    guard.commit()
    with session_scope() as s:
        load_seed(s)
    recover()

    def lane(name):
        def work():
            got = claim(name)
            if got:
                execute(*got, stop)
            return bool(got)
        return work

    def inbox():
        for name, status in poll_inbox():
            log.info("inbox %s: %s", name, status)

    threads = [threading.Thread(target=loop, args=(lane(n), stop, 2)) for n in LANES]
    threads += [threading.Thread(target=loop, args=(inbox, stop, 15)),
                threading.Thread(target=loop, args=(poll_repo, stop, 180)),
                threading.Thread(target=loop, args=(deep_research.poll, stop, 30)),
                threading.Thread(target=loop, args=(business.poll, stop, 30)),
                threading.Thread(target=loop, args=(lambda: poll_prices() and False, stop, 10)),
                threading.Thread(target=loop, args=(lambda: enqueue_due(now_utc()), stop, 30))]
    for t in threads:
        t.start()
    log.info("worker ready")
    while not stop.is_set():
        time.sleep(0.5)
    for t in threads:
        t.join(timeout=25)
    guard.close()


if __name__ == "__main__":
    main()
