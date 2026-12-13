"""Work a page leaves behind for the container "jobs" (architecture review 2026-11-29, E7, step 3).

Before, a message to Slack or an automatic upload to Coscine ran in a thread of the web process that answered the
page. That process ends with every deploy and is renewed after about a thousand requests, and the thread ended with
it, without a trace. Now the page writes a row into the table background_job (enqueue) and the container "jobs"
(`python -m app.background_jobs`) carries it out:

- A kind of work registers itself where it lives (register: app/notify.py "slack", app/coscine.py "coscine_auto").
  Its function gets the job and does the work; an exception counts as a failed attempt.
- A row names the kind, the survey and the account, the part of the survey (`ref`) and, only where the work cannot
  read it again from the database, what to send (`payload`, emptied when the work ends). Never a key or a token:
  the job reads those where the page would.
- A job is taken with a row lock that others skip (FOR UPDATE SKIP LOCKED on PostgreSQL), so several workers never
  take the same one. A failed attempt waits (Kind.waits) and is taken again until Kind.attempts is used up; a run
  without a sign of life for Kind.stale seconds counts as a failed attempt as well (its process ended).
- Per survey, kind and part at most one job is open (the unique index of the table): a second one is not queued.
  A round over everything (enqueue(single=True)) is not queued while one of its kind is open.
- A finished job stays KEEP_DAYS for Administration > Hintergrundarbeiten, then it goes (sweep).

Without BACKGROUND_QUEUE (tests, a development server without the container) the work runs at once within the
request and no row is written. The state of a job is written over connections of their own, never over the
session of the caller: its open work is neither committed nor lost with it.
"""
import os
import threading
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from flask import current_app, g
from sqlalchemy.exc import IntegrityError

from app import locks, queue_origin
from app.extensions import db
from app.models import BackgroundJob, utcnow

KEEP_DAYS = 30
PAUSE = 3                 # seconds a worker waits when nothing is to do
TEND_SECONDS = 60         # how often stale runs are looked for and old rows removed
HEARTBEAT = Path("/tmp/jobs-heartbeat")
KINDS = {}


class Kind:
    """One kind of work: `run(job)` does it. attempts: how often it is tried; waits: seconds before the second,
    third ... attempt; stale: seconds a run may go without a sign of life; quick: done within seconds, so the
    worker kept free for such work takes it; failed(job): called once when the last attempt failed; outside: the
    participants' and the interviewers' containers queue it too, so a row they wrote is carried out (app/queue_origin.py;
    every other kind runs only when the researchers' side queued it)."""

    def __init__(self, name, run, attempts=1, waits=(), stale=600, quick=False, failed=None, outside=False):
        self.name, self.run, self.attempts, self.waits = name, run, attempts, tuple(waits)
        self.stale, self.quick, self.failed, self.outside = stale, quick, failed, outside


def register(name, run, **options):
    KINDS[name] = Kind(name, run, **options)


def queued(app=None):
    """Whether the container "jobs" carries the work out (BACKGROUND_QUEUE, set in deploy/docker/compose.yaml)."""
    return bool((app or current_app).config.get("BACKGROUND_QUEUE"))


def _job(row):
    return SimpleNamespace(id=row.id, kind=row.kind, survey_id=row.survey_id, user_id=row.user_id, ref=row.ref,
                           payload=row.payload or {}, attempts=row.attempts, origin=row.origin)


def enqueue(kind, survey_id=None, user_id=None, ref="", payload=None, single=False, inline=True):
    """Leave the work for the container: True once it is queued (or, without the queue, done within this call),
    False when a job of this kind about the same part of the survey is still open.
    single: a round over everything (no survey): not queued while one of its kind is open.
    inline=False: work that must not run inside the caller (a page that only reads, a commit hook): without the
    queue it is left out, and the round that catches up does it."""
    if kind not in KINDS:
        raise KeyError(kind)
    if g.get("dry_run"):  # a dry run of a tool starts nothing (agent_tools.dry_running, API concept E6)
        return False
    if not queued():
        if not inline:
            return False
        job = SimpleNamespace(id=None, kind=kind, survey_id=survey_id, user_id=user_id, ref=ref or "",
                              payload=payload or {}, attempts=1)
        try:
            KINDS[kind].run(job)
        except Exception as e:  # noqa: BLE001 - as in the container: the kind hears of it, the page goes on
            current_app.logger.warning("Background job %s failed: %s", kind, type(e).__name__)
            if KINDS[kind].failed is not None:
                KINDS[kind].failed(job)
        return True
    if not single:
        return _insert(kind, survey_id, user_id, ref, payload, single)
    # a round over everything: the look for an open one and the insert under one lock, so that two processes at the
    # same moment do not both queue it (the unique index holds only jobs of a survey; security check 2026-12-13)
    with locks.hold(f"background-single-{kind}", wait=10) as held:
        return held and _insert(kind, survey_id, user_id, ref, payload, single)


