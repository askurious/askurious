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

Reading, writing, listing and deleting go through this module as well (``storage.open``, ``storage.listdir``,
``storage.remove`` and the others below, named like their counterparts in ``os``, ``os.path`` and ``shutil``): they
hand the call to the kind of storage of this installation (``STORAGE_BACKEND``, ``BACKENDS``). Today that is
``local``, the folder ``instance`` on this computer; another kind (a share of several servers, an object store) is a
class with the same methods, entered in ``BACKENDS``. A file only this computer means (a temporary file, a file of
the code) stays with ``os`` and carries ``# storage: local`` on its line (tests/platform/test_storage.py).
"""

import builtins
import os
import shutil

AREAS = {
    "voice": "voice answers of participants (items/voice.py)",
    "participant-files": "files and photos participants send (items/file_upload.py)",
    "interview-audio": "audio of interviews (interview/audio.py)",
    "paper-scans": "scanned paper questionnaires (paper.py)",
    "blog": "images of blog entries (blog.py)",
    "comment-shots": "screenshots of comments in the survey preview (comment_shots.py)",
    "feedback-shots": "screenshots of feedback (feedback_shots.py)",
    "security-log": "daily files of the security log (security_log.py)",
    "import_pending": "uploaded imports waiting for their confirmation (transfer.py)",
    "panel_paste": "pasted lists of a panel provider (panel/entry.py)",
    "tool-downloads": "files too large for an answer through MCP, fetched once by link (tool_downloads.py)",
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
SURVEY_AREAS = {"interview-audio": True, "paper-scans": True, "voice": False, "comment-shots": False,
                "participant-files": True}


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


# ---- the kind of storage ---------------------------------------------------------------------------------------


class LocalFiles:
    """The files lie in the folder ``instance`` of this computer (in Docker the volume shared by its containers).
    Every method is its counterpart in os, os.path or shutil, looked up at the call, so a test that replaces one of
    those replaces it here as well."""

    name = "local"

    def open(self, path, mode="r", *args, **kwargs):
        return builtins.open(path, mode, *args, **kwargs)  # storage: local

    def exists(self, path):
        return os.path.exists(path)  # storage: local

    def lexists(self, path):
        return os.path.lexists(path)  # storage: local

    def isfile(self, path):
        return os.path.isfile(path)  # storage: local

    def isdir(self, path):
        return os.path.isdir(path)  # storage: local

    def getsize(self, path):
        return os.path.getsize(path)  # storage: local

    def getmtime(self, path):
        return os.path.getmtime(path)  # storage: local

    def stat(self, path, *args, **kwargs):
        return os.stat(path, *args, **kwargs)  # storage: local

    def utime(self, path, *args, **kwargs):
        return os.utime(path, *args, **kwargs)  # storage: local

    def listdir(self, path):
        return os.listdir(path)  # storage: local

    def scandir(self, path):
        return os.scandir(path)  # storage: local

    def walk(self, path, *args, **kwargs):
        return os.walk(path, *args, **kwargs)  # storage: local

    def makedirs(self, path, mode=0o777, exist_ok=False):
        return os.makedirs(path, mode, exist_ok)  # storage: local

    def remove(self, path):
        return os.remove(path)  # storage: local

    def rmdir(self, path):
        return os.rmdir(path)  # storage: local

    def replace(self, source, target):
        return os.replace(source, target)  # storage: local

    def rename(self, source, target):
        return os.rename(source, target)  # storage: local

    def rmtree(self, path, *args, **kwargs):
        return shutil.rmtree(path, *args, **kwargs)  # storage: local

    def copyfile(self, source, target, *args, **kwargs):
        return shutil.copyfile(source, target, *args, **kwargs)  # storage: local

    def copy2(self, source, target, *args, **kwargs):
        return shutil.copy2(source, target, *args, **kwargs)  # storage: local

    def move(self, source, target, *args, **kwargs):
        return shutil.move(source, target, *args, **kwargs)  # storage: local

    def disk_usage(self, path):
        return shutil.disk_usage(path)  # storage: local

    def open_private(self, path, mode="w", **kwargs):
        """A file only this installation's user may read (0600): created anew ("w"), appended to ("a") or created
        only if it is not there yet ("x", FileExistsError otherwise); "b" for bytes."""
        flags = {"w": os.O_WRONLY | os.O_CREAT | os.O_TRUNC, "a": os.O_WRONLY | os.O_APPEND | os.O_CREAT,
                 "x": os.O_WRONLY | os.O_CREAT | os.O_EXCL}[mode.replace("b", "")]
        return os.fdopen(os.open(path, flags, 0o600), mode, **kwargs)  # storage: local

    def sync_folder(self, path):
        """Make the names in a folder durable (fsync of the folder; Windows has none)."""
        if os.name == "nt":
            return
        handle = os.open(path, os.O_RDONLY)  # storage: local
        try:
            os.fsync(handle)
        finally:
            os.close(handle)

    def local_path(self, path):
        """A path on this computer for what needs a real file (send_file, a library, a child process)."""
        return path


BACKENDS = {"local": LocalFiles}
_backends = {}


def backend(app=None):
    """The kind of storage of this installation (STORAGE_BACKEND, default local; app/factory/checks.py refuses an
    unknown one at the start). Outside an app (a script) the local folder."""
    try:
        name = _config(app).get("STORAGE_BACKEND") or "local"
    except RuntimeError:  # no app context
        name = "local"
    if name not in _backends:
        _backends[name] = BACKENDS[name]()
    return _backends[name]


# what the rest of the app calls: each hands the call to the kind of storage of this installation


def open(path, mode="r", *args, **kwargs):
    return backend().open(path, mode, *args, **kwargs)


def exists(path):
    return backend().exists(path)


def lexists(path):
    return backend().lexists(path)


def isfile(path):
    return backend().isfile(path)


def isdir(path):
    return backend().isdir(path)


def getsize(path):
    return backend().getsize(path)


def getmtime(path):
    return backend().getmtime(path)


def stat(path, *args, **kwargs):
    return backend().stat(path, *args, **kwargs)


def utime(path, *args, **kwargs):
    return backend().utime(path, *args, **kwargs)


def listdir(path):
    return backend().listdir(path)


def scandir(path):
    return backend().scandir(path)


def walk(path, *args, **kwargs):
    return backend().walk(path, *args, **kwargs)


def makedirs(path, mode=0o777, exist_ok=False):
    return backend().makedirs(path, mode, exist_ok)


def remove(path):
    return backend().remove(path)


def rmdir(path):
    return backend().rmdir(path)


def replace(source, target):
    return backend().replace(source, target)


def rename(source, target):
    return backend().rename(source, target)


def rmtree(path, *args, **kwargs):
    return backend().rmtree(path, *args, **kwargs)


def copyfile(source, target, *args, **kwargs):
    return backend().copyfile(source, target, *args, **kwargs)


def copy2(source, target, *args, **kwargs):
    return backend().copy2(source, target, *args, **kwargs)


def move(source, target, *args, **kwargs):
    return backend().move(source, target, *args, **kwargs)


def disk_usage(path):
    return backend().disk_usage(path)


def open_private(path, mode="w", **kwargs):
    return backend().open_private(path, mode, **kwargs)


def sync_folder(path):
    return backend().sync_folder(path)


def local_path(path):
    return backend().local_path(path)
