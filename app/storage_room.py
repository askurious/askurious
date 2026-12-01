"""Serialize quota admission and durable writes on the shared instance filesystem.

One holder at a time, through app/locks.py: the advisory lock of PostgreSQL for every server and container, and
while the files are local the file lock .storage-room.lock that containers mounting the same instance folder share.
Dirty inventory and outstanding reservations are persisted before writing. Closed file changes update the
inventory; after a crash the next owner rebuilds from actual files. Unknown writers retain physical counting.
The database and the OS release the lock on process death. Do not hold it while decoding images or doing network work.
"""
import errno
import functools
import os
import threading
from contextlib import contextmanager

from flask import has_app_context

from app import locks, storage, storage_usage
from app.lang import de_en

_held = threading.local()
WAIT = 30  # seconds a writer waits for the storage room before "Gerade werden viele Dateien gespeichert"


class StorageFull(ValueError):
    """Capacity is unavailable; existing upload handlers catch ValueError, other routes receive a clear 507."""


def register(app):
    def full(error):
        from flask import Response

        return Response(str(error), status=507, mimetype="text/plain", headers={"Cache-Control": "no-store"})

    app.register_error_handler(StorageFull, full)


@contextmanager
def writing(survey, size, check=True):
    from app import media

    root = storage.root()
    storage.makedirs(root, exist_ok=True)
    key = os.path.realpath(root)  # storage: local (the name of the folder, no access)
    active = getattr(_held, "roots", set())
    room = None
    if key not in active:
        room = locks.take("storage-room", wait=WAIT, file=os.path.join(root, ".storage-room.lock"))
        if room is None:
            raise StorageFull(de_en("Gerade werden viele Dateien gespeichert. Bitte in einem Moment erneut versuchen.",
                                   "Many files are being stored right now. Please try again in a moment."))
        _held.roots = active | {key}
    frame = None
    try:
        storage_usage.start_scope()
        uid = getattr(survey, "uid", None)
        frame = storage_usage.push(uid, size)
        if check:
            media.check_room(survey, size)
        yield
    except OSError as error:
        if error.errno in (errno.ENOSPC, errno.EDQUOT):
            raise StorageFull(de_en("Auf dem Server ist gerade kein Platz für weitere Dateien. Bitte später erneut versuchen "
                                    "oder an einen Admin der Plattform wenden.",
                                    "There is no room for further files on the server right now. Please try again later "
                                    "or contact a platform admin.")) from error
        raise
    finally:
        if frame is not None:
            storage_usage.pop(frame)
        if room is not None:
            try:
                storage_usage.finish()
            finally:
                _held.roots = active
                room.release()


def held():
    return os.path.realpath(storage.root()) in getattr(_held, "roots", set())  # storage: local (only the name)


def tracked(function):
    """Small file mutations without upload admission; the audit hook records their actual paths."""
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        if not has_app_context():
            return function(*args, **kwargs)
        with writing(None, 0, check=False):
            return function(*args, **kwargs)
    return wrapped


@tracked
def remove_file(path):
    storage.remove(path)


@tracked
def remove_tree(path, **kwargs):

    storage.rmtree(path, **kwargs)
