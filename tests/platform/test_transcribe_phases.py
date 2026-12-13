"""Resume actual pipeline control flow without downloading ML models or loading the host."""
import io
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy/docker/transcribe'))
from transcribe_service import estimates, pipeline, worker
from transcribe_service.queue import Queue
from transcribe_service.settings import Settings, options


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(estimates, 'duration', lambda path, limit: 60)
    return Queue(Settings(tmp_path / 'state', tmp_path / 'models', 'x' * 48, min_free_mb=0))


@pytest.fixture
def ml(tmp_path, monkeypatch):
    """The two programs of a job replaced: CrispASR (pipeline.transcribe) and pyannote (pipeline.diarize)."""
    calls = {'asr': 0, 'diarize': 0}
    failure = {'stage': None}
    def transcribe(model, pcm, language, threads, base):
        calls['asr'] += 1
        if failure['stage'] == 'asr':
            raise RuntimeError('synthetic transcription failure')
        return {'segments': [{'start': 0, 'end': 1, 'text': 'Grüße',
                              'words': [{'word': 'Grüße', 'start': 0, 'end': 1}]}]}
    def diarize(root, audio, threads):
        calls['diarize'] += 1
        if failure['stage'] == 'diarize':
            raise RuntimeError('synthetic diarization failure')
        return [{'start': 0, 'end': 1, 'speaker': 'SPEAKER_00'}]
    torch = SimpleNamespace(set_num_threads=lambda n: None, set_num_interop_threads=lambda n: None)
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setattr(pipeline, 'transcribe', transcribe)
    monkeypatch.setattr(pipeline, 'diarize', diarize)
    monkeypatch.setattr(pipeline, 'versions', lambda: {'crispasr': 'test', 'pyannote.audio': 'test', 'torch': 'test'})
    monkeypatch.setattr(pipeline.subprocess, 'run', lambda *a, **kw: SimpleNamespace(stdout=b'\0\0' * 16000 * 60))
    monkeypatch.setattr(pipeline.formats, 'of', lambda path: 'ogg')  # no file behind 'unused'
    monkeypatch.setattr(pipeline, 'trim_memory', lambda: None)
    monkeypatch.setattr(pipeline.logging, 'disable', lambda level: None)
    monkeypatch.setattr(pipeline, 'THREADS_READY', False)
    root = tmp_path / 'models'
    root.mkdir()
    (root / 'manifest.json').write_text(json.dumps({'models': {'cohere-nano': 'cohere-nano-q8_0.gguf',
                                                               'cohere-2b': 'cohere-2b-q8_0.gguf'}}))
    job = {'audio': 'unused', 'models': str(root), 'options': options({}), 'threads': 4, 'max_seconds': 3600,
           'fingerprint': 'one-recording-and-options', 'checkpoint': str(tmp_path / 'job.checkpoint'),
           'progress': str(tmp_path / 'job.progress')}
    return job, calls, failure


# with the phases at once (TRANSCRIBE_PARALLEL, 2026-12-13) a failed transcription has run the speakers once already
@pytest.mark.parametrize('parallel', [False, True])
@pytest.mark.parametrize('failed,expected', [('diarize', {'asr': 1, 'diarize': 2}),
                                             ('asr', {'asr': 2, 'diarize': 1})])
def test_failed_phase_resumes_without_repeating_completed_ml(ml, failed, expected, parallel):
    job, calls, failure = ml
    job['parallel'] = parallel
    if parallel and failed == 'asr':
        expected = {'asr': 2, 'diarize': 2}
    failure['stage'] = failed
    with pytest.raises(RuntimeError):
        pipeline.process(job)
    assert Path(job['checkpoint']).exists() == (failed == 'diarize')
    failure['stage'] = None
    result = pipeline.process(dict(job))
    assert calls == expected and result['text'] == 'Grüße'
    assert result['segments'][0]['speaker'] == 'SPEAKER_00'
    assert result['segments'][0]['words'][0]['speaker'] == 'SPEAKER_00'
    # the alignment phase is kept (0 s: the word timestamps come with the transcription)
    completed = json.loads(Path(job['progress']).read_text())['completed']
    assert set(completed) == set(estimates.STAGES) and completed['aligning'] == 0
    # Recovered after the final atomic checkpoint but before publishing the result.
    assert pipeline.process(dict(job))['text'] == 'Grüße'
    assert calls == expected


