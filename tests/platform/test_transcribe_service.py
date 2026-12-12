"""Private durable queue: restart, cancellation, retention and admission bounds."""
import io
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/docker/transcribe"))
from transcribe_service import estimates, worker
from transcribe_service.api import create_app
from transcribe_service.pipeline import split_speakers
from transcribe_service.queue import Queue, QueueFull
from transcribe_service.settings import LEGACY_MODELS, MODELS, Settings, model_key, options


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(estimates, 'duration', lambda path, limit: None)
    return Queue(Settings(tmp_path / "state", tmp_path / "models", "x" * 48, min_free_mb=0, max_bytes=100))


def submit(queue, audio=b"audio"):
    # an Ogg head: the service takes only a container it knows (transcribe_service/formats.py)
    return queue.submit(io.BytesIO(b"OggS" + audio), options({}))


def test_restart_recovers_only_unfinished_job_and_keeps_result(queue):
    first, second = submit(queue), submit(queue, b"second")
    assert queue.claim()["id"] == first
    queue.finish(first, result={"text": "complete"})
    queue.claim()
    restarted = Queue(queue.settings)
    restarted.recover()
    assert restarted.get(first)["state"] == "done"
    assert json.loads(restarted.get(first)["result"])["text"] == "complete"
    assert restarted.claim()["id"] == second
    assert restarted.audio(second).read_bytes() == b"OggSsecond"
    assert not restarted.audio(first).exists()


def test_cancellation_cannot_be_undone_by_late_worker(queue):
    job = submit(queue)
    queue.claim()
    queue.cancel(job)
    assert not queue.finish(job, result={"text": "late"})
    assert queue.get(job)["state"] == "cancelled"
    assert queue.get(job)["result"] is None
    assert list(queue.files.iterdir()) == []


def test_identical_recordings_have_independent_erasure(queue):
    first, second = submit(queue), submit(queue)
    assert first != second
    queue.cancel(first)
    assert queue.get(second)["state"] == "queued"
    assert queue.audio(second).exists()


def test_admission_and_upload_bounds_leave_no_orphans(queue):
    queue.settings = replace(queue.settings, max_pending=1)
    submit(queue)
    with pytest.raises(QueueFull):
        submit(queue, b"other")
    with pytest.raises(ValueError, match="upload_too_large"):
        submit(queue, b"x" * 101)
    assert len(list(queue.files.iterdir())) == 1
    assert queue.counts()["free"] == 0  # the app reads it and waits instead of sending (Ralf, 2026-10-19)


def test_admission_keeps_room_for_one_more_recording_on_disk(queue, monkeypatch):
    from types import SimpleNamespace
    queue.settings = replace(queue.settings, min_free_mb=1, max_bytes=1024 * 1024)
    monkeypatch.setattr("transcribe_service.queue.shutil.disk_usage", lambda _: SimpleNamespace(free=2 * 1024 * 1024 - 1))
    with pytest.raises(QueueFull):
        submit(queue)


def test_retention_removes_audio_and_result_but_keeps_recent_job(queue):
    expired, complete, recent = submit(queue), submit(queue, b"done"), submit(queue, b"recent")
    with queue.connect() as db:
        db.execute("UPDATE jobs SET created=? WHERE id=?", (time.time() - 86401, expired))
        db.execute("UPDATE jobs SET state='running' WHERE id=?", (complete,))
    queue.finish(complete, result={"text": "private"})
    with queue.connect() as db:
        db.execute("UPDATE jobs SET updated=? WHERE id=?", (time.time() - 3601, complete))
    queue.sweep()
    assert queue.get(expired) is None and queue.get(complete) is None
    assert queue.get(recent)["state"] == "queued"
    assert {p.name for p in queue.files.iterdir()} == {f"{recent}.audio"}


