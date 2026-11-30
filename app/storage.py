"""Where the files of this installation lie (architecture review 2026-11-29, E13).

All app containers share the folder ``instance`` (in Docker the volume of that name). Besides the database it is the
second place of state: uploaded media, computed results, audio, scans, logs, markers of running work. This module is
the one place that knows where each part of it lies; every other module asks here instead of reading
``UPLOAD_FOLDER`` itself (tests/platform/test_storage.py). A second server or another kind of storage then changes
this module, not forty others.

The folder ``instance`` (``UPLOAD_FOLDER`` is its part ``uploads``):

- ``uploads/<survey uid>/``: media of a survey (images, files of elements, ink and notes of live sessions)
- ``uploads/hb/<survey uid>/``: computed results of a survey (estimations, boards, tables, export tables) and
  ``uploads/hb/_slots``, ``_remote``, ``_heavy``: places and markers of running computations
- ``uploads/progress``, ``uploads/snapshots``, ``uploads/cleanup``, ``uploads/ai-budget``, ``uploads/_org_<id>``
- beside ``uploads``: the areas of ``AREAS``

Each function takes ``app`` for the callers outside a request (a background process, a job); without it the current
app is meant.
"""

import os

AREAS = {
    "voice": "voice answers of participants (items/voice.py)",
    "interview-audio": "audio of interviews (interview/audio.py)",
    "paper-scans": "scanned paper questionnaires (paper.py)",
    "blog": "images of blog entries (blog.py)",
    "comment-shots": "screenshots of comments in the survey preview (comment_shots.py)",
    "feedback-shots": "screenshots of feedback (feedback_shots.py)",
    "security-log": "daily files of the security log (security_log.py)",
    "import_pending": "uploaded imports waiting for their confirmation (transfer.py)",
    "panel_paste": "pasted lists of a panel provider (panel/entry.py)",
}


def _config(app=None):
    if app is None:
        from flask import current_app

        app = current_app
    return app.config


def uploads(*parts, app=None):
    """The folder ``uploads`` or a path inside it."""
    return os.path.join(_config(app)["UPLOAD_FOLDER"], *parts)


def results(*parts, app=None):
    """The folder of the computed results (``uploads/hb``) or a path inside it; ``results(uid)`` is that of a survey,
    removed with the survey (lifecycle.survey_folders)."""
    return uploads("hb", *parts, app=app)


def media(uid, *parts, app=None):
    """The folder of the media of a survey or a file in it."""
    return uploads(uid, *parts, app=app)


def root(app=None):
    """The folder ``instance`` itself: where the shared locks lie and whose disk is measured."""
    return os.path.dirname(_config(app)["UPLOAD_FOLDER"])


def area(name, *parts, app=None):
    """One of the ``AREAS`` beside ``uploads`` or a path inside it."""
    if name not in AREAS:
        raise KeyError(f"unknown storage area {name!r} (app/storage.py, AREAS)")
    return os.path.join(root(app), name, *parts)


# the areas that hold a folder per survey (named by its uid), removed with the survey; True: counted against the
# storage a survey may take (storage_usage: what researchers upload or record, not what participants send or the
# app computes)
SURVEY_AREAS = {"interview-audio": True, "paper-scans": True, "voice": False, "comment-shots": False}


def survey_folders(uid, app=None, counted=False):
    """Every folder of a survey's files: its media, saved states (they hold all answers), computed results (utilities
    per participation id), recordings of interviews, scanned paper sheets, voice messages of participants and
    screenshots of testers' comments. counted: only those counted against its storage (media, recordings, scans)."""
    folders = [media(uid, app=app)]
    if not counted:
        folders += [uploads("snapshots", uid, app=app), results(uid, app=app)]
    return folders + [area(name, uid, app=app) for name, count in SURVEY_AREAS.items() if count or not counted]


def counted_areas(app=None):
    """The areas beside uploads whose survey folders count against the storage a survey may take."""
    return [area(name, app=app) for name, count in SURVEY_AREAS.items() if count]


def configured(app=None):
    """Whether this app has a folder for its files at all (a bare test app may not)."""
    return bool(_config(app).get("UPLOAD_FOLDER"))
