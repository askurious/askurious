"""Where the estimations keep their results and the markers of their runs, and how a run writes them.

Every estimation that runs on request (HB of MaxDiff, CBC, ACBC, CVA and paired comparisons, latent classes, the SEM
jobs, the panel models, the omega bootstrap) keeps its result as a JSON file in the survey's results folder
(storage.results) beside a marker file of a running, failed or aborted run. This module knows those files, the places
of the server for estimations (HB_PARALLEL) and the run that writes them (estimate_and_store); app/jobs.py claims and
starts runs and reads their state, app/results_store.py says whether a stored result still fits the data. Formerly
part of app/maxdiff_hb.py (design pattern review 2026-12-18, E4).
"""
import contextlib
import json
import os
import threading
import time
import traceback
from datetime import datetime, timezone

from app import storage

STALE_HEARTBEAT = 300   # seconds without a sign of life: the run is taken as aborted


def folder(item, app=None):
    return storage.results(item.block.survey.uid, app=app)  # removed with the survey (lifecycle.delete)


def paths(item, app=None):
    """The result file of the question's estimation and the marker file of its run."""
    d = folder(item, app)
    pair = os.path.join(d, f"item_{item.id}.json"), os.path.join(d, f"item_{item.id}.run.json")
    _adopt_old_result(item, pair[0], app)
    return pair


def _adopt_old_result(item, path, app=None):
    """Results used to lie under the survey's number. Move this question's result to the survey's own folder,
    unless it is older than the survey: then a deleted survey with the same number left it."""

    survey = item.block.survey
    old = storage.results(f"survey_{survey.id}", f"item_{item.id}.json", app=app)
    try:
        if storage.exists(path) or not storage.isfile(old):
            return
        if datetime.fromtimestamp(storage.getmtime(old), timezone.utc).replace(tzinfo=None) >= survey.created_at:
            storage.makedirs(os.path.dirname(path), exist_ok=True)
            storage.replace(old, path)
    except OSError:
        pass


def write(path, data, make=True):
    """Write the JSON file at once for every reader; make=False: not into a folder that is gone (a run whose survey
    was deleted meanwhile, C3), FileNotFoundError then."""
    if make:
        storage.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with storage.open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    storage.replace(tmp, path)  # readers never see half a file


def read(path):
    try:
        with storage.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load(item):
    """The stored result of the question, read once per request (performance audit 2026-10-06, P6: the results page
    asked for it up to five times, at 6 MB of JSON with 5000 persons). Keyed by the file's time and size, so a result
    written in between (HB_SYNC) is read anew. Shared within the request: callers must not change it."""
    from flask import g, has_request_context

    path = paths(item)[0]
    if not has_request_context():
        return read(path)
    try:
        st = storage.stat(path)
    except OSError:
        return None
    cache = g.setdefault("_hb_load", {})
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in cache:
        cache[key] = read(path)
    return cache[key]


def now():
    return datetime.now(timezone.utc)


SLOT_POLL = 1  # seconds between two looks for a free place while an estimation waits


def slot_folder(app):
    return storage.results("_slots", app=app)


def take_slot(app):
    """A free place among the HB_PARALLEL estimations of the whole server (security audit 2026-10-04, H3), or None:
    every one keeps a processor core busy for up to minutes, and the web requests of all surveys run in the same
    processes. The places are the files hb/_slots/<n>.lock under an exclusive lock of the operating system, so they
    count over every server process (gunicorn runs several; a semaphore of one process let each of them start
    HB_PARALLEL; audit 2026-10-06, P7), and a process that dies gives its place back by itself. HB, LC and the
    conjoint estimation share them. Returns the open file that holds the place (free_slot)."""
    limit = max(1, int(app.config.get("HB_PARALLEL", 2) or 1))
    folder = slot_folder(app)
    storage.makedirs(folder, exist_ok=True)
    for n in range(limit):
        f = storage.open(os.path.join(folder, f"{n}.lock"), "a+b")
        if lock_file(f):
            return f
        f.close()
    return None