def test_api_auth_validation_status_and_cancellation(queue):
    client = create_app(queue).test_client()
    assert client.get("/healthz").status_code == 200
    assert client.post("/v1/jobs").status_code == 401
    headers = {"Authorization": f"Bearer {queue.settings.token}"}
    invalid = client.post("/v1/jobs", headers=headers,
                          data={"file": (io.BytesIO(b"OggSaudio"), "private.webm"), "model": "other"})
    assert invalid.status_code == 400
    response = client.post("/v1/jobs", headers=headers,
                           data={"file": (io.BytesIO(b"OggSaudio"), "private.webm"), "model": "large-v3-turbo"})
    job = response.json["id"]
    assert response.status_code == 202 and len(job) == 32
    assert client.get(f"/v1/jobs/{job}", headers=headers).json["state"] == "queued"
    assert client.delete(f"/v1/jobs/{job}", headers=headers).status_code == 200
    assert not queue.audio(job).exists()


def test_word_level_speaker_change_is_preserved():
    result = split_speakers([{"start": 0, "end": 3, "speaker": "SPEAKER_00", "words": [
        {"start": 0, "end": 1, "word": "Hallo", "speaker": "SPEAKER_00"},
        {"start": 1, "end": 2, "word": "Guten", "speaker": "SPEAKER_01"},
        {"start": 2, "end": 3, "word": "Tag", "speaker": "SPEAKER_01"}]}])
    assert [(row["text"], row["speaker"]) for row in result] == [
        ("Hallo", "SPEAKER_00"), ("Guten Tag", "SPEAKER_01")]


def test_status_counts_only_unfinished_jobs_and_requires_auth(queue):
    client = create_app(queue).test_client()
    headers = {"Authorization": f"Bearer {queue.settings.token}"}
    assert client.get("/v1/status").status_code == 401
    assert client.get("/v1/status", headers=headers).json == {"state": "ready", "queued": 0, "running": 0, "free": 8}
    first, second = submit(queue), submit(queue)
    queue.claim()
    assert client.get("/v1/status", headers=headers).json == {"state": "busy", "queued": 1, "running": 1, "free": 6}
    queue.finish(first, result={"text": "private"})
    queue.cancel(second)
    assert client.get("/v1/status", headers=headers).json == {"state": "ready", "queued": 0, "running": 0, "free": 8}
    unavailable = create_app(queue, ready=lambda: False).test_client().get("/v1/status", headers=headers)
    assert unavailable.status_code == 503
    assert unavailable.json == {"state": "unavailable", "queued": 0, "running": 0}


def test_multipart_recording_spills_to_disk_without_false_413(queue):
    queue.settings = replace(queue.settings, max_bytes=1024 * 1024)
    client = create_app(queue).test_client()
    response = client.post("/v1/jobs", headers={"Authorization": f"Bearer {queue.settings.token}"},
                           data={"model": "small", "language": "de", "align": "true", "diarize": "true",
                                 "file": (io.BytesIO(b"RIFF\0\0\0\0WAVE" + b"a" * (800 * 1024 - 12)), "audio.wav", "audio/wav")})
    assert response.status_code == 202
    assert queue.audio(response.json["id"]).stat().st_size == 800 * 1024


def test_host_pressure_stops_child_and_requeues_without_losing_audio(queue, monkeypatch):
    job_id = submit(queue)
    job = queue.claim()
    class Child:
        stopped = False
        def poll(self):
            return 0 if self.stopped else None
    child = Child()
    monkeypatch.setattr(worker.subprocess, "Popen", lambda *a, **kw: child)
    monkeypatch.setattr(worker, "stop", lambda process: setattr(process, "stopped", True))
    worker.execute(queue, job, allowed=lambda settings: False)
    assert child.stopped
    assert queue.get(job_id)["state"] == "queued"
    assert queue.audio(job_id).read_bytes() == b"OggSaudio"
    assert not (queue.files / f"{job_id}.input").exists()


def test_queue_position_tracks_cancellation_and_running_stage(queue):
    first, second = submit(queue), submit(queue)
    assert queue.progress(queue.get(second)) == {"stage": "queued", "position": 2}
    queue.cancel(first)
    assert queue.progress(queue.get(second))["position"] == 1
    queue.claim()
    path = queue.files / f"{second}.progress"
    path.write_text(json.dumps({"stage": "aligning", "text": "private"}))
    client = create_app(queue).test_client()
    response = client.get(f"/v1/jobs/{second}", headers={"Authorization": f"Bearer {queue.settings.token}"})
    assert response.json["stage"] == "aligning" and response.json["position"] == 0
    assert "text" not in response.json
    path.write_text('{"stage": "private contents"}')
    assert queue.progress(queue.get(second))["stage"] == "loading"
    queue.cancel(second)
    assert not path.exists()


