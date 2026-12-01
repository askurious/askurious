"""Locks between requests, jobs and containers (app/locks.py; architecture review 2026-11-29, E13, step 4): one holder
at a time, a lock of a holder that died is free again, and on PostgreSQL every server sees it in the database."""
import os
import sys
import uuid

import pytest

from app import locks
from tests.helpers.bounded_run import run


def _name():
    return "test:" + uuid.uuid4().hex


def test_one_holder_at_a_time():
    name = _name()
    first = locks.take(name)
    assert first is not None
    assert locks.take(name, wait=0) is None and locks.take(name, wait=0.1) is None
    assert not locks.free(name, 0)
    with locks.hold(name, wait=0) as got:
        assert got is False
    first.release()
    first.release()  # once is enough, a second time does nothing
    assert locks.free(name, 0)
    with locks.hold(name, wait=0) as got:
        assert got is True
        assert locks.take(name, wait=0) is None
    assert locks.free(name, 0)


def test_other_names_do_not_wait():
    a, b = locks.take(_name(), wait=0), locks.take(_name(), wait=0)
    assert a is not None and b is not None
    a.release()
    b.release()


def test_the_lock_of_a_holder_that_died_is_free(tmp_path):
    """No lock file that waits for a minute to be cleared: the operating system frees the lock with its process."""
    name = _name()
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    script = ("import os, sys\nsys.path.insert(0, sys.argv[1])\nfrom app import locks\n"
              "held = locks.take(sys.argv[2], wait=0)\nprint('held' if held else 'busy', flush=True)\nos._exit(0)\n")
    result = run([sys.executable, "-c", script, root, name], capture_output=True, text=True, timeout=60)
    assert result.stdout.strip() == "held"
    assert locks.free(name, 0)


def test_a_lock_about_a_file_is_named_below_instance(app):
    with app.app_context():
        from app import storage

        assert locks.named(storage.media("abc", "x.part")) == "uploads/abc/x.part"
        held = locks.take("test-file", file=os.path.join(storage.root(), ".storage-room-test.lock"))
        assert os.path.exists(os.path.join(storage.root(), ".storage-room-test.lock"))
        held.release()
    assert locks.named("/somewhere/x") == os.path.abspath("/somewhere/x")  # outside an app: the whole path


def test_postgresql_holds_it_in_the_database(app):
    """Every server reaching the database sees the lock, also one whose files lie elsewhere."""
    from sqlalchemy import text

    from app.extensions import db

    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            pytest.skip("advisory locks only on PostgreSQL (TEST_DATABASE_URL)")
        name = _name()
        key = {"key": locks.LOCK_KEY, "ident": locks.ident(name)}
        held = locks.take(name)
        with db.engine.connect() as other:  # another server: its own session
            assert other.execute(text("SELECT pg_try_advisory_lock(:key, :ident)"), key).scalar() is False
            held.release()
            assert other.execute(text("SELECT pg_try_advisory_lock(:key, :ident)"), key).scalar() is True
            assert locks.take(name, wait=0) is None  # the other server holds it now
            other.execute(text("SELECT pg_advisory_unlock(:key, :ident)"), key)
            other.commit()
        assert locks.free(name, 0)


def test_postgresql_alone_when_the_files_lie_elsewhere(app, monkeypatch):
    from app import storage
    from app.extensions import db

    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            pytest.skip("advisory locks only on PostgreSQL (TEST_DATABASE_URL)")
        monkeypatch.setattr(storage, "backend", lambda app=None: type("Elsewhere", (), {"name": "elsewhere"})())
        name = _name()
        held = locks.take(name)
        assert held.handle is None and held.connection is not None
        assert locks.take(name, wait=0) is None
        held.release()
        assert locks.free(name, 0)
