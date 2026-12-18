"""The parts of app/estimate.py that run in the process of an estimation or decide whether one starts: the job file
taken and removed, the probe, the priority, the fallbacks when no process can start (code quality review 2026-12-02,
E12: the process side is never measured in the suite, because it runs in a process of its own)."""
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from app import compute, estimate, estimate_store, jobs, storage


def test_no_python_of_its_own_means_no_process(monkeypatch):
    monkeypatch.setattr(estimate.sys, "executable", "C:/server/passenger.exe")
    assert estimate._python() is None
    with pytest.raises(OSError, match="no Python interpreter"):
        estimate._spawn(["x"])


def test_start_falls_back_to_the_thread(app, tmp_path, monkeypatch):
    paths = (str(tmp_path / "result.json"), str(tmp_path / "marker.json"))
    app.config["ESTIMATE_PROCESS"] = False
    assert estimate.start(app, "maxdiff", paths, {"key": "k"}, "real") is False      # switched off
    app.config["ESTIMATE_PROCESS"] = True

    def refused(args):
        raise OSError("not here")

    monkeypatch.setattr(estimate, "_spawn", refused)
    with app.app_context():
        assert estimate.start(app, "maxdiff", paths, {"key": "k"}, "real") is False   # no process: the thread
    assert not os.path.exists(estimate.job_path(paths))                               # its job file is gone again


def test_remove_ignores_a_file_that_is_gone(tmp_path):
    estimate._remove(str(tmp_path / "never-written.json"))                            # no error


def test_rescue_leaves_markers_that_need_none(app, tmp_path):
    paths = (str(tmp_path / "result.json"), str(tmp_path / "marker.json"))
    with app.app_context():
        assert estimate.rescue(paths, None) is None
        running = {"state": "running"}
        assert estimate.rescue(paths, running) is running                             # not aborted
        aborted = {"state": "aborted"}
        assert estimate.rescue(paths, aborted) is aborted                             # no job file left
        with open(estimate.job_path(paths), "w", encoding="utf-8") as f:
            f.write("")                                                               # a job file without content
        assert estimate.rescue(paths, aborted) is aborted
        assert not os.path.exists(estimate.job_path(paths))                           # taken and removed


def test_priority_where_the_system_refuses(monkeypatch):
    def refused(n):
        raise OSError("no")

    monkeypatch.setattr(estimate.os, "nice", refused, raising=False)
    assert estimate.lower_priority() is False
    assert estimate.priority() is None


def test_priority_where_there_is_nice(monkeypatch):
    calls = []

    def nice(n):
        calls.append(n)
        return 5

    monkeypatch.setattr(estimate.os, "nice", nice, raising=False)
    assert estimate.lower_priority() is True
    assert calls == [0, 14]                                                           # from 5 up to 19
    assert estimate.priority() == 5


def test_priority_without_nice_off_windows(monkeypatch):
    monkeypatch.delattr(estimate.os, "nice", raising=False)
    monkeypatch.setattr(estimate.os, "name", "posix")
    assert estimate.lower_priority() is False
    assert estimate.priority() is None


def test_probe_start_that_cannot_spawn(app, monkeypatch):
    def refused(args):
        raise OSError("no processes on this host")

    monkeypatch.setattr(estimate, "_spawn", refused)
    with app.app_context():
        assert estimate.start_probe(app) == "no processes on this host"
        assert not os.path.exists(estimate.probe_path(app))


def test_probe_state_before_and_after_its_beats(app):
    with app.app_context():
        path = estimate.probe_path(app)
        assert estimate.probe_state(app) is None                                      # never started
        now = datetime.now(timezone.utc)
        estimate_store.write(path, {"asked": now.isoformat()})
        assert estimate.probe_state(app)["waiting"] is True                           # asked just now, no beat yet
        estimate_store.write(path, {"asked": (now - timedelta(minutes=5)).isoformat()})
        assert estimate.probe_state(app)["waiting"] is False                          # asked long ago, never came
        started, beat = now - timedelta(minutes=12), now - timedelta(seconds=5)
        estimate_store.write(path, {"asked": started.isoformat(), "started": started.isoformat(), "beat": beat.isoformat()})
        state = estimate.probe_state(app)
        assert state["alive"] is True and 5 <= state["age"] < 3 * estimate.PROBE_BEAT                  # the clock runs on under load
        assert state["minutes"] == 11.9                                               # from the start to the last beat
        old = now - timedelta(seconds=3 * estimate.PROBE_BEAT + 1)
        estimate_store.write(path, {"asked": started.isoformat(), "started": started.isoformat(), "beat": old.isoformat()})
        assert estimate.probe_state(app)["alive"] is False                            # silent for three beats
        estimate_store.write(path, {"asked": started.isoformat(), "started": started.isoformat(), "beat": beat.isoformat(),
                                 "done": True})
        assert estimate.probe_state(app)["alive"] is False                            # done is not alive


def test_the_probe_process_writes_its_beats_and_ends(tmp_path, monkeypatch):
    path = str(tmp_path / "_probe.json")
    estimate_store.write(path, {"asked": "then"})
    monkeypatch.setattr(estimate, "lower_priority", lambda: True)
    estimate._probe(path, 0)                                                          # ends at its first beat
    data = estimate_store.read(path)
    assert data["asked"] == "then" and data["done"] is True and data["lowered"] is True
    assert data["pid"] == os.getpid() and data["beat"] and data["started"]
    estimate.main(["--probe", path, "0"])                                             # the same through main
    assert estimate_store.read(path)["done"] is True


def test_the_estimation_process_takes_its_job_and_removes_it(tmp_path, monkeypatch):
    paths = [str(tmp_path / "result.json"), str(tmp_path / "marker.json")]
    job = estimate.job_path(paths)
    with open(job, "w", encoding="utf-8") as f:
        json.dump({"kind": "maxdiff_hb", "paths": paths, "inp": {"key": "k"}, "pool": "real",
                   "upload": str(tmp_path), "places": 3}, f)
    seen = {}

    def run(app, paths_, inp, pool, runner):
        seen.update(config=dict(app.config), paths=paths_, inp=inp, pool=pool, runner=runner,
                    taken=[n for n in os.listdir(tmp_path) if n.endswith(".running")])
        with storage.open(os.path.join(tmp_path, seen["taken"][0]), encoding="utf-8") as f:
            seen["holder"] = json.load(f).get("holder")

    monkeypatch.setattr(estimate, "lower_priority", lambda: True)
    monkeypatch.setattr(estimate_store, "estimate_and_store", run)
    estimate.main([job])
    assert seen["config"] == {"UPLOAD_FOLDER": str(tmp_path), "HB_PARALLEL": 3}       # what the process knows of the app
    assert seen["paths"] == tuple(paths) and seen["inp"] == {"key": "k"} and seen["pool"] == "real"
    assert seen["runner"] is compute.runner("maxdiff_hb")
    assert seen["taken"] == [f"marker.json.job.json.{os.getpid()}.running"]           # taken under its own number
    assert seen["holder"] == jobs.identity()                                          # and who took it
    assert os.listdir(tmp_path) == []                                                 # nothing left afterwards
    estimate.main([job])                                                              # a job taken already: nothing