@pytest.mark.parametrize('change', ['fingerprint', 'options', 'manifest', 'corrupt', 'other-job'])
def test_incompatible_or_corrupt_checkpoint_is_recomputed(ml, change):
    job, calls, failure = ml
    pipeline.process(job)
    if change == 'fingerprint':
        job['fingerprint'] = 'another-recording'
    elif change == 'options':
        job['options']['prompt'] = 'another prompt'
    elif change == 'manifest':
        path = Path(job['models']) / 'manifest.json'
        path.write_text(path.read_text().replace('cohere-nano-q8_0', 'cohere-nano-q4_k'))
    elif change == 'other-job':
        copied = Path(job['checkpoint']).with_name('different-job.checkpoint')
        copied.write_bytes(Path(job['checkpoint']).read_bytes())
        job['checkpoint'] = str(copied)
    else:
        Path(job['checkpoint']).write_text('{partial')
    pipeline.process(job)
    assert calls == {'asr': 2, 'diarize': 2}


@pytest.mark.parametrize('stored,used', [('small', 'cohere-nano-q8_0.gguf'), ('large-v3-turbo', 'cohere-2b-q8_0.gguf'),
                                         ('cohere-2b', 'cohere-2b-q8_0.gguf')])
def test_a_job_queued_with_an_old_key_runs_on_its_successor(ml, monkeypatch, stored, used):
    """Jobs queued before the change of models (2026-12-12) name small or large-v3-turbo: they run on the model that
    replaces it (settings.LEGACY_MODELS) and report the new key."""
    job, calls, failure = ml
    seen = []
    monkeypatch.setattr(pipeline, 'transcribe', lambda model, *a: seen.append(Path(model).name) or {'segments': []})
    job['options'] = dict(job['options'], model=stored)
    result = pipeline.process(job)
    assert seen == [used] and result['model'] == used.removesuffix('-q8_0.gguf')


def test_an_unknown_model_key_stops_the_job(ml):
    job, calls, failure = ml
    job['options'] = dict(job['options'], model='medium')
    with pytest.raises(ValueError, match='unsupported_model'):
        pipeline.process(job)
    assert calls == {'asr': 0, 'diarize': 0}


def submit(queue):
    return queue.submit(io.BytesIO(b'OggS synthetic'), options({}))


def progress(queue, job, stage='diarizing', completed=None):
    data = {'stage': stage, 'stage_started': time.time() - 10, 'duration': 60,
            'completed': completed if completed is not None else {'transcribing': 180, 'aligning': 18}}
    (queue.files / f'{job}.progress').write_text(json.dumps(data))
    queue.observe_duration(job)
    return data


def test_worker_retries_downstream_failure_once_and_purges_terminal_failure(queue, monkeypatch):
    job = submit(queue)
    checkpoint = queue.files / f'{job}.checkpoint'
    child = SimpleNamespace(returncode=1, poll=lambda: 1)
    def launch(*a, **kw):
        checkpoint.write_text('{"synthetic":"checkpoint"}')
        return child
    monkeypatch.setattr(worker.subprocess, 'Popen', launch)
    monkeypatch.setattr(worker, 'oom_kills', lambda: 0)
    worker.execute(queue, queue.claim())
    assert queue.get(job)['state'] == 'queued' and queue.get(job)['failures'] == 1
    assert checkpoint.exists() and queue.audio(job).exists()
    worker.execute(queue, queue.claim())
    assert queue.get(job)['state'] == 'failed' and list(queue.files.iterdir()) == []


def test_worker_retry_finishes_actual_pipeline_without_repeating_completed_phases(queue, ml, monkeypatch):
    _, calls, failure = ml
    job = submit(queue)
    failure['stage'] = 'diarize'
    def launch(arguments, **kwargs):
        payload = json.loads(Path(arguments[-1]).read_text())
        try:
            pipeline.write_result(payload)
            code = 0
        except RuntimeError:
            code = 1
        return SimpleNamespace(returncode=code, poll=lambda: code)
    monkeypatch.setattr(worker.subprocess, 'Popen', launch)
    monkeypatch.setattr(worker, 'oom_kills', lambda: 0)
    worker.execute(queue, queue.claim())
    assert queue.get(job)['state'] == 'queued'
    failure['stage'] = None
    worker.execute(queue, queue.claim())
    assert queue.get(job)['state'] == 'done'
    assert calls == {'asr': 1, 'diarize': 2}
    assert list(queue.files.iterdir()) == []