def _insert(kind, survey_id, user_id, ref, payload, single):
    """The row of a job, unless one of the same kind is open (single) or the unique index refuses it."""
    try:
        with db.engine.begin() as connection:
            if single and connection.execute(db.select(BackgroundJob.id).where(
                    BackgroundJob.kind == kind,
                    BackgroundJob.state.in_((BackgroundJob.WAITING, BackgroundJob.RUNNING))).limit(1)).first():
                return False
            connection.execute(db.insert(BackgroundJob).values(
                kind=kind, survey_id=survey_id, user_id=user_id, ref=(ref or "")[:120], payload=payload or None,
                state=BackgroundJob.WAITING, attempts=0, created_at=utcnow()))
    except IntegrityError:
        return False
    return True


def take(quick_only=False, now=None):
    """Take the oldest waiting job that is due: its row as a job, marked "running", or None."""
    now = now or utcnow()
    names = [name for name, kind in KINDS.items() if kind.quick or not quick_only]
    if not names:
        return None
    with db.engine.begin() as connection:
        row = connection.execute(
            db.select(BackgroundJob.id).where(
                BackgroundJob.state == BackgroundJob.WAITING, BackgroundJob.kind.in_(names),
                db.or_(BackgroundJob.run_after.is_(None), BackgroundJob.run_after <= now))
            .order_by(BackgroundJob.id).limit(1).with_for_update(skip_locked=True)).first()
        if row is None:
            return None
        connection.execute(db.update(BackgroundJob).where(BackgroundJob.id == row.id).values(
            state=BackgroundJob.RUNNING, attempts=BackgroundJob.attempts + 1, started_at=now, beat_at=now))
        return _job(connection.execute(db.select(BackgroundJob).where(BackgroundJob.id == row.id)).one())


def beat(job):
    """A sign of life of a long run, so it does not count as broken off."""
    if job.id is not None:
        with db.engine.begin() as connection:
            connection.execute(db.update(BackgroundJob).where(BackgroundJob.id == job.id).values(beat_at=utcnow()))


def _done(job):
    with db.engine.begin() as connection:
        connection.execute(db.update(BackgroundJob).where(
            BackgroundJob.id == job.id, BackgroundJob.state == BackgroundJob.RUNNING).values(
                state=BackgroundJob.DONE, finished_at=utcnow(), payload=None, error=None))


def _failed(job, error, now=None):
    """One attempt failed: wait for the next one, or after the last one end the job as failed and tell its kind.
    `error` is a word for the page (the type of the exception), never a message with content."""
    now = now or utcnow()
    kind = KINDS.get(job.kind)
    last = kind is None or job.attempts >= kind.attempts
    if last:
        values = {"state": BackgroundJob.FAILED, "finished_at": now, "payload": None, "error": error[:300]}
    else:
        waits = kind.waits or (60,)
        wait = waits[min(job.attempts, len(waits)) - 1]
        values = {"state": BackgroundJob.WAITING, "run_after": now + timedelta(seconds=wait), "error": error[:300]}
    with db.engine.begin() as connection:
        changed = connection.execute(db.update(BackgroundJob).where(
            BackgroundJob.id == job.id, BackgroundJob.state == BackgroundJob.RUNNING).values(**values)).rowcount
    if last and changed and kind is not None and kind.failed is not None:
        try:
            kind.failed(job)
        except Exception:  # noqa: BLE001 - the job is ended either way
            current_app.logger.exception("Background job %s: the note of its failure failed", job.kind)
            db.session.rollback()


def run(job):
    """Carry out a taken job and write down how it ended; True when it succeeded. A job another database role
    queued runs only when its kind allows that (Kind.outside); else it ends as failed without running."""
    if not KINDS[job.kind].outside and queue_origin.foreign(getattr(job, "origin", None)):
        current_app.logger.warning("Background job %s (%s) refused: queued by the role %s", job.id, job.kind,
                                   job.origin)
        job.attempts = KINDS[job.kind].attempts  # no further attempt
        _failed(job, "origin")
        return False
    try:
        KINDS[job.kind].run(job)
    except Exception as e:  # noqa: BLE001 - whatever the work raises is a failed attempt
        db.session.rollback()
        current_app.logger.warning("Background job %s (%s) failed, attempt %s: %s", job.id, job.kind, job.attempts,
                                   type(e).__name__)
        _failed(job, type(e).__name__)
        return False
    finally:
        db.session.remove()
    _done(job)
    return True


def run_waiting(limit=100, quick_only=False):
    """Carry out what waits, one after the other; returns how many jobs were taken."""
    count = 0
    while count < limit:
        job = take(quick_only=quick_only)
        if job is None:
            break
        run(job)
        count += 1
    return count


