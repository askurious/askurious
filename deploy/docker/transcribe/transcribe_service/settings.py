import os
from dataclasses import dataclass
from pathlib import Path


def _env(name, default=""):
    """TRANSCRIBE_<name>, else its name until 2026-12 (WHISPER_<name>), else the default; empty counts as unset."""
    for key in ("TRANSCRIBE_" + name, "WHISPER_" + name):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    return default


@dataclass(frozen=True)
class Settings:
    state: Path
    models: Path
    token: str
    threads: int = 4
    max_bytes: int = 400 * 1024 * 1024
    max_seconds: int = 10800  # per recording part; 60 minutes until 2026-11-05 (interview D-01 ran 102 minutes)
    max_pending: int = 8
    job_seconds: int = 21600
    queue_seconds: int = 86400
    result_seconds: int = 3600
    min_free_mb: int = 2048
    min_host_memory_mb: int = 4096
    max_host_load: float = 12.0
    app_health: str = ""
    cache_idle_seconds: int = 300
    cache_jobs: int = 8
    cache_memory_mb: int = 3072
    # parallel jobs (2026-11-24, VM with 27 vCPU and 56 GiB): every slot is its own thread with its own resident
    # process and model; any free slot takes the next queued job, so no slot waits for a kind of recording
    workers: int = 1
    # kept for an older .env (TRANSCRIBE_KEEP_WEIGHTS): the transcription runs as a program of its own (CrispASR), whose
    # memory is free again before the speakers are assigned, so there is nothing to keep loaded
    keep_weights: bool = False
    # text (CrispASR) and speakers (pyannote) of a job at once, its threads shared (2026-12-13): faster, but a slot then
    # holds both models, about 6.6 instead of 4.6 GiB; with 3 slots more than the 18 GiB of compose.yaml (README)
    parallel: bool = False

    @classmethod
    def environment(cls):
        return cls(
            Path(_env("STATE", "/state")),
            Path(_env("MODELS_DIR", "/models")),
            _env("TOKEN"),
            threads=int(_env("THREADS", "4")),
            max_seconds=int(_env("MAX_SECONDS", "10800")),
            max_host_load=float(_env("MAX_LOAD", "12")),
            app_health=_env("APP_HEALTH"),
            max_pending=int(_env("MAX_PENDING", "8")),
            cache_memory_mb=int(_env("CACHE_MB", "3072")),
            workers=int(_env("WORKERS", "1")),
            keep_weights=_env("KEEP_WEIGHTS").lower() in {"1", "true"},
            parallel=_env("PARALLEL").lower() in {"1", "true"},
        )


# the models of the service (prepare.py writes one GGUF file of each): the fast one and the accurate one
MODELS = ("cohere-nano", "cohere-2b")
# keys of the earlier WhisperX service, still in stored settings, the app's .env and jobs queued before the change:
# each names the model of the new service that takes its place (the quick choice, the accurate default)
LEGACY_MODELS = {"small": "cohere-nano", "large-v3-turbo": "cohere-2b", "whisper-1": "cohere-nano"}
# the languages both models were trained on (model card of Cohere Transcribe 2); they decode with the language set
LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")


def model_key(value):
    """The model a request names, an old key mapped onto its successor; None for an unknown one."""
    value = LEGACY_MODELS.get(value, value)
    return value if value in MODELS else None


def options(fields):
    model = model_key(fields.get("model", "cohere-nano"))
    if model is None:
        raise ValueError("unsupported_model")
    language = fields.get("language", "de")
    if language not in LANGUAGES:
        raise ValueError("unsupported_language")
    # the prompt of the app (the guide's title and themes) is kept in the options, so a job's identity stays as
    # before, but the model takes no prompt (transcribe/README.md, "Pipeline")
    out = {"model": model, "language": language, "prompt": str(fields.get("prompt", ""))[:600]}
    for key in ("align", "diarize"):
        value = str(fields.get(key, "true")).lower()
        if value not in {"true", "false", "1", "0"}:
            raise ValueError("invalid_options")
        out[key] = value in {"true", "1"}
    return out