def test_models_are_cohere_and_the_old_keys_map_onto_them():
    """Cohere Transcribe 2 replaced WhisperX (2026-12-12): the old keys of stored settings, the app's .env and queued
    jobs keep working, small for the quick model and large-v3-turbo for the accurate one."""
    assert MODELS == ("cohere-nano", "cohere-2b")
    assert LEGACY_MODELS["small"] == "cohere-nano" and LEGACY_MODELS["large-v3-turbo"] == "cohere-2b"
    for old, new in LEGACY_MODELS.items():
        assert model_key(old) == new and options({"model": old})["model"] == new
    assert model_key("cohere-2b") == "cohere-2b" and model_key("medium") is None
    assert options({})["model"] == "cohere-nano"
    with pytest.raises(ValueError, match="unsupported_model"):
        options({"model": "large-v2"})


def test_the_fourteen_languages_of_the_model_and_no_other():
    for language in ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"):
        assert options({"language": language})["language"] == language
    for language in ("ru", "tr", "", "DE"):
        with pytest.raises(ValueError, match="unsupported_language"):
            options({"language": language})


def test_the_prompt_stays_in_the_options_though_the_model_takes_none():
    """The job's identity (checkpoint) keeps the guide's prompt as before; it is not passed on to CrispASR."""
    import inspect

    import transcribe_service.pipeline as pipeline
    assert options({"prompt": "Titel " * 200})["prompt"] == ("Titel " * 200)[:600]
    assert "prompt" not in inspect.getsource(pipeline.transcribe)


def test_resident_completion_reuses_process_and_erases_job_files(queue, monkeypatch):
    resident = worker.Resident(queue.settings)
    class Child:
        pid = 999999999
        stdin = None
        returncode = None
        def poll(self):
            return self.returncode
    child = Child()
    def send(path):
        payload = json.loads(path.read_text())
        assert not Path(payload["output"]).exists() and not Path(payload["complete"]).exists()
        Path(payload["output"]).write_text(json.dumps({"text": "synthetic"}))
        Path(payload["complete"]).write_text('{"code": 0}')
        resident.process = child
        return child
    monkeypatch.setattr(resident, "send", send)
    monkeypatch.setattr(worker, "stop", lambda process: setattr(process, "returncode", 0))
    for number in range(2):
        job = submit(queue)
        # Simulate a child completing just before the old parent crashed.
        (queue.files / f"{job}.complete").write_text('{"code": 0}')
        queue.result_file(job).write_text('{"text": "stale attempt"}')
        worker.execute(queue, queue.claim(), allowed=lambda settings: True, resident=resident)
        assert queue.get(job)["state"] == "done" and not queue.audio(job).exists()
        assert json.loads(queue.get(job)["result"])["text"] == "synthetic"
        assert resident.process is child and resident.used == number + 1
    resident.expire(pressured=True)
    assert resident.process is None and child.poll() == 0


def test_resident_idle_and_job_limits_release_models(queue, monkeypatch):
    from types import SimpleNamespace
    resident = worker.Resident(queue.settings)
    resident.process = SimpleNamespace(pid=999999999)
    closed = []
    monkeypatch.setattr(resident, "close", lambda: closed.append(True))
    resident.finished = time.monotonic() - queue.settings.cache_idle_seconds - 1
    resident.expire()
    assert closed
    closed.clear()
    resident.finished, resident.used = time.monotonic(), queue.settings.cache_jobs
    resident.expire()
    assert closed


