"""The pages' side of the report jobs: the decorator that hands a heavy page to a job, and the answers while it runs. The
jobs themselves: app/report_jobs.py."""
import functools
import hashlib
import json
import os
import secrets
import time
from contextlib import ExitStack
from urllib.parse import urlencode

from flask import abort, current_app, g, render_template, request, send_file, session
from flask_login import current_user

from app import report_jobs, storage
from app.extensions import db
from app.models import Response


def background(view=None, *, count=None, ready=None):
    """From REPORT_JOB_THRESHOLD participations on the view runs in a process of its own, a waiting page polls it.
    count(survey): the participations that decide it where they are not the survey's own (the merged waves: those of
    every wave, app/waves.py). ready(survey, **view_args): True when the view can answer without computing anew (kept
    results, the small codebook): then it answers in the request, whatever the size (performance audit 2026-10-18,
    PERF-03: a process of its own took 3 to 4 s for results kept already, 0.3 s in the request). In a process that
    also serves participants (SIDE not "researcher", app/hosts.py) a computation estimated at more than about a second
    (participations times elements from REPORT_JOB_COST on) leaves the process below the threshold too, so that it
    does not slow down taking part (PERF-06)."""
    if view is None:
        return lambda v: background(v, count=count, ready=ready)

    @functools.wraps(view)
    def wrapped(survey_id, *args, **kwargs):
        if g.get("_report_worker"):
            return view(survey_id, *args, **kwargs)
        if request.endpoint == "surveys.results" and request.headers.get("X-Requested-With") == "fetch" \
                and any(request.args.get(name) for name in ("hb_part", "lc_part", "omega_part", "sim_part")):
            # These endpoints already use background estimation/status protocols; their callers
            # expect a fragment/JSON, not a second waiting page.
            return view(survey_id, *args, **kwargs)
        from app.surveys.base import get_survey

        survey = get_survey(survey_id)  # checks current permissions on every poll/download
        if "kind" in kwargs and kwargs["kind"] not in ("data", "codebook"):
            abort(404)
        n = count(survey) if count else \
            db.session.scalar(db.select(db.func.count(Response.id)).filter_by(survey_id=survey.id))
        if not request.args.get("_report_job"):
            if not report_jobs.offload(survey, n):
                return view(survey_id, *args, **kwargs)
            if ready is not None and ready(survey, **kwargs):
                return view(survey_id, *args, **kwargs)
        if request.endpoint == "surveys.results" and not survey.can(current_user, "editor") \
                and (request.args.get("nur_var") or request.args.get("durchgang")):
            abort(403)
        return _response(survey)
    return wrapped


def api_response(survey, token_id):
    """Machine clients keep their existing 200/download contract while the computation runs separately."""
    if g.get("_report_worker") or g.get("agent_job"):  # the job itself (here, or agent_tools.start_data_job)
        return None
    count = db.session.scalar(db.select(db.func.count(Response.id)).filter_by(survey_id=survey.id))
    if not request.args.get("_report_job") and not report_jobs.offload(survey, count):
        return None
    from app import heavy

    # All workers/containers share these slots; a token cannot occupy the whole pool.
    # Acquire without waiting: requests queued for admission would themselves consume threads.
    asynchronous = "respond-async" in {part.strip().lower() for part in request.headers.get("Prefer", "").split(",")}
    with ExitStack() as slots:
        if not asynchronous:
            token_key = hashlib.sha256(str(token_id).encode()).hexdigest()
            for namespace, count in (("report-api-token-" + token_key, 1),
                                     ("report-api-wait", min(8, max(1, int(current_app.config.get("REPORT_API_WAITERS", 4)))))):
                try:
                    slot = heavy._shared_slot(count, 0, namespace=namespace)
                except OSError:
                    current_app.logger.exception("Report API slots unavailable")
                    return heavy.busy()
                if slot is None:
                    return heavy.busy()
                slots.callback(slot.close)
        return _api_poll(survey, token_id, asynchronous)


def _api_poll(survey, token_id, asynchronous):
    deadline = time.monotonic() + min(30, max(0, float(current_app.config.get("REPORT_JOB_WAIT", 10))))
    job = None
    while True:
        response = current_app.make_response(_response(survey, principal=f"api:{token_id}", machine=True, job_override=job))
        if response.status_code != 202:
            return response
        job = response.headers["X-Report-Job"]
        if asynchronous:
            pairs = [(k, v) for k, values in request.args.lists() if k != "_report_job" for v in values]
            response.headers["Location"] = request.path + "?" + urlencode(pairs + [("_report_job", job)])
            response.headers["Preference-Applied"] = "respond-async"
            return response
        response.close()
        if time.monotonic() >= deadline:
            from app import heavy

            return heavy.busy()
        time.sleep(min(.5, max(0, deadline - time.monotonic())))


