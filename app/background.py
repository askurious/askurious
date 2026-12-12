"""What runs in the background right now, read in one place for Administration > Hintergrundarbeiten (architecture
review 2026-11-29, E7, step 1). Each kind of work keeps its own state, and this module only reads it:

- estimations (app/jobs.py): the markers `<name>.run.json` in the survey's folder hb/<uid>/, with a sign of life;
- large reports (app/report_jobs.py): the markers `report-<key>.run.json` in the same folder;
- mails that wait (app/mailqueue.py, table mail_outbox) and account requests (app/account_jobs.py, table account_job);
- transcriptions (app/interview/transcribe.py): the state in the row of the interview;
- the jobs of the container "jobs" (app/background_jobs.py, table background_job): open ones and those that failed.

Nothing here starts, stops or repairs anything: the rescue stays with each kind (jobs.settle, report_jobs,
housekeeping). A row names the survey and the kind of work, never an address, a text or an answer.
"""
import os
import time
from datetime import datetime

from flask import current_app

from app import storage

# an estimation: its file name says what is computed (the names the callers of jobs.start give their paths)
ESTIMATION_PARTS = (("sem_power", "power"), ("sem", "sem"), ("panel", "panel"), (".lc.", "segments"),
                    (".ww.", "interactions"), ("omega", "omega"))


# folders beside those of the surveys (compute._folder, heavy, maxdiff_hb slots). By name, not by their first
# character: the uid of a survey may begin with "_" as well (secrets.token_urlsafe)
NOT_SURVEYS = ("_remote", "_heavy", "_slots")


def _read(path):
    from app import maxdiff_hb

    return maxdiff_hb._read(path)


def _folders():
    """(uid, folder) of every survey folder with background files."""
    root = storage.results()
    try:
        names = sorted(storage.listdir(root))
    except OSError:
        return []
    return [(name, os.path.join(root, name)) for name in names
            if name not in NOT_SURVEYS and storage.isdir(os.path.join(root, name))]


def _seconds_since(moment, now):
    """Seconds from an ISO time of a marker until now; None when it cannot be read."""
    try:
        return max(0, int((now - datetime.fromisoformat(moment)).total_seconds()))
    except (TypeError, ValueError):
        return None


def estimation_kind(name):
    """The kind of estimation a marker's file name stands for: a key of estimation_label."""
    for part, kind in ESTIMATION_PARTS:
        if part in name:
            return kind
    return "hb"


def estimations(now=None):
    """The estimations with a marker "running": [{"uid", "kind", "seconds", "silent", "progress", "remote", "stuck"}].
    stuck: no sign of life for maxdiff_hb.STALE_HEARTBEAT seconds (the page of the analysis will take it as broken
    off the next time it is opened, jobs.settle)."""
    from app import maxdiff_hb

    now = now or maxdiff_hb._now()
    rows = []
    for uid, folder in _folders():
        try:
            names = sorted(storage.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".run.json") or name.startswith("report-"):
                continue
            marker = _read(os.path.join(folder, name))
            if not isinstance(marker, dict) or marker.get("state") != "running":
                continue
            silent = _seconds_since(marker.get("beat") or marker.get("started"), now)
            rows.append({"uid": uid, "kind": estimation_kind(name), "seconds": _seconds_since(marker.get("started"), now),
                         "silent": silent, "progress": marker.get("progress"), "remote": bool(marker.get("remote")),
                         "stuck": silent is None or silent > maxdiff_hb.STALE_HEARTBEAT})
    return rows