def test_running_cancellation_closes_resident_process(queue, monkeypatch):
    job_id = submit(queue)
    job = queue.claim()
    resident = worker.Resident(queue.settings)
    class Child:
        stdin = None
        stopped = False
        def poll(self):
            return 0 if self.stopped else None
    child = Child()
    def send(path):
        resident.process = child
        queue.cancel(job_id)
        return child
    monkeypatch.setattr(resident, "send", send)
    monkeypatch.setattr(worker, "stop", lambda process: setattr(process, "stopped", True))
    worker.execute(queue, job, allowed=lambda settings: True, resident=resident)
    assert child.stopped and resident.process is None
    assert queue.get(job_id)["state"] == "cancelled" and list(queue.files.iterdir()) == []


def test_submit_between_empty_claim_and_wait_is_not_lost(queue, monkeypatch):
    import threading
    stopping = threading.Event()
    original_claim, original_wait = queue.claim, queue.wake.wait
    submitted, processed = [], []
    def claim():
        row = original_claim()
        if not submitted:
            assert row is None
            submitted.append(submit(queue))
        return row
    def wait(timeout):
        assert queue.wake.is_set(), 'Submission notification was cleared after checking SQLite'
        return original_wait(0)
    def execute(_queue, job, **kwargs):
        processed.append(job['id'])
        stopping.set()
    monkeypatch.setattr(queue, 'claim', claim)
    monkeypatch.setattr(queue.wake, 'wait', wait)
    monkeypatch.setattr(worker, 'room', lambda settings: True)
    monkeypatch.setattr(worker, 'execute', execute)
    worker.run(queue, stopping)
    assert submitted == processed


def test_host_pressure_waits_even_if_new_jobs_wake_queue(queue, monkeypatch):
    import threading
    stopping = threading.Event()
    submit(queue)
    def wait(seconds):
        assert seconds == 15
        stopping.set()
    monkeypatch.setattr(stopping, 'wait', wait)
    monkeypatch.setattr(queue.wake, 'wait', lambda _: pytest.fail('Busy loop under host pressure'))
    monkeypatch.setattr(worker, 'room', lambda settings: False)
    worker.run(queue, stopping)
    assert queue.counts() == {'queued': 1, 'running': 0, 'free': 7}


@pytest.mark.parametrize('oom,code,expected', [(True, -9, 'memory_limit'), (False, -9, 'processing_failed'), (False, 4, 'memory_limit')])
def test_memory_failure_uses_evidence_and_erases_audio(queue, monkeypatch, oom, code, expected):
    from types import SimpleNamespace
    job = submit(queue)
    child = SimpleNamespace(returncode=code, poll=lambda: code)
    calls = iter([10, 11 if oom else 10])
    monkeypatch.setattr(worker, 'oom_kills', lambda: next(calls))
    monkeypatch.setattr(worker.subprocess, 'Popen', lambda *a, **kw: child)
    worker.execute(queue, queue.claim())
    assert queue.get(job)['error'] == expected
    assert not queue.audio(job).exists()


def test_estimate_includes_running_and_earlier_queued_jobs_but_not_later_jobs(queue):
    first, target, later = submit(queue), submit(queue), submit(queue)
    queue.claim()
    now = time.time()
    with queue.connect() as db:
        db.execute('UPDATE jobs SET duration=60,started=?', (now - 20,))
        db.execute('UPDATE jobs SET duration=NULL WHERE id=?', (later,))
    estimate = queue.estimate(target)
    # the quick model's coarse rate before any measurement: 20 s + 3.1 s per audio second (estimates.py, 2026-12-12)
    assert 391 <= estimate['seconds'] <= 393
    assert 227 <= estimate['low_seconds'] <= 229 and 721 <= estimate['high_seconds'] <= 723
    assert not estimate['sampled'] and not estimate['overdue']
    with queue.connect() as db:
        db.execute('UPDATE jobs SET duration=NULL WHERE id=?', (first,))
    assert queue.estimate(target) is None
    queue.cancel(first)
    assert 205 <= queue.estimate(target)['seconds'] <= 206


