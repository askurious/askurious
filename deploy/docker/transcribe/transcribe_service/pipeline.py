"""One job: decode, transcribe with word timestamps (CrispASR with a Cohere Transcribe 2 model), assign speakers
(pyannote Community-1). Audio, intermediate files and the diarization model are per job; nothing of a recording is
kept for the next one."""
import concurrent.futures
import gc
import importlib.metadata
import json
import logging
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from . import formats, speakers
from .checkpoints import Checkpoint
from .settings import model_key

# the programs of the image's first stage (Dockerfile), and the version it built them from
CRISPASR_BIN = Path(os.environ.get("CRISPASR_BIN", "/opt/crispasr/bin"))
# a new segment after a sentence ends or after a pause of this many seconds between two words: segments of about the
# length Whisper gave, so the app's paragraphs (app/interview/transcribe.py, paragraphs) keep their shape
PAUSE = 1.0
SENTENCE_END = re.compile(r"[.!?…。！？]['\"”’»)]*\Z")
# languages written without spaces between words
NO_SPACES = {"ja", "zh"}
# windows of 10 s the speaker segmentation takes at once: 32 made it 9 % faster than 1 on the server (6 cores, 12-min
# recording, same turns); the embedding stays at 1 (config-runtime.yaml), larger batches did not help there
SEGMENTATION_BATCH = 32
# CrispASR writes a cleaned draft without fillers ("äh", "ähm") and stutters, as corrections usually are
# (Ralf 2026-12-12; on the server 11.08 % against 12.41 % verbatim on a corrected interview, README)
TRANSCRIPT_MODE = "clean"
THREADS_READY = False
# CrispASR's share of a job's threads while pyannote runs beside it (2026-12-13; to be measured on the server, E4)
ASR_SHARE = 2 / 3


def trim_memory():
    """Return free CPU allocator arenas after a stage, preserving only live objects."""
    if sys.platform.startswith("linux"):
        import ctypes
        ctypes.CDLL(None).malloc_trim(0)


def progress(job, stage):
    if job.get("progress"):
        path = Path(job["progress"])
        temporary = path.with_suffix(".progress.tmp")
        temporary.write_text(json.dumps({"stage": stage, 'duration': job.get('duration'),
                                         'stage_started': time.time(), 'completed': job.get('completed', {})}))
        temporary.replace(path)


def split_speakers(segments):
    """Preserve speaker changes within a sentence, not just its majority speaker."""
    out = []
    for segment in segments:
        words = segment.get("words") or []
        if not words:
            out.append(segment)
            continue
        current = None
        for word in words:
            speaker = word.get("speaker", segment.get("speaker"))
            start = word.get("start", segment.get("start", 0))
            end = word.get("end", segment.get("end", start))
            if current is None or current.get("speaker") != speaker:
                if current is not None:
                    out.append(current)
                current = {"start": start, "end": end, "text": "", "words": []}
                if speaker:
                    current["speaker"] = speaker
            current["end"] = end
            current["text"] = (current["text"] + " " + word.get("word", "")).strip()
            current["words"].append(word)
        if current is not None:
            out.append(current)
    return out


def safe_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: safe_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_json(item) for item in value]
    return value


def versions():
    """The software a checkpoint depends on: a result of other versions is computed again."""
    try:
        built = (CRISPASR_BIN.parent / "VERSION").read_text().strip()
    except OSError:
        built = "unknown"
    return {"crispasr": built, **{name: importlib.metadata.version(name) for name in ("pyannote.audio", "torch")}}


def segments_from(data, language):
    """CrispASR's JSON (-ojf: chunks of up to 35 s with their words in milliseconds) as segments [{start, end, text,
    words: [{word, start, end}]}], cut after each sentence and at each pause of PAUSE seconds."""
    words = []
    for chunk in data.get("transcription") or []:
        for item in chunk.get("words") or []:
            text = str(item.get("text", "")).strip()
            offsets = item.get("offsets") or {}
            if not text or type(offsets.get("from")) is not int or type(offsets.get("to")) is not int:
                continue
            words.append({"word": text, "start": offsets["from"] / 1000, "end": max(offsets["from"], offsets["to"]) / 1000})
    joiner = "" if language in NO_SPACES else " "
    segments, current = [], []
    for word in words:
        if current and word["start"] - current[-1]["end"] >= PAUSE:
            segments.append(current)
            current = []
        current.append(word)
        if SENTENCE_END.search(word["word"]):
            segments.append(current)
            current = []
    if current:
        segments.append(current)
    return [{"start": part[0]["start"], "end": part[-1]["end"], "text": joiner.join(w["word"] for w in part),
             "words": part} for part in segments]