def reports(now=None):
    """The large reports with a marker "running": [{"uid", "seconds", "stuck"}]. stuck: older than the hour after
    which report_jobs.sweep removes what is left of a report."""
    from app import report_jobs

    now = now or time.time()
    rows = []
    for uid, folder in _folders():
        try:
            names = sorted(storage.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not (name.startswith("report-") and name.endswith(".run.json")):
                continue
            info = _read(os.path.join(folder, name))
            if not isinstance(info, dict) or info.get("state") != "running":
                continue
            try:
                seconds = max(0, int(now - float(info.get("started") or 0)))
            except (TypeError, ValueError):
                seconds = None
            rows.append({"uid": uid, "seconds": seconds, "stuck": seconds is None or seconds > report_jobs.TTL})
    return rows


def mails(now=None):
    """Mails that wait in mail_outbox: {"waiting", "retried", "seconds"} (seconds: how long the oldest waits)."""
    from app.extensions import db
    from app.models import MailOutbox, utcnow

    now = now or utcnow()
    waiting, retried, oldest = db.session.execute(
        db.select(db.func.count(MailOutbox.id), db.func.count(db.case((MailOutbox.attempts > 0, 1))),
                  db.func.min(MailOutbox.created_at)).where(MailOutbox.sent_at.is_(None))).one()
    return {"waiting": waiting or 0, "retried": retried or 0, "seconds": _age(oldest, now)}


def account_requests(now=None):
    """Requests of app/account_jobs.py that wait: {"waiting", "seconds"}."""
    from app.extensions import db
    from app.models import AccountJob, utcnow

    now = now or utcnow()
    waiting, oldest = db.session.execute(db.select(db.func.count(AccountJob.id), db.func.min(AccountJob.created_at))).one()
    return {"waiting": waiting or 0, "seconds": _age(oldest, now)}


def _age(moment, now):
    if moment is None:
        return None
    if moment.tzinfo is None and now.tzinfo is not None:
        moment = moment.replace(tzinfo=now.tzinfo)
    elif moment.tzinfo is not None and now.tzinfo is None:
        moment = moment.replace(tzinfo=None)
    return max(0, int((now - moment).total_seconds()))


def transcriptions(transcribe):
    """Interviews whose transcription is marked "running": [{"survey_id", "seconds", "stuck"}]. stuck: without a
    sign of life for transcribe.STALE_BEAT seconds (the housekeeping takes it up again, resume_stale).
    transcribe: app/interview/transcribe.py, handed in by the page, since it has routes and this module has none
    (tests/platform/test_layers.py)."""
    from app.extensions import db, json_given
    from app.models import Response, Survey, utcnow

    now = utcnow()
    rows = []
    found = db.session.scalars(db.select(Response).join(Survey, Survey.id == Response.survey_id)
                               .where(json_given(Survey.interview), Response.interview.isnot(None))).all()
    for row in found:
        st = transcribe.state(row)
        if st.get("state") != "running":
            continue
        try:
            started = datetime.fromisoformat(st.get("started"))
            seconds = _age(started, now)
        except (TypeError, ValueError):
            seconds = None
        rows.append({"survey_id": row.survey_id, "seconds": seconds, "stuck": not transcribe.running(row)})
    return rows


def _titles(rows):
    """Puts "survey" (the title, or None for a folder without a survey) and "code" on rows with "uid" or
    "survey_id". Surveys their researchers keep out of the admins' overview (Survey.admin_hidden) are not named."""
    from app.extensions import db
    from app.models import Survey

    uids = {r["uid"] for r in rows if r.get("uid")}
    ids = {r["survey_id"] for r in rows if r.get("survey_id")}
    found = []
    if uids:
        found += db.session.scalars(db.select(Survey).where(Survey.uid.in_(uids))).all()
    if ids:
        found += db.session.scalars(db.select(Survey).where(Survey.id.in_(ids))).all()
    by_uid, by_id = {s.uid: s for s in found}, {s.id: s for s in found}
    for r in rows:
        survey = by_uid.get(r.get("uid")) or by_id.get(r.get("survey_id"))
        hidden = bool(survey is not None and getattr(survey, "admin_hidden", False))
        r["survey"] = None if survey is None or hidden else survey.title
        r["code"] = None if survey is None or hidden else survey.code
        r["hidden"] = hidden
    return rows


def overview(transcribe):
    """Everything the page shows: the rows of each kind of work with their survey, and the counts.
    transcribe: app/interview/transcribe.py (see transcriptions)."""
    from app import background_jobs, containers

    app = current_app
    parts = {"estimations": _titles(estimations()), "reports": _titles(reports()),
             "transcriptions": _titles(transcriptions(transcribe)) if app.config.get("TRANSCRIBE_URL") else []}
    out = {key: {"rows": rows, "running": len(rows), "stuck": sum(1 for r in rows if r["stuck"])}
           for key, rows in parts.items()}
    out["mails"], out["account_requests"] = mails(), account_requests()
    # the jobs pages left behind (messages to Slack, automatic uploads to Coscine): open ones and failed ones
    out["jobs"] = background_jobs.overview()
    _titles([r for r in out["jobs"]["rows"] if r["survey_id"]])
    out["jobs"]["queued"] = background_jobs.queued()
    stats = containers.overview(app.config.get("CONTAINER_STATS"), only=("housekeeping", "jobs"))
    found = {row.get("service"): row for row in stats["rows"]}
    out["housekeeping"] = found.get("housekeeping") if stats["containers"] else None
    out["jobs_container"] = found.get("jobs") if stats["containers"] else None
    out["containers"] = stats["containers"]
    return out