def test_timing_history_is_aggregated_without_content_and_expires(queue, monkeypatch):
    ids = []
    for _ in range(3):
        job = queue.submit(io.BytesIO(b'OggSaudio'), options({'prompt': 'private glossary'}))
        ids.append(job)
        queue.claim()
        with queue.connect() as db:
            db.execute('UPDATE jobs SET duration=60,started=? WHERE id=?', (time.time() - 140, job))
        queue.finish(job, result={'text': 'private transcript'})
        queue.cancel(job)
    with queue.connect() as db:
        samples = [dict(row) for row in db.execute('SELECT * FROM timings')]
    assert len(samples) == 1 and samples[0]['samples'] == 3 and 1.9 < samples[0]['rate'] < 2.1
    stored = json.dumps(samples)
    assert 'private' not in stored and not any(job in stored for job in ids)
    queue.sweep(now=time.time() + 7 * 86400 + 1)
    with queue.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM timings').fetchone()[0] == 0


def test_decoded_duration_enables_estimate_for_webm_without_metadata(queue):
    job = submit(queue)
    queue.claim()
    assert queue.estimate(job) is None
    (queue.files / f'{job}.progress').write_text(json.dumps({'stage': 'transcribing', 'duration': 600}))
    queue.observe_duration(job)
    assert queue.estimate(job)['seconds'] > 1850   # 20 s + 600 s x 3.1 for the quick model


def test_existing_spool_is_upgraded_without_losing_queued_audio(tmp_path):
    import sqlite3
    folder = tmp_path / 'old'
    (folder / 'files').mkdir(parents=True)
    job = 'a' * 32
    audio = folder / 'files' / f'{job}.audio'
    audio.write_bytes(b'old audio')
    with sqlite3.connect(folder / 'jobs.sqlite') as db:
        db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, state TEXT NOT NULL, "
                   "created REAL NOT NULL, updated REAL NOT NULL, options TEXT NOT NULL, result TEXT, "
                   "error TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0)")
        db.execute("INSERT INTO jobs(id,fingerprint,state,created,updated,options) VALUES(?,?,'queued',?,?,?)",
                   (job, 'hash', time.time(), time.time(), json.dumps(options({}))))
    upgraded = Queue(Settings(folder, tmp_path / 'models', 'x' * 48))
    assert upgraded.claim()['id'] == job and audio.read_bytes() == b'old audio'
    assert upgraded.get(job)['duration'] is None and upgraded.get(job)['started'] > 0


def test_duration_probe_skips_unknown_metadata_and_has_a_deadline(monkeypatch, tmp_path):
    from types import SimpleNamespace
    def probe(arguments, **kwargs):
        assert kwargs['timeout'] == 3 and arguments[arguments.index('-protocol_whitelist') + 1] == 'file'
        assert arguments[arguments.index('-f') + 1] == 'ogg'  # named, never probed (formats.py)
        return SimpleNamespace(stdout=b'{"format":{"duration":"N/A"},"streams":[{"duration":"12.5"}]}')
    monkeypatch.setattr(estimates.formats, 'of', lambda path: 'ogg')
    monkeypatch.setattr(estimates.subprocess, 'run', probe)
    assert estimates.duration(tmp_path / 'audio') == 12.5
    def timeout(*args, **kwargs):
        raise estimates.subprocess.TimeoutExpired('ffprobe', 3)
    monkeypatch.setattr(estimates.subprocess, 'run', timeout)
    assert estimates.duration(tmp_path / 'audio') is None


@pytest.mark.parametrize('error,expected', [(MemoryError(), True), (RuntimeError("can't allocate memory"), True),
                                           (RuntimeError('invalid input'), False)])
def test_allocator_failure_is_distinct_from_other_pipeline_errors(error, expected):
    from transcribe_service.pipeline import memory_failure
    assert memory_failure(error) is expected


def test_elapsed_time_is_subtracted_from_the_range_not_used_to_shrink_uncertainty():
    row = {'id': 'synthetic', 'state': 'running', 'duration': 60, 'started': 100,
           'options': json.dumps(options({}))}
    value = estimates.estimate([row], 'synthetic', {}, 4, 300)
    assert value['seconds'] == 60 and value['low_seconds'] == 60 and value['high_seconds'] == 171
    assert not value['overdue']
    assert not estimates.estimate([row], 'synthetic', {}, 4, 400)['overdue']
    assert estimates.estimate([row], 'synthetic', {}, 4, 600)['overdue']