def transcribe(model, pcm, language, threads, base):
    """CrispASR on the decoded recording (16 kHz mono s16le bytes): {"segments": [...]}. The program reads one WAV
    file of this job (base.wav) and writes one JSON file beside it (base.asr.json); both are removed before this
    returns, and queue.discard_files removes them after a crash. It gets the model by its path, so it never looks for
    one online (and the container has no way out)."""
    wav = base.with_name(base.name + ".wav")
    out = base.with_name(base.name + ".asr")
    written = base.with_name(base.name + ".asr.json")
    try:
        with wave.open(str(wav), "wb") as target:
            os.chmod(wav, 0o600)
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(16000)
            target.writeframes(pcm)
        reply = subprocess.run([str(CRISPASR_BIN / "crispasr"), "-m", str(model), "-l", language, "-t", str(threads),
                                "--transcript-mode", TRANSCRIPT_MODE, "-ojf", "-of", str(out), "-np", "-nt",
                                "-f", str(wav)],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               env={"PATH": "/usr/bin:/bin", "HOME": str(base.parent), "TMPDIR": str(base.parent)},
                               check=False)
        if reply.returncode != 0:
            message = reply.stderr.decode("utf-8", "replace")[-500:]
            if memory_failure(RuntimeError(message)) or reply.returncode in (-9, 137):
                raise MemoryError("transcription ran out of memory")
            raise RuntimeError(f"transcription failed ({reply.returncode})")
        data = json.loads(written.read_text(encoding="utf-8"))
    finally:
        for path in (wav, written):
            path.unlink(missing_ok=True)
    return {"segments": segments_from(data, language)}


def diarize(root, audio, threads):
    """pyannote Community-1 on the recording (float32 samples at 16 kHz): its turns [{start, end, speaker}]."""
    import torch
    from pyannote.audio import Pipeline

    torch.set_num_threads(threads)
    pipeline = Pipeline.from_pretrained(str(root / "pyannote" / "config-runtime.yaml"))
    pipeline.to(torch.device("cpu"))
    pipeline.segmentation_batch_size = SEGMENTATION_BATCH
    annotation = pipeline({"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": 16000}).speaker_diarization
    turns = [{"start": segment.start, "end": segment.end, "speaker": speaker}
             for segment, _, speaker in annotation.itertracks(yield_label=True)]
    del pipeline, annotation
    return turns


def split_threads(threads):
    """(threads for CrispASR, threads for pyannote) while both run at once: the text takes the larger share
    (ASR_SHARE), each at least one."""
    asr = min(max(1, round(threads * ASR_SHARE)), max(1, threads - 1))
    return asr, max(1, threads - asr)


def find_speakers(root, pcm, threads):
    """pyannote's turns for the decoded recording (16 kHz mono s16le bytes)."""
    global THREADS_READY
    import numpy as np

    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    if not THREADS_READY:
        import torch
        torch.set_num_interop_threads(1)
        THREADS_READY = True
    try:
        return diarize(root, audio, threads)
    finally:
        del audio


def decode(job):
    """The recording as 16 kHz mono s16le bytes. Bound decompression before anything else, including recordings
    without duration metadata. The input only from a local file: no playlist or demuxer may reach another protocol
    (Abgleich 2026-10-15, NB-9/NB-10). The container is named (formats.py), never probed."""
    container = formats.of(job["audio"])
    if container is None:
        raise ValueError("unsupported_audio")
    decoded = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-protocol_whitelist", "file",
                              "-f", container, "-i", job["audio"],
                              "-t", str(job["max_seconds"] + 1), "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    return decoded.stdout


def work_base(job):
    """Where the job's intermediate files go: beside its other files in the private spool (<id>.wav, <id>.asr.json),
    else in a new private folder."""
    if job.get("progress"):
        return Path(job["progress"]).with_suffix("")
    return Path(tempfile.mkdtemp(prefix="transcription-")) / "job"


