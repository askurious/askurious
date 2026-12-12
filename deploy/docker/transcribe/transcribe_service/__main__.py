import fcntl
import json
import os
import threading

from waitress import serve

from .api import create_app
from .queue import Queue
from .settings import MODELS, Settings
from .worker import run


def cpu_features_missing(cpuinfo="/proc/cpuinfo"):
    """The CPU features of the build (x86-64-v3) that this machine lacks: [] when all are there or it cannot tell."""
    try:
        with open(cpuinfo) as source:
            flags = next((line.split(":", 1)[1].split() for line in source if line.startswith("flags")), None)
    except OSError:
        return []
    if flags is None:
        return []
    return [name for name in ("avx2", "fma", "f16c") if name not in flags]


def preflight():
    """The settings, models and CPU the service needs, checked without starting it: SystemExit with the reason.
    deploy/docker/transcribe/check-image.sh runs it in a container of its own before a deploy replaces the running
    service (deploy 2026-12-12). Returns the settings and the models' manifest."""
    settings = Settings.environment()
    if (len(settings.token) < 32 or not 1 <= settings.threads <= 8 or not 60 <= settings.max_seconds <= 21600
            or not 1 <= settings.workers <= 4 or not 1 <= settings.max_pending <= 32
            or not 1024 <= settings.cache_memory_mb <= 16384):
        raise SystemExit("TRANSCRIBE_TOKEN must have at least 32 characters; TRANSCRIBE_THREADS must be 1..8; "
                         "TRANSCRIBE_MAX_SECONDS must be 60..21600; TRANSCRIBE_WORKERS must be 1..4; "
                         "TRANSCRIBE_MAX_PENDING must be 1..32; TRANSCRIBE_CACHE_MB must be 1024..16384.")
    manifest = settings.models / "manifest.json"
    if not manifest.is_file():
        raise SystemExit("Prepare the local model volume before starting the service.")
    data = json.loads(manifest.read_text())
    if not all((settings.models / data.get("models", {}).get(name, "-")).is_file() for name in MODELS):
        raise SystemExit("The local model volume is incomplete: prepare it again (python -m transcribe_service.prepare).")
    required = ("pyannote/config-runtime.yaml", "pyannote/segmentation/pytorch_model.bin",
                "pyannote/embedding/pytorch_model.bin", "pyannote/plda/plda.npz", "pyannote/plda/xvec_transform.npz")
    if not all((settings.models / name).is_file() for name in required):
        raise SystemExit("The local diarization assets are incomplete.")
    missing = cpu_features_missing()
    if missing:
        raise SystemExit("This CPU lacks " + ", ".join(missing) + ", which the transcription program was built for "
                         "(transcribe/Dockerfile, GGML_FLAGS).")
    return settings, data


def main():
    os.umask(0o077)
    settings, data = preflight()
    from .integrity import problems

    wrong = problems(settings.models, data)  # only the hashed models may load (osv-accepted.txt)
    if wrong:
        raise SystemExit("The model volume does not match manifest.json: " + "; ".join(wrong[:5]))
    queue = Queue(settings)
    lock = (settings.state / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stop_event = threading.Event()
    # One lock for the whole service: its slots are threads of this process. Unfinished jobs go back to the queue
    # once, before any slot starts, so that no slot requeues a job another slot is already computing.
    queue.recover()
    workers = [threading.Thread(target=run, args=(queue, stop_event), kwargs={"recover": False}, daemon=True,
                                name=f"transcription-worker-{number}") for number in range(1, settings.workers + 1)]
    for worker in workers:
        worker.start()
    try:
        serve(create_app(queue, ready=lambda: all(worker.is_alive() for worker in workers)), host="0.0.0.0", port=8091, threads=4,
              connection_limit=32, max_request_body_size=settings.max_bytes + 1024 * 1024,
              channel_timeout=30, ident="")
    finally:
        stop_event.set()
        queue.wake.set()  # an Event: every waiting slot wakes up
        lock.close()


if __name__ == "__main__":
    main()