@pytest.mark.parametrize('end', ['cancel', 'finish', 'expire'])
def test_checkpoints_erased_on_every_terminal_path(queue, end):
    job = submit(queue)
    queue.claim()
    for suffix in ('checkpoint', 'checkpoint.tmp'):
        (queue.files / f'{job}.{suffix}').write_text('private transcript')
    if end == 'cancel':
        queue.cancel(job)
    elif end == 'finish':
        queue.finish(job, error='memory_limit')
    else:
        queue.sweep(time.time() + 86401)
    assert list(queue.files.iterdir()) == []


def test_restart_and_pressure_keep_checkpoint_but_do_not_spend_retry(queue):
    job = submit(queue)
    queue.claim()
    path = queue.files / f'{job}.checkpoint'
    path.write_text('private checkpoint')
    progress(queue, job)
    queue.postpone(job)
    assert path.exists() and queue.get(job)['failures'] == 0
    queue.claim()
    restarted = Queue(queue.settings)
    restarted.recover()
    assert restarted.get(job)['state'] == 'queued' and path.exists()


def test_phase_eta_uses_only_remaining_phase_and_current_phase_elapsed(queue):
    job = submit(queue)
    queue.claim()
    progress(queue, job)
    value = queue.estimate(job)
    # 60*3 seconds diarisation minus 10 elapsed.
    assert 169 <= value['seconds'] <= 170 and 313 <= value['high_seconds'] <= 314
    assert not value['sampled']
    # Elapsed ASR time must never be subtracted from diarisation.
    with queue.connect() as db:
        db.execute('UPDATE jobs SET started=? WHERE id=?', (time.time() - 5000, job))
    assert not queue.estimate(job)['overdue']


def test_phase_learning_survives_restart_without_learning_queue_or_interruption_time(queue):
    for _ in range(3):
        job = submit(queue)
        queue.claim()
        progress(queue, job, completed={'transcribing': 180, 'aligning': 18, 'diarizing': 42})
        with queue.connect() as db:
            db.execute('UPDATE jobs SET attempts=2,started=? WHERE id=?', (time.time() - 9000, job))
        queue.finish(job, result={'text': 'private'})
    restarted = Queue(queue.settings)
    with restarted.connect() as db:
        learned = [dict(row) for row in db.execute('SELECT * FROM phase_timings')]
        assert db.execute('SELECT COUNT(*) FROM timings').fetchone()[0] == 0
    assert {row['stage']: row['rate'] for row in learned} == pytest.approx({'transcribing': 3, 'aligning': .3, 'diarizing': .7})
    assert all(row['samples'] == 3 for row in learned)
    assert 'private' not in json.dumps(learned)
    job = submit(restarted)
    value = restarted.estimate(job)
    assert value['sampled'] and 259 <= value['seconds'] <= 260
    restarted.sweep(time.time() + 7 * 86400 + 1)
    with restarted.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM phase_timings').fetchone()[0] == 0


def test_phase_eta_still_includes_predecessors_and_unknown_duration(queue):
    first, second = submit(queue), submit(queue)
    queue.claim()
    progress(queue, first)
    value = queue.estimate(second)
    # 170 s left of the first, the second whole by the defaults of the quick model (estimates.py, 2026-12-12)
    assert 375 <= value['seconds'] <= 376
    with queue.connect() as db:
        db.execute('UPDATE jobs SET duration=NULL WHERE id=?', (first,))
    assert queue.estimate(second) is None