def test_decoding_reads_only_a_local_file():
    """Abgleich 2026-10-15, NB-9/NB-10: ffmpeg decoded the recording without a protocol allowlist; a file with a valid
    header could have led a demuxer to another protocol. Now only "file", as estimates.py already did."""
    import ast
    import inspect

    import transcribe_service.pipeline as pipeline

    calls = [n for n in ast.walk(ast.parse(inspect.getsource(pipeline)))
             if isinstance(n, ast.List) and n.elts and isinstance(n.elts[0], ast.Constant) and n.elts[0].value == "ffmpeg"]
    assert calls
    for call in calls:
        args = [e.value if isinstance(e, ast.Constant) else None for e in call.elts]
        assert args.index("-protocol_whitelist") < args.index("-i") and args[args.index("-protocol_whitelist") + 1] == "file"


def test_threads_and_load_threshold_come_from_the_environment(monkeypatch):
    """2026-10-17: 8 threads on 24 vCPU, so the fixed load threshold of 12 would hold back the next job."""
    monkeypatch.setenv("TRANSCRIBE_THREADS", "8")
    monkeypatch.setenv("TRANSCRIBE_MAX_LOAD", "20")
    settings = Settings.environment()
    assert settings.threads == 8 and settings.max_host_load == 20.0
    monkeypatch.delenv("TRANSCRIBE_MAX_LOAD")
    assert Settings.environment().max_host_load == 12.0


def test_the_threads_compose_sets_pass_the_start_check():
    """2026-10-17: compose.yaml set 8 threads while __main__ still allowed 1..4, so the container ended at start."""
    import re
    root = Path(__file__).resolve().parents[2]
    compose = (root / "deploy/docker/compose.yaml").read_text(encoding="utf-8")
    threads = int(re.search(r'TRANSCRIBE_THREADS: "(\d+)"', compose).group(1))
    main = (root / "deploy/docker/transcribe/transcribe_service/__main__.py").read_text(encoding="utf-8")
    low, high = map(int, re.search(r"not (\d+) <= settings.threads <= (\d+)", main).groups())
    assert low <= threads <= high


def test_the_library_thread_pools_follow_transcribe_threads():
    """2026-10-17: the image kept OMP/MKL/OpenBLAS/NumExpr at 4 after TRANSCRIBE_THREADS went to 8."""
    import re
    root = Path(__file__).resolve().parents[2]
    compose = (root / "deploy/docker/compose.yaml").read_text(encoding="utf-8")
    dockerfile = (root / "deploy/docker/transcribe/Dockerfile").read_text(encoding="utf-8")
    threads = re.search(r'TRANSCRIBE_THREADS: "(\d+)"', compose).group(1)
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        assert f'{name}: "{threads}"' in compose, name
        assert f"{name}={threads}" in dockerfile, name


def test_longest_part_comes_from_the_environment_and_passes_the_start_check(monkeypatch, tmp_path):
    """2026-11-05: interview D-01 had one part of 102 minutes; the service took only 60, fixed in its code."""
    import re
    from types import SimpleNamespace
    monkeypatch.delenv("TRANSCRIBE_MAX_SECONDS", raising=False)
    assert Settings.environment().max_seconds == 10800
    monkeypatch.setenv("TRANSCRIBE_MAX_SECONDS", "7200")
    assert Settings.environment().max_seconds == 7200
    root = Path(__file__).resolve().parents[2]
    compose = (root / "deploy/docker/compose.yaml").read_text(encoding="utf-8")
    main = (root / "deploy/docker/transcribe/transcribe_service/__main__.py").read_text(encoding="utf-8")
    low, high = map(int, re.search(r"not (\d+) <= settings.max_seconds <= (\d+)", main).groups())
    assert low <= int(re.search(r'TRANSCRIBE_MAX_SECONDS: "(\d+)"', compose).group(1)) <= high
    # the probe for the estimate follows the limit: 102 minutes are known, beyond the limit not
    monkeypatch.setattr(estimates.formats, 'of', lambda path: 'ogg')
    monkeypatch.setattr(estimates.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=b'{"format":{"duration":"6120"}}'))
    assert estimates.duration(tmp_path / 'audio', 10800) == 6120 and estimates.duration(tmp_path / 'audio', 3600) is None