def lock_file(f):
    """An exclusive lock on the file without waiting: True if this open file holds it now. Two files opened
    separately exclude each other also within one process (flock, and LockFile on Windows)."""
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def free_slot(f):
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    finally:
        f.close()  # closing also ends a flock


BEAT_EVERY = 30  # seconds: the sign of life of a run between two progress steps (C1: long steps without a tick, a
#                  process at nice 19 on busy cores)


class Cancelled(Exception):
    """The run's marker is gone (a cleanup stopped it: erasure, retention, the survey deleted) or belongs to another
    run: it stops and writes nothing (code review 2026-10-07, C3)."""


def _wait_for_slot(app, put):
    """Wait for a free place of the server (take_slot), with a sign of life every 10 seconds (STALE_HEARTBEAT)."""
    beat = time.monotonic()
    while True:
        time.sleep(SLOT_POLL)
        slot = take_slot(app)
        if slot is not None:
            return slot
        if time.monotonic() - beat >= 10:
            beat = time.monotonic()
            put(beat=now().isoformat())


def estimate_and_store(app, item_ref, inp, pool, runner):
    """runner: the estimation function of the model (compute.runner).
    The run marks the marker as its own (a token); every later write checks it is still its own and the folder still
    there, and the result is written only then (C3). A thread beats every BEAT_EVERY seconds (C1)."""
    import secrets

    result_path, marker_path = item_ref
    token = secrets.token_hex(8)
    marker = {"state": "running", "started": now().isoformat(), "beat": now().isoformat(), "progress": 0.0,
              "key": inp["key"], "pool": pool, "run": token}
    lock = threading.Lock()
    state = {"taken": False, "done": False}

    def own():
        current = read(marker_path)
        if current is None:
            return storage.exists(marker_path)  # there but not readable this moment: still taken as its own
        return current.get("run") == token or (not state["taken"] and "run" not in current)

    def put(**changes):
        with lock:
            if state["done"]:
                return
            if not own():
                raise Cancelled()
            marker.update(changes)
            try:
                write(marker_path, marker, make=False)
            except FileNotFoundError as e:
                raise Cancelled() from e
            state["taken"] = True

    def progress(fraction):
        put(progress=round(fraction, 3), beat=now().isoformat())

    stop = threading.Event()

    def heartbeat():
        while not stop.wait(BEAT_EVERY):
            try:
                put(beat=now().isoformat())
            except Cancelled:
                return
            except OSError:
                pass

    slot = None
    try:
        put()  # this run takes the marker that claim (or a rescue) wrote
        slot = take_slot(app)
        if slot is None:
            put(queued=True)  # the page says so at once
            slot = _wait_for_slot(app, put)
            marker.pop("queued", None)
            put(beat=now().isoformat())
        threading.Thread(target=heartbeat, daemon=True, name="hb-beat").start()
        result = runner(inp, progress)
        result.update(pool=pool, created=now().isoformat())
        with lock:
            state["done"] = True
            if not own():
                raise Cancelled()
            try:
                write(result_path, result, make=False)  # not into a folder a cleanup removed meanwhile
            except FileNotFoundError as e:
                raise Cancelled() from e
    except Cancelled:
        app.logger.info("Estimation stopped: its marker was removed or taken by another run")
        return
    except Exception as e:  # noqa: BLE001 -- any failure is shown on the results page, not a silent death
        app.logger.error("HB estimation failed: %s", traceback.format_exc())
        with lock:
            state["done"] = True
            if own():
                with contextlib.suppress(OSError):
                    write(marker_path, {**marker, "state": "error", "message": f"{type(e).__name__}: {e}"},
                          make=False)
        return
    finally:
        stop.set()
        if slot is not None:
            free_slot(slot)
    remove(marker_path)  # done; a marker already gone is no error (C4)


def remove(path):
    """Remove a file of an estimation; one already gone is no error."""
    with contextlib.suppress(OSError):
        storage.remove(path)