def process(job, reuse=False):
    progress(job, "loading")
    root = Path(job["models"])
    parameters = dict(job["options"])
    # a job queued before the change of models still names an old key (settings.LEGACY_MODELS)
    parameters["model"] = model_key(parameters["model"])
    if parameters["model"] is None:
        raise ValueError("unsupported_model")
    threads = job["threads"]
    manifest = json.loads((root / "manifest.json").read_text())
    software = versions()
    checkpoint = Checkpoint(job, manifest, software)
    job['completed'] = dict(checkpoint.completed)
    logging.disable(logging.CRITICAL)
    progress(job, "decoding")
    pcm = decode(job)
    duration = len(pcm) / 2 / 16000
    job['duration'] = duration
    if duration > job["max_seconds"]:
        raise SystemExit(3)
    if not pcm:
        raise ValueError("empty_audio")
    result = checkpoint.result
    diarizing = parameters["diarize"] and 'diarizing' not in checkpoint.completed
    turns = None
    if 'transcribing' not in checkpoint.completed:
        progress(job, "transcribing")
        began = time.monotonic()
        model = root / manifest["models"][parameters["model"]]
        if diarizing and job.get("parallel"):
            # CrispASR is a program of its own: while it writes the text, pyannote finds the speakers in this process
            # (2026-12-13; one after the other they took 27 min for a 17-min interview, about 8 of them for the
            # speakers). The job's threads are shared; the speakers wait for the text before they are assigned.
            asr_threads, speaker_threads = split_threads(threads)
            with concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="crispasr") as pool:
                text = pool.submit(transcribe, model, pcm, parameters["language"], asr_threads, work_base(job))
                speaker_error = None
                try:
                    turns = find_speakers(root, pcm, speaker_threads)
                except Exception as error:  # noqa: BLE001 - the text goes on and is kept; the error comes after
                    speaker_error = error
                result = text.result()  # an error of the transcription first: it is the one to resume from
            checkpoint.save('transcribing', safe_json(result), time.monotonic() - began)
            job['completed'] = dict(checkpoint.completed)
            if speaker_error is not None:
                raise speaker_error
        else:
            result = transcribe(model, pcm, parameters["language"], threads, work_base(job))
            checkpoint.save('transcribing', safe_json(result), time.monotonic() - began)
            job['completed'] = dict(checkpoint.completed)
    if parameters["align"] and 'aligning' not in checkpoint.completed:
        # the word timestamps come from the transcription's own encoder pass (two small heads of the model), so
        # there is no second model to run; the phase stays, so jobs, checkpoints and estimates keep their shape
        checkpoint.save('aligning', safe_json(result), 0.0)
        job['completed'] = dict(checkpoint.completed)
    if diarizing:
        progress(job, "diarizing")
        began = time.monotonic()
        if result['segments']:
            if turns is None:  # the text came from a checkpoint: the speakers alone, with all threads
                turns = find_speakers(root, pcm, threads)
            if turns:
                result = speakers.assign(turns, result)
                result["segments"] = split_speakers(result["segments"])
        checkpoint.save('diarizing', safe_json(result), time.monotonic() - began)
        job['completed'] = dict(checkpoint.completed)
        gc.collect()
        trim_memory()
    del pcm
    if not parameters["align"]:
        for segment in result["segments"]:
            segment.pop("words", None)
    result.update(duration=duration, language=parameters["language"], model=parameters["model"], cache_hit=False,
                  text=" ".join(segment.get("text", "").strip() for segment in result["segments"]),
                  versions=software)
    progress(job, "diarizing" if parameters['diarize'] else 'aligning' if parameters['align'] else 'transcribing')
    return safe_json(result)


def write_result(job, reuse=False):
    result = process(job, reuse=reuse)
    destination = Path(job["output"])
    temporary = destination.with_suffix(".result.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False))
    temporary.replace(destination)


def main():
    os.umask(0o077)
    if sys.argv[1] != "--resident":
        try:
            write_result(json.loads(Path(sys.argv[1]).read_text()))
        except Exception as error:
            if memory_failure(error):
                raise SystemExit(4) from None
            raise
        return
    for line in sys.stdin:
        job = json.loads(Path(line.strip()).read_text())
        code = 0
        try:
            write_result(job, reuse=True)
        except SystemExit as error:
            code = 3 if error.code == 3 else 1
        except Exception as error:
            code = 4 if memory_failure(error) else 1
        path = Path(job["complete"])
        temporary = path.with_suffix(".complete.tmp")
        temporary.write_text(json.dumps({"code": code}))
        temporary.replace(path)
        del job
        gc.collect()
        trim_memory()


def memory_failure(error):
    return isinstance(error, MemoryError) or any(text in str(error).lower() for text in
                                                ('out of memory', 'cannot allocate memory', "can't allocate memory",
                                                 'failed to allocate'))


if __name__ == "__main__":
    main()