def test_every_copy_of_the_image_passes_its_dockerignore():
    """2026-11-05: the rebuild for 3-hour parts stopped at "COPY licenses" because .dockerignore (everything out
    but a list) did not let the licence folder of 186f60a in; the image had not been built since."""
    import re
    service = Path(__file__).resolve().parents[2] / "deploy/docker/transcribe"
    allowed = {line[1:].rstrip("/") for line in (service / ".dockerignore").read_text(encoding="utf-8").splitlines()
               if line.startswith("!")}
    # COPY --from takes from the build stage (CrispASR, 2026-12-12), not from the folder
    for sources in re.findall(r"^COPY\s+(?!--from=)(.+?)\s+\S+$", (service / "Dockerfile").read_text(encoding="utf-8"),
                              re.M):
        for source in sources.split():
            assert source.rstrip("/") in allowed, source
            assert (service / source).exists(), source


def test_estimate_with_several_slots_starts_each_job_in_the_first_free_slot():
    """2026-11-24: with TRANSCRIBE_WORKERS slots a waiting job starts when the first slot is free, not after the sum of
    all earlier jobs; one slot still gives the plain sum."""
    rows = [{'id': name, 'state': 'queued', 'duration': 100, 'options': json.dumps(options({})), 'phases': '{}'}
            for name in ('a', 'b', 'c', 'd')]
    one = estimates.estimate(rows, 'd', {}, 6, 1000)
    alone = estimates.estimate(rows[:1], 'a', {}, 6, 1000)
    assert one['seconds'] == 4 * alone['seconds']
    three = estimates.estimate(rows, 'd', {}, 6, 1000, workers=3)
    assert three['seconds'] == 2 * alone['seconds']                     # d waits for the first of a, b, c
    assert estimates.estimate(rows, 'c', {}, 6, 1000, workers=3)['seconds'] == alone['seconds']


def test_several_slots_claim_each_job_once(queue, monkeypatch):
    """2026-11-24: three slots take queued jobs at the same time; the atomic claim gives every job to one slot only
    and every slot gets one, so none waits while recordings are queued."""
    import threading
    queue.settings = replace(queue.settings, workers=3)
    jobs = {submit(queue) for _ in range(6)}
    stopping, started, lock = threading.Event(), [], threading.Lock()
    together = threading.Barrier(3, timeout=20)
    def execute(_queue, job, **kwargs):
        with lock:
            started.append(job['id'])
        together.wait()                         # three jobs compute at once before any slot takes the next
        queue.finish(job['id'], result={'segments': []})
        with lock:
            if len(started) == len(jobs):
                stopping.set()
                queue.wake.set()
    monkeypatch.setattr(worker, 'room', lambda settings: True)
    monkeypatch.setattr(worker, 'execute', execute)
    slots = [threading.Thread(target=worker.run, args=(queue, stopping), kwargs={'recover': False}) for _ in range(3)]
    for slot in slots:
        slot.start()
    for slot in slots:
        slot.join(30)
    assert not any(slot.is_alive() for slot in slots)
    assert sorted(started) == sorted(jobs)