def _response(survey, principal=None, machine=False, job_override=None):
    # One active job per user and exact view; neither another user nor a changed URL can retrieve it.
    pairs = [(k, v) for k, values in request.args.lists() if k != "_report_job" for v in values]
    uri = request.path + ("?" + urlencode(pairs) if pairs else "")
    from app.lang import current

    principal = current_user.id if principal is None else principal
    # the role in the survey belongs to the view: what a report shows depends on it (free texts, moderated
    # questions), so a lower role after a change never gets the report made for the higher one
    role = g.get("survey_role")
    key = hashlib.sha256(json.dumps([principal, uri, request.host, current(), role]).encode()).hexdigest()
    folder = storage.results(survey.uid)
    storage.makedirs(folder, mode=0o700, exist_ok=True)
    report_jobs._sweep(folder)
    base = os.path.join(folder, "report-" + key)
    with report_jobs._claim(base + ".claim"):
        return _response_locked(survey, pairs, uri, base, machine, job_override, str(principal))


def _response_locked(survey, pairs, uri, base, machine=False, job_override=None, principal=None):
    marker = base + ".run.json"
    info = report_jobs._read(marker)
    if info and info.get("state") == "running" and report_jobs._worker_dead(base, info):
        info = {**info, "state": "failed"}
        report_jobs._write(marker, info)
    job = job_override or request.args.get("_report_job")
    if job:
        if not report_jobs.JOB.fullmatch(job) or info is None or info.get("job") != job:
            abort(410)
        if info["state"] == "failed":
            if machine:
                from app import heavy

                return heavy.busy()
            return render_template("surveys/report_failed.html", survey=survey, retry=uri), 503
        meta = report_jobs._read(base + ".meta.json")
        if meta and info["state"] == "done" and storage.isfile(base + ".body"):
            if not machine and request.headers.get("X-Report-Poll") == "1":
                return "", 204, {"X-Report-Ready": "1", "Cache-Control": "no-store"}
            response = send_file(base + ".body", mimetype=meta["type"], conditional=False)
            response.status_code = meta["status"]
            if meta.get("attachment"):
                response.headers["Content-Disposition"] = meta["attachment"]
            if meta.get("location"):
                response.headers["Location"] = meta["location"]
            response.headers.update({"Cache-Control": "no-store", "X-Report-Ready": "1"})
            return response
    elif not info or info["state"] != "running":
        from app import heavy, media

        folder = os.path.dirname(base)
        if machine and report_jobs._token_running(folder, principal):
            return heavy.busy()
        try:
            # the reports kept for an hour count against the survey's and the account's room, like its files
            # (audit 2026-10-15, NB-5): a new one starts only while they fit
            media.check_room(survey, report_jobs._results_bytes(folder))
        except media.StorageFull as e:
            return str(e), 507, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}
        if not heavy.hold(wait=0):
            return heavy.busy()
        info = {"job": secrets.token_hex(16), "state": "running", "started": time.time(), "principal": principal}
        # Claim atomically: simultaneous clicks must not start duplicate workers.
        if storage.exists(marker):
            report_jobs._remove(marker)
        try:
            f = storage.open_private(marker, "x", encoding="utf-8")
        except FileExistsError:
            info = report_jobs._read(marker)
            if info is None:
                return render_template("surveys/report_failed.html", survey=survey, retry=uri), 503
        else:
            with f:
                json.dump(info, f)
            config = {}
            for name, value in current_app.config.items():
                try:
                    json.dumps(value)
                except (TypeError, ValueError):
                    continue
                config[name] = value
            payload = {"config": config, "base": base, "job": info["job"], "uri": uri,
                       "origin": request.host_url, "session": dict(session),
                       "headers": {name: request.headers[name] for name in ("User-Agent", "Accept-Language", "Authorization", "X-Requested-With")
                                   if name in request.headers}, "remote": request.remote_addr}
            try:
                child = report_jobs._spawn(payload)
                if child is not None:
                    from app import jobs

                    report_jobs._write(base + ".process.json", {"pid": child.pid, "identity": jobs.identity(child.pid),
                                                    "job": info["job"]})
                if os.name == "nt":
                    # Linux passes the locked descriptor to the child. Windows workers acquire their own
                    # slot once started; release this reservation before a machine client waits for them.
                    heavy.release()
            except OSError:
                report_jobs._write(marker, {**info, "state": "failed"})
                return render_template("surveys/report_failed.html", survey=survey, retry=uri), 503
    url = uri + ("&" if pairs else "?") + "_report_job=" + info["job"]
    if machine or request.headers.get("X-Report-Poll") == "1":
        return "", 202, {"Retry-After": "1", "Cache-Control": "no-store", "X-Report-Job": info["job"]}
    return render_template("surveys/report_wait.html", survey=survey, poll=url,
                           download=request.endpoint != "surveys.results"), 202