def end_stale(now=None):
    """Runs without a sign of life for the time their kind allows: their process ended. Each counts as a failed
    attempt. Returns how many were found."""
    now = now or utcnow()
    with db.engine.begin() as connection:
        rows = connection.execute(db.select(BackgroundJob).where(BackgroundJob.state == BackgroundJob.RUNNING)).all()
    found = 0
    for row in rows:
        kind = KINDS.get(row.kind)
        limit = kind.stale if kind is not None else 600
        if row.beat_at is None or row.beat_at < now - timedelta(seconds=limit):
            _failed(_job(row), "broken off", now)
            found += 1
    return found


def sweep(now=None):
    """Finished jobs older than KEEP_DAYS go. Returns how many went."""
    now = now or utcnow()
    with db.engine.begin() as connection:
        return connection.execute(db.delete(BackgroundJob).where(
            BackgroundJob.state.in_((BackgroundJob.DONE, BackgroundJob.FAILED)),
            BackgroundJob.finished_at < now - timedelta(days=KEEP_DAYS))).rowcount


LATE = 300  # seconds a job may wait past its time before the container counts as not working (healthy)


def healthy(now=None):
    """Whether the container "jobs" does its work, for the status page (/healthz/jobs): nothing waits longer than
    LATE seconds past its time and no run has gone without a sign of life. True without the queue."""
    if not queued():
        return True
    now = now or utcnow()
    late = now - timedelta(seconds=LATE)
    with db.engine.connect() as connection:
        if connection.execute(db.select(BackgroundJob.id).where(
                BackgroundJob.state == BackgroundJob.WAITING,
                db.func.coalesce(BackgroundJob.run_after, BackgroundJob.created_at) < late).limit(1)).first():
            return False
        rows = connection.execute(db.select(BackgroundJob.kind, BackgroundJob.beat_at).where(
            BackgroundJob.state == BackgroundJob.RUNNING)).all()
    for kind, beat_at in rows:
        limit = KINDS[kind].stale if kind in KINDS else 600
        if beat_at is None or beat_at < now - timedelta(seconds=limit + LATE):
            return False
    return True


def overview(now=None):
    """For Administration > Hintergrundarbeiten: the open jobs and those that failed, newest first, and the counts.
    {"rows": [{"kind", "state", "survey_id", "seconds", "attempts", "error", "stuck"}], "running", "waiting",
    "failed", "stuck"}."""
    now = now or utcnow()
    rows = db.session.execute(db.select(BackgroundJob).where(BackgroundJob.state != BackgroundJob.DONE)
                              .order_by(BackgroundJob.id.desc()).limit(200)).scalars().all()
    out = []
    for row in rows:
        kind = KINDS.get(row.kind)
        since = row.started_at if row.state == BackgroundJob.RUNNING else (row.finished_at or row.created_at)
        stuck = row.state == BackgroundJob.RUNNING and (
            row.beat_at is None or row.beat_at < now - timedelta(seconds=kind.stale if kind else 600))
        out.append({"kind": row.kind, "state": row.state, "survey_id": row.survey_id, "attempts": row.attempts,
                    "seconds": max(0, int((now - since).total_seconds())) if since else None,
                    "error": row.error, "stuck": stuck})
    return {"rows": out, "stuck": sum(1 for r in out if r["stuck"]),
            **{state: sum(1 for r in out if r["state"] == state)
               for state in (BackgroundJob.RUNNING, BackgroundJob.WAITING, BackgroundJob.FAILED)}}


# --- the container "jobs" -------------------------------------------------------------------------------------------

def _work(app, quick_only, tend):
    """One worker: carries out what waits, for ever. `tend`: this one also looks after stale runs and old rows and
    writes the sign of life of the container."""
    tended = 0.0
    while True:
        try:
            with app.app_context():
                if tend and time.monotonic() - tended > TEND_SECONDS:
                    end_stale()
                    sweep()
                    tended = time.monotonic()
                taken = run_waiting(limit=20, quick_only=quick_only)
            if tend:
                HEARTBEAT.touch()  # storage: local (this container's heartbeat)
        except Exception:  # noqa: BLE001 - the database is away for a moment: the next round tries again
            app.logger.exception("Background jobs: a round failed")
            taken = 0
        if not taken:
            time.sleep(PAUSE)


def main():
    """`python -m app.background_jobs`: two workers in this process of its own. One takes every kind of work, the
    other only the quick kinds and the tending, so a long upload never holds up a message."""
    # each registers its kinds of work; modules with pages do it as well when create_app loads them
    from app import create_app, notify, seal  # noqa: F401

    app = create_app()
    threading.Thread(target=_work, args=(app, False, False), daemon=True, name="jobs-all").start()
    _work(app, True, True)


if __name__ == "__main__":
    if hasattr(os, "nice"):
        os.nice(5)
    # the module under its own name, where the kinds of work register themselves (this one here is "__main__")
    from app import background_jobs

    background_jobs.main()