def test_slots_and_open_places_come_from_the_environment_and_pass_the_start_check(monkeypatch):
    """2026-11-24 (VM with 27 vCPU, 56 GiB): slots, open places and the resident size are settings (keeping the
    weights only for an older .env, 2026-12-12); compose.yaml sets values the start accepts and the threads of all slots fit the container's cores."""
    import re
    for name in ("TRANSCRIBE_WORKERS", "TRANSCRIBE_MAX_PENDING", "TRANSCRIBE_CACHE_MB", "TRANSCRIBE_KEEP_WEIGHTS"):
        monkeypatch.delenv(name, raising=False)
    default = Settings.environment()
    assert (default.workers, default.max_pending, default.cache_memory_mb, default.keep_weights) == (1, 8, 3072, False)
    monkeypatch.setenv("TRANSCRIBE_WORKERS", "3")
    monkeypatch.setenv("TRANSCRIBE_MAX_PENDING", "16")
    monkeypatch.setenv("TRANSCRIBE_CACHE_MB", "6144")
    monkeypatch.setenv("TRANSCRIBE_KEEP_WEIGHTS", "1")
    settings = Settings.environment()
    assert (settings.workers, settings.max_pending, settings.cache_memory_mb, settings.keep_weights) == (3, 16, 6144, True)
    root = Path(__file__).resolve().parents[2]
    compose = (root / "deploy/docker/compose.yaml").read_text(encoding="utf-8")
    main = (root / "deploy/docker/transcribe/transcribe_service/__main__.py").read_text(encoding="utf-8")
    block = compose[compose.index("\n  transcribe:\n"):]
    block = block[:block.index("\n\n")]
    value = {name: int(re.search(rf'{name}: "(\d+)"', block).group(1))
             for name in ("TRANSCRIBE_WORKERS", "TRANSCRIBE_MAX_PENDING", "TRANSCRIBE_CACHE_MB", "TRANSCRIBE_THREADS")}
    for name, field in (("TRANSCRIBE_WORKERS", "workers"), ("TRANSCRIBE_MAX_PENDING", "max_pending"),
                        ("TRANSCRIBE_CACHE_MB", "cache_memory_mb")):
        low, high = map(int, re.search(rf"not (\d+) <= settings.{field} <= (\d+)", main).groups())
        assert low <= value[name] <= high, name
    cpus = int(re.search(r"^    cpus: (\d+)", block, re.M).group(1))
    memory = int(re.search(r"^    mem_limit: (\d+)g", block, re.M).group(1))
    assert value["TRANSCRIBE_WORKERS"] * value["TRANSCRIBE_THREADS"] <= cpus
    assert value["TRANSCRIBE_WORKERS"] * value["TRANSCRIBE_CACHE_MB"] <= memory * 1024
    # the app and the status page take the service's counters for plausible up to these bounds
    from app import status_node, transcribe_jobs
    assert value["TRANSCRIBE_WORKERS"] <= transcribe_jobs.MAX_RUNNING == status_node.MAX_RUNNING
    assert value["TRANSCRIBE_MAX_PENDING"] <= transcribe_jobs.MAX_OPEN == status_node.MAX_OPEN


def test_the_transcription_runs_as_a_program_of_its_own_with_nothing_kept_loaded():
    """Since 2026-12-12 CrispASR transcribes in a process of its own, so its memory is free before the speakers are
    found; TRANSCRIBE_KEEP_WEIGHTS of an older .env is read but changes nothing and is no longer passed to a job."""
    import inspect

    import transcribe_service.pipeline as pipeline
    import transcribe_service.worker as worker_module
    assert "subprocess.run" in inspect.getsource(pipeline.transcribe)
    assert "keep_weights" not in inspect.getsource(worker_module.execute)
    assert "keep_weights" not in inspect.getsource(pipeline.process)


def test_callers_waiting_for_a_transcript_hold_no_upload_slot(queue):
    """The compatible endpoint waits for its transcript; while two callers wait, a third upload is still taken."""
    import threading

    queue.settings = replace(queue.settings, job_seconds=3)
    app = create_app(queue)
    headers = {"Authorization": f"Bearer {queue.settings.token}"}

    def wait():
        app.test_client().post("/v1/audio/transcriptions", headers=headers,
                               data={"file": (io.BytesIO(b"OggSaudio"), "a.ogg"), "model": "large-v3-turbo"})

    waiting = [threading.Thread(target=wait) for _ in range(2)]
    for t in waiting:
        t.start()
    deadline = time.monotonic() + 2
    while queue.counts()["queued"] < 2 and time.monotonic() < deadline:
        time.sleep(0.05)
    r = app.test_client().post("/v1/jobs", headers=headers,
                               data={"file": (io.BytesIO(b"OggSaudio"), "b.ogg"), "model": "large-v3-turbo"})
    assert r.status_code == 202
    for t in waiting:
        t.join()
