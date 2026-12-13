"""Large reports run in a separate process; authenticated polling/downloads keep their original route.

No cookie, key or database credential is written to the job file. The child receives its configuration/session
through stdin. Artifacts are private, short-lived, re-authorised on every read and cancelled on erasure.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext

from flask import current_app, g, has_app_context, session

from app import storage, webhooks
from app.extensions import db

TTL = 3600
JOB = re.compile(r"^[a-f0-9]{32}$")


def _read(path):
    try:
        with storage.open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with storage.open_private(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    storage.replace(tmp, path)


def _remove(path):
    try:
        storage.remove(path)
    except FileNotFoundError:
        pass


def forget(survey):
    """Cancel report workers and remove every cached response containing the erased data."""
    forget_uid(survey.uid)


def _stop(info):
    """Terminate only our positively identified Linux child, using a pidfd to avoid PID reuse."""
    from app import jobs

    if not info or not hasattr(os, "pidfd_open"):
        return
    pid, identity = info.get("pid"), info.get("identity") or {}
    if not pid or identity.get("start") is None:
        return
    try:
        fd = os.pidfd_open(pid)
        try:
            if jobs.identity(pid) != identity:
                return
            with open(f"/proc/{pid}/cmdline", "rb") as command:  # storage: local
                if b"app.report_jobs" not in command.read().split(b"\0"):
                    return
            import signal

            signal.pidfd_send_signal(fd, signal.SIGTERM)
        finally:
            os.close(fd)
    except (OSError, ProcessLookupError):
        pass  # already ended; the missing marker still prevents a late result


def forget_uid(uid):
    folder = storage.results(uid)
    if storage.isdir(folder):
        bases = {match.group(0) for name in storage.listdir(folder)
                 if (match := re.match(r"report-[a-f0-9]{64}(?=\.)", name))}
        for name in bases:
            base = os.path.join(folder, name)
            # Publication and erasure use the same lock: a finishing worker cannot revive an erased report.
            with _claim(base + ".claim"):
                _remove(base + ".run.json")
                _stop(_read(base + ".process.json"))
                for file in storage.listdir(folder):
                    if file.startswith(name + ".") and not file.endswith(".claim"):
                        try:
                            _remove(os.path.join(folder, file))
                        except PermissionError:
                            if not file.endswith(".tmp"):
                                raise
                            # Windows cannot unlink an open file; the cancelled worker removes its temp file.


def sweep():
    root = storage.results()
    if storage.isdir(root):
        for name in storage.listdir(root):
            folder = os.path.join(root, name)
            if storage.isdir(folder):
                _sweep(folder)


def _sweep(folder):
    for name in storage.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name.startswith("report-") and not name.endswith(".claim") and time.time() - storage.getmtime(path) > TTL:
                _remove(path)
        except FileNotFoundError:
            pass


def _failed(base, job):
    with _claim(base + ".claim"):
        marker = base + ".run.json"
        if (_read(marker) or {}).get("job") == job:
            _write(marker, {"job": job, "state": "failed", "started": time.time()})


@contextmanager
def _claim(path):
    from app import locks
    from app.storage_room import writing

    # Create the coordination byte under accounting, then release admission before
    # waiting for the claim: thumbnail users take claim -> admission, never the reverse.
    with writing(None, 0, check=False) if has_app_context() else nullcontext():
        with storage.open(path, "a+b") as file:
            if storage.getsize(path) == 0:
                file.write(b"0")
    with locks.hold("claim:" + locks.named(path), file=path):
        yield


def _spawn(payload):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    options = {"cwd": root, "stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS
    else:
        options["start_new_session"] = True
        place = g.get("_heavy_place")
        if place is not None:
            payload["slot_fd"] = place.file.fileno()
            fds = [place.file.fileno()]
            if place.account is not None:
                # the account's own place goes along too: it holds while the report is written, so one account does
                # not start one job after the other (security check 2026-12-13)
                payload["account_fd"] = place.account.fileno()
                fds.append(place.account.fileno())
            options["pass_fds"] = tuple(fds)
    child = subprocess.Popen([sys.executable, "-m", "app.report_jobs"], **options)
    try:
        child.stdin.write(json.dumps(payload).encode("utf-8"))
        child.stdin.close()
    except (OSError, BrokenPipeError):
        child.terminate()
        raise
    threading.Thread(target=child.wait, daemon=True, name="report-reaper").start()
    return child


def serves_participants():
    """This process also answers participants: one address for everything, or the participants' container
    (app/hosts.py). Only a researchers' container (SIDE=researcher) does not."""
    from app import hosts

    return current_app.config.get("SIDE") != hosts.RESEARCHER


def offload(survey, n):
    """Whether a report over `n` participations of the survey leaves the web process (see background). REPORT_JOB_
    THRESHOLD 0 keeps every report in the request; REPORT_JOB_COST 0 switches the estimate off."""
    threshold = int(current_app.config.get("REPORT_JOB_THRESHOLD", 5000))
    if threshold <= 0:
        return False
    if n >= threshold:
        return True
    cost = int((current_app.config.get("REPORT_JOB_COST", 50_000) if serves_participants()
                else current_app.config.get("REPORT_JOB_COST_RESEARCHER", 300_000)) or 0)
    if cost <= 0 or not n:
        return False
    from app.models import Block, Item

    items = db.session.scalar(db.select(db.func.count(Item.id)).join(Block, Block.id == Item.block_id)
                              .where(Block.survey_id == survey.id)) or 0
    return n * max(items, 1) >= cost