def test_phase_eta_subtracts_current_phase_only_and_reports_overdue():
    config = options({})
    row = {'id': 'one', 'state': 'running', 'started': 1, 'duration': 600,
           'options': json.dumps(config), 'phases': json.dumps({
               'stage': 'aligning', 'stage_started': 900, 'completed': {'transcribing': 1800}})}
    learned = {(estimates.key(config, 4), stage): {'rate': rate, 'samples': 3}
               for stage, rate in [('transcribing', 3), ('aligning', .5), ('diarizing', 1)]}
    value = estimates.estimate([row], 'one', {}, 4, 1000, learned)
    assert value == {'seconds': 800, 'low_seconds': 440, 'high_seconds': 1520,
                     'sampled': True, 'overdue': False}
    # Even when alignment is overdue, the entire upcoming diarisation remains in the estimate.
    value = estimates.estimate([row], 'one', {}, 4, 1500, learned)
    assert value['overdue'] and value['seconds'] == 600 and value['high_seconds'] == 1080


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -1, 'private transcript'])
def test_invalid_phase_metadata_is_not_stored_or_trained(bad):
    assert estimates.metadata({'stage': 'aligning', 'stage_started': time.time(),
                               'completed': {'transcribing': bad}}) == {}


def test_text_and_speakers_run_at_once_with_the_threads_shared(ml, monkeypatch):
    """CrispASR (a program of its own) writes the text while pyannote finds the speakers (2026-12-13): both start
    before either ends, with the job's threads split; the speakers are assigned once the text is there."""
    import threading

    job, calls, failure = ml
    job['threads'], job['parallel'] = 6, True
    both = threading.Barrier(2, timeout=10)
    seen = {}

    def transcribe(model, pcm, language, threads, base):
        seen['asr'] = threads
        both.wait()  # returns only when the speakers have started too
        return {'segments': [{'start': 0, 'end': 1, 'text': 'Grüße', 'words': [{'word': 'Grüße', 'start': 0, 'end': 1}]}]}

    def diarize(root, audio, threads):
        seen['speakers'] = threads
        both.wait()
        return [{'start': 0, 'end': 1, 'speaker': 'SPEAKER_01'}]

    monkeypatch.setattr(pipeline, 'transcribe', transcribe)
    monkeypatch.setattr(pipeline, 'diarize', diarize)
    result = pipeline.process(job)
    assert seen == {'asr': 4, 'speakers': 2} and result['segments'][0]['speaker'] == 'SPEAKER_01'


def test_speakers_after_a_saved_text_take_all_threads_and_no_speakers_means_no_second_task(ml, monkeypatch):
    job, calls, failure = ml
    job['parallel'] = True
    failure['stage'] = 'diarize'
    with pytest.raises(RuntimeError):
        pipeline.process(job)
    failure['stage'] = None
    threads = []
    real = pipeline.diarize
    monkeypatch.setattr(pipeline, 'diarize', lambda root, audio, n: threads.append(n) or real(root, audio, n))
    pipeline.process(dict(job))
    assert threads == [job['threads']]
    job = dict(job, options=dict(job['options'], diarize=False), checkpoint=str(Path(job['checkpoint']).with_name('b')))
    before = dict(calls)
    pipeline.process(job)
    assert calls == {'asr': before['asr'] + 1, 'diarize': before['diarize']}


@pytest.mark.parametrize('threads,split', [(1, (1, 1)), (2, (1, 1)), (4, (3, 1)), (6, (4, 2)), (8, (5, 3))])
def test_the_threads_are_split_with_at_least_one_each(threads, split):
    assert pipeline.split_threads(threads) == split


def test_the_phases_run_one_after_the_other_unless_switched_on(ml, monkeypatch):
    """TRANSCRIBE_PARALLEL is off by default: a slot then holds one model at a time (README, memory of 3 slots)."""
    job, calls, failure = ml
    order = []
    monkeypatch.setattr(pipeline, 'transcribe', lambda model, pcm, language, threads, base: order.append(('asr', threads))
                        or {'segments': [{'start': 0, 'end': 1, 'text': 'x', 'words': [{'word': 'x', 'start': 0, 'end': 1}]}]})
    monkeypatch.setattr(pipeline, 'diarize', lambda root, audio, threads: order.append(('speakers', threads)) or [])
    pipeline.process(job)
    assert order == [('asr', 4), ('speakers', 4)]
    assert Settings.environment().parallel is False
    monkeypatch.setenv('TRANSCRIBE_PARALLEL', '1')
    assert Settings.environment().parallel is True
