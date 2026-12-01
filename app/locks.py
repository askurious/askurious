"""Locks between requests, jobs and containers (architecture review 2026-11-29, E13, step 4).

`hold(name)` lets one holder at a time do what the name stands for (compute a dashboard state, append a piece of an
upload, admit a file to the storage room). Two kinds of lock work together:

- PostgreSQL: an advisory lock on (LOCK_KEY, a number from the name), held on a connection of its own. Every server
  and container that reaches the database sees it, also when the files lie elsewhere (storage.BACKENDS), and the
  database frees it when the holder dies.
- While the files lie on this computer's disk (the kind "local", one volume for all containers), also the lock of a
  file there (flock, LockFile on Windows). A container that still runs the code before the database lock knows only
  that one (the moment of a rolling deploy), and without PostgreSQL (SQLite, a tool outside the app) it is the only
  one. The operating
  system frees it when the holder dies, so no lock is ever left behind.

The lock files lie in the folder `.locks` beside `uploads` (or where `file` says, for a lock older code also takes)
and stay there, empty: removing a lock file while another process waits for it would let two in.
"""
import hashlib
import os
import tempfile
import time
from contextlib import contextmanager

from flask import has_app_context

from app import storage

# pg_advisory_lock key (any number; app/contact.py 4711, extensions 4712, migrations 4713, mailqueue 4714 and 4715,
# live/audience 4716)
LOCK_KEY = 4717
STEP = 0.02  # seconds between two tries while waiting


def _root():
    """The folder instance, or None outside an app (a tool, a test of a single function)."""
    try:
        return storage.root()
    except RuntimeError:
        return None


def named(path):
    """The name of a lock about a file in instance: its path below the folder, the same on every server."""
    root = _root()
    return os.path.relpath(path, root).replace(os.sep, "/") if root else os.path.abspath(path)


def ident(name):
    """The second number of the advisory lock: 32 bits of the name's hash (two names sharing it only wait for each
    other a moment, they never both hold)."""
    return int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:4], "big", signed=True)


def _lock_file(name, file):
    if file:
        return file
    root = _root()
    folder = os.path.join(root, ".locks") if root else os.path.join(tempfile.gettempdir(), "askurious-locks")
    os.makedirs(folder, exist_ok=True)  # storage: local (a lock of this computer's disk)
    return os.path.join(folder, hashlib.sha256(name.encode("utf-8")).hexdigest()[:24] + ".lock")


def _try_file(handle):
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock_file(handle):
    """Release before closing: Windows frees a lock left at closing only later, and under load the next holder then
    waited out its time (full run 2026-10-28). fcntl frees it at closing anyway."""
    if os.name == "nt":
        import msvcrt

        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:  # not held (any more): closing is enough
            pass
    handle.close()


def _database():
    """The engine when this runs against PostgreSQL in an app, else None."""
    if not has_app_context():
        return None
    from app.extensions import db

    try:
        engine = db.engine
    except (RuntimeError, KeyError):  # an app without the database (a stand-in of a child process)
        return None
    return engine if engine.dialect.name == "postgresql" else None


def _wait(deadline):
    if deadline is not None and time.monotonic() >= deadline:
        return False
    time.sleep(STEP)
    return True


class Held:
    """A lock taken with take(); release() gives it back (once)."""

    def __init__(self, name, handle, connection):
        self.name, self.handle, self.connection = name, handle, connection

    def release(self):
        from sqlalchemy import text

        connection, handle, self.connection, self.handle = self.connection, self.handle, None, None
        if connection is not None:
            try:
                connection.execute(text("SELECT pg_advisory_unlock(:key, :ident)"),
                                   {"key": LOCK_KEY, "ident": ident(self.name)})
                connection.close()
            except Exception:  # the connection broke: dropping it ends its session and so the lock
                connection.invalidate()
        if handle is not None:
            _unlock_file(handle)


def take(name, wait=None, file=None):
    """Take the lock `name`: a Held, or None when `wait` seconds passed without it (wait=None: until it is free, 0: one
    try). `file`: the path of the lock file, for a lock that older code takes on that file. Whoever holds two locks
    takes them in the same order everywhere."""
    from sqlalchemy import text

    deadline = None if wait is None else time.monotonic() + wait
    held = Held(name, None, None)
    engine = _database()
    try:
        if storage.backend().name == "local" or engine is None:  # without PostgreSQL the file is the only lock
            handle = open(_lock_file(name, file), "a+b")  # storage: local
            if os.name == "nt" and os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"0")
                handle.flush()
            while not _try_file(handle):
                if not _wait(deadline):
                    handle.close()
                    return None
            held.handle = handle
        if engine is not None:
            key = {"key": LOCK_KEY, "ident": ident(name)}
            while True:  # a connection of the pool only for each try, so that a queue of waiters does not empty it
                connection = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
                try:
                    got = connection.execute(text("SELECT pg_try_advisory_lock(:key, :ident)"), key).scalar()
                except BaseException:
                    connection.invalidate()
                    raise
                if got:
                    held.connection = connection
                    break
                connection.close()
                if not _wait(deadline):
                    held.release()
                    return None
        return held
    except BaseException:
        held.release()
        raise


@contextmanager
def hold(name, wait=None, file=None):
    """take() for a block: yields True while held, or False when `wait` passed without it."""
    held = take(name, wait=wait, file=file)
    try:
        yield held is not None
    finally:
        if held is not None:
            held.release()


def free(name, wait, file=None):
    """Wait up to `wait` seconds until nobody holds `name` (without keeping it): True when it became free."""
    held = take(name, wait=wait, file=file)
    if held is None:
        return False
    held.release()
    return True