def _token_running(folder, principal):
    """Whether a report of this data access token is still being computed in the survey's folder: a token runs one
    job at a time, also asynchronously (Prefer: respond-async), which took no slot per token before; a script could
    start a full export with every changed query parameter (audit 2026-10-15, NB-5)."""
    for name in storage.listdir(folder):
        if name.startswith("report-") and name.endswith(".run.json"):
            info = _read(os.path.join(folder, name)) or {}
            if info.get("state") == "running" and info.get("principal") == principal \
                    and time.time() - float(info.get("started") or 0) < TTL \
                    and not _worker_dead(os.path.join(folder, name[:-len(".run.json")]), info):
                return True
    return False


def _results_bytes(folder):
    """Bytes of the finished reports kept in the survey's folder (report-*.body, kept for TTL)."""
    total = 0
    for name in storage.listdir(folder):
        if name.startswith("report-") and (name.endswith(".body") or name.endswith(".body.tmp")):
            try:
                total += storage.getsize(os.path.join(folder, name))
            except OSError:
                pass
    return total


def _worker_dead(base, info):
    """The worker of this running job has ended without a result (killed for memory, a deploy, a restart): the
    page then said "running" for an hour, and a data access token got 503 that long (code review 2026-10-15, E4).
    Only a worker this host started is judged; one of another container cannot be seen from here."""
    import socket

    from app import jobs

    process = _read(base + ".process.json")
    if not process or process.get("job", info.get("job")) != info.get("job"):
        return False
    holder = process.get("identity") or {}
    if holder.get("host") not in (None, socket.gethostname()):
        return False
    return not jobs.pid_alive(process.get("pid"), holder)


def run(payload):
    from app import create_app, heavy
    from config import Config

    base, job = payload["base"], payload["job"]
    marker = base + ".run.json"

    try:
        app = create_app(type("ReportConfig", (Config,), payload["config"]))
    except Exception:
        _failed(base, job)
        return
    app.config["RESULTS_WAIT_PAGE"] = False

    def alive():
        info = _read(marker)
        return info is not None and info.get("job") == job

    try:
        if not alive():
            return
        with app.test_request_context(payload["uri"], base_url=payload["origin"],
                                      headers=payload["headers"],
                                      environ_base={"REMOTE_ADDR": payload["remote"]}):
            session.update(payload["session"])
            g._report_worker = True
            if payload.get("slot_fd") is not None:
                # the place of this computer's CPU taken by the page that started the job (app/heavy.py)
                account = payload.get("account_fd")
                g._heavy_place = heavy._Place(None, os.fdopen(payload["slot_fd"], "a+b"),  # storage: local
                                              os.fdopen(account, "a+b") if account is not None else None)  # storage: local
            elif not heavy.hold():
                raise RuntimeError("Report capacity exhausted")
            response = app.full_dispatch_request()
            if not 200 <= response.status_code < 400:
                raise RuntimeError("Report request failed")
            tmp = base + ".body.tmp"
            try:
                with storage.open_private(tmp, "wb") as out:
                    for chunk in response.response:
                        if not alive():
                            return
                        out.write(chunk.encode("utf-8") if isinstance(chunk, str) else chunk)
                with _claim(base + ".claim"):
                    if not alive():
                        return
                    storage.replace(tmp, base + ".body")
                    _write(base + ".meta.json", {"status": response.status_code, "type": response.mimetype,
                                                  "attachment": response.headers.get("Content-Disposition"),
                                                  "location": response.headers.get("Location")})
                    _write(marker, {"job": job, "state": "done", "started": time.time()})
            finally:
                response.close()
                _remove(tmp)
            from app import quality

            quality.save_kept()  # the next report of the survey starts from these (audit 2026-10-22, G-01)
            _tell_report(app, payload["uri"])
    except Exception:
        app.logger.exception("Background report failed")
        _failed(base, job)


def _tell_report(app, uri):
    """A job of the results report is done: programs that asked for it are told ("report.ready", app/webhooks.py;
    API concept E5), without the report. Other reports run as jobs too and tell nothing."""
    from urllib.parse import urlsplit

    from werkzeug.exceptions import HTTPException

    try:
        endpoint, view_args = app.url_map.bind("localhost").match(urlsplit(uri).path)
    except HTTPException:
        return
    if endpoint in webhooks.REPORT_ENDPOINTS:
        webhooks.fire_by_id(view_args.get("survey_id"), "report.ready")


def limit_memory(megabytes):
    """The address space of a report process at most this many MB (REPORT_JOB_MEMORY_MB; Linux, 0 = no limit): an
    export of a very large survey then ends as a failed report ("try again") instead of pressing on the memory of
    the whole container (performance audit 2026-10-18, PERF-09: about 30 KB per participation). True once set."""
    try:
        megabytes = int(megabytes or 0)
    except (TypeError, ValueError):
        return False
    if megabytes <= 0 or os.name == "nt":
        return False
    import resource

    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    wanted = megabytes * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (wanted if hard == resource.RLIM_INFINITY else min(wanted, hard), hard))
    return True


if __name__ == "__main__":
    if os.name != "nt":
        os.nice(10)
    job = json.load(sys.stdin)
    limit_memory((job.get("config") or {}).get("REPORT_JOB_MEMORY_MB"))
    run(job)
