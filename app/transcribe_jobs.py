"""Optional durable job protocol of the institution's local transcription service (deploy/docker/transcribe)."""
import hashlib
import hmac
import json
import random
import re
import secrets
import time

import requests
from flask import current_app

from app import storage
from app.lang import de_en

JOB_ID = re.compile(r"[0-9a-f]{32}\Z")
# the models of the local service since 2026-12 (Cohere Transcribe 2 through CrispASR): the fast one and the accurate
# one, which is chosen when nobody chose (Ralf, 2026-10-18, for its predecessor; E5 2026-12-12: Nano for small)
MODELS = ("cohere-nano", "cohere-2b")
DEFAULT_MODEL = "cohere-2b"
# the keys of the WhisperX service before, in stored transcriptions and a server's .env: each its successor, so a
# setting or an interview of before keeps its choice and a finished part is not sent again (additive, nothing deleted)
LEGACY_MODELS = {"small": "cohere-nano", "large-v3-turbo": "cohere-2b"}
# the languages the models were trained on (model card); a guide in another language is refused with a reason
LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")


def model_key(value):
    """The model value names, an old key mapped onto its successor; None for one the service does not have."""
    value = LEGACY_MODELS.get(value, value)
    return value if value in MODELS else None


def model_label(value):
    """The name a model has on the pages: what it is good for, no product name (Ralf: no brand names in the UI)."""
    return {"cohere-nano": de_en("Schnell", "Fast"),
            "cohere-2b": de_en("Genau", "Accurate")}.get(model_key(value), value)


WHISPER_REFERENCE = ("Radford, A., Kim, J. W., Xu, T., Brockman, G., McLeavey, C., & Sutskever, I. (2023). Robust speech "
                     "recognition via large-scale weak supervision. Proceedings of the 40th International Conference on "
                     "Machine Learning, PMLR 202, 28492–28518.")
COHERE_REFERENCES = {
    "cohere-2b": "Cohere Labs. (2026). Cohere Transcribe 2 [Speech recognition model]. Hugging Face. "
                 "https://huggingface.co/CohereLabs/cohere-transcribe-2.0",
    "cohere-nano": "Cohere Labs. (2026). Cohere Transcribe 2 Nano [Speech recognition model]. Hugging Face. "
                   "https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano",
}


# what a model is called where its product counts (export head, data protection), as its model card names it
MODEL_NAMES = {"cohere-2b": "Cohere Transcribe 2", "cohere-nano": "Cohere Transcribe 2 Nano"}


def model_name(model):
    """The product name of the model a draft was made with: the service's own models by their model card, an old key
    (small, large-v3-turbo, large-v3) or an outside server's model as Whisper made it."""
    return MODEL_NAMES.get(model) or f"Whisper ({model})"


def draft_source(model):
    """(what the draft's model is called on the transcript page, (heading, [reference])) for the model a draft was
    made with. A draft of an old key (small, large-v3-turbo) or of an outside server was made by Whisper and keeps
    that source; the service's own models have the source of their model card."""
    if model in COHERE_REFERENCES:
        return model_label(model), (de_en("Automatische Transkription", "Automatic transcription"),
                                    [COHERE_REFERENCES[model]])
    return model, (de_en("Automatische Transkription: Whisper", "Automatic transcription: Whisper"), [WHISPER_REFERENCE])


def default_model(config):
    """The model of a job nobody chose one for: TRANSCRIBE_MODEL when it names a model of the local service (an old key
    counts as its successor), else cohere-2b (an unset TRANSCRIBE_MODEL reads "whisper-1", the name of the
    OpenAI-compatible route)."""
    return model_key(config.get("TRANSCRIBE_MODEL")) or DEFAULT_MODEL


class MemoryLimitError(RuntimeError):
    pass


class TransientError(RuntimeError):
    """A failure of the moment: the service unreachable or restarting, a 5xx or 429, a job lost with a restart or not
    done in time. The run tries the part again by itself after a pause (interview_transcribe.RETRY_WAITS; Ralf
    2026-10-30: a transcription broke off again and again and had to be started by hand)."""


def memory_limit_message():
    return de_en("Der Transkriptionsauftrag hat sein Speicherlimit erreicht. Bitte das Modell „Schnell“ wählen oder die Aufnahme in kürzere Teile aufteilen. Bei einem erneuten Versuch mit demselben Modell bleiben fertige Teile erhalten.",
                 "The transcription job reached its memory limit. Please choose the model “Fast” or split the recording into shorter parts. When retrying with the same model, completed parts are retained.")


def language_message(language):
    return de_en("Der Transkriptionsdienst kennt die Sprache „{lang}“ des Leitfadens nicht. Er transkribiert Arabisch, Chinesisch, Deutsch, Englisch, Französisch, Griechisch, Italienisch, Japanisch, Koreanisch, Niederländisch, Polnisch, Portugiesisch, Spanisch und Vietnamesisch.",
                 "The transcription service does not know the guide's language “{lang}”. It transcribes Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese.",
                 lang=language)


def namespace():
    return hashlib.sha256(current_app.config.get("TRANSCRIBE_URL", "").rstrip("/").encode()).hexdigest()


def _headers():
    token = current_app.config.get("TRANSCRIBE_TOKEN", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _url(job_id=""):
    return current_app.config["TRANSCRIBE_URL"].rstrip("/") + "/v1/jobs" + (f"/{job_id}" if job_id else "")


# Plausible counters of the service: up to 4 jobs computed at once (TRANSCRIBE_WORKERS) and up to 32 open jobs
# (TRANSCRIBE_MAX_PENDING); compose sets 3 and 16 since 2026-11-24. Anything above is treated as a broken reply.
MAX_RUNNING, MAX_OPEN = 4, 32


def status():
    """Only aggregate operational counters, never job ids or transcription content."""
    config = current_app.config
    if not config.get("TRANSCRIBE_JOBS") or not config.get("TRANSCRIBE_URL"):
        return {"state": "disabled", "queued": 0, "running": 0}, 200
    if config.get("TRANSCRIBE_TOKEN"):
        try:
            response = requests.get(config["TRANSCRIBE_URL"].rstrip("/") + "/v1/status", headers=_headers(),
                                    timeout=(1, 2), allow_redirects=False)
            data = response.json() if response.status_code == 200 else None
            if isinstance(data, dict) and data.get("state") in ("ready", "busy"):
                counts = {key: data.get(key) for key in ("queued", "running")}  # "free" stays inside (_free)
                if (all(type(value) is int and value >= 0 for value in counts.values())
                        and counts["running"] <= MAX_RUNNING and sum(counts.values()) <= MAX_OPEN):
                    return {"state": "busy" if any(counts.values()) else "ready", **counts}, 200
        except (requests.RequestException, ValueError):
            pass
    return {"state": "unavailable", "queued": 0, "running": 0}, 503


def relay_key():
    """The key of the internal cancel relay (/guide/internal/transcribe/cancel), "" when none can be had. Derived from
    TOKEN_KEY where the server has one: the researchers' container and the housekeeping hold it, the participants'
    containers and the Rechenknecht do not (they queue their cancels in the database, _queue). Without TOKEN_KEY from
    SECRET_KEY as before (before that it was COMPUTE_SECRET, and with it the compute container could cancel
    transcriptions; Abgleich 2026-10-15, NB-9). The development key and keys shorter than 32 characters give none."""
    from config import DEV_SECRET_KEY

    key = current_app.config.get("TOKEN_KEY") or current_app.config.get("SECRET_KEY") or ""
    if not isinstance(key, str) or len(key) < 32 or key == DEV_SECRET_KEY:
        return ""
    # the words of the derivation stay as they were before the service was renamed (2026-12): containers of both
    # versions side by side during a deploy derive the same key
    return hmac.new(key.encode(), b"askurious whisper cancel relay", hashlib.sha256).hexdigest()


def relay_url(action):
    """The internal relay of the researchers' container for action ("cancel" or "resume"), "" when none is set. Only
    that container is in the transcription network and has TRANSCRIBE_TOKEN; housekeeping and participants reach it by
    TRANSCRIBE_CANCEL_URL, whose last path step names the action."""
    url = current_app.config.get("TRANSCRIBE_CANCEL_URL") or ""
    if not url.rstrip("/").endswith("/cancel"):
        return url if action == "cancel" else ""
    return url.rstrip("/")[:-len("cancel")] + action


def here():
    """Whether this process can talk to the job service itself (the researchers' container): with TRANSCRIBE_TOKEN.
    Housekeeping has neither the key nor the transcription network; a job it polled failed as "nicht erreichbar
    (ConnectionError)" while WhisperX still computed it (deploy 2026-10-18)."""
    config = current_app.config
    return bool(config.get("TRANSCRIBE_JOBS") and config.get("TRANSCRIBE_URL") and config.get("TRANSCRIBE_TOKEN"))


def resume_relay():
    """Ask the researchers' container to take up broken-off transcriptions (interview_transcribe.resume_stale).
    Returns how many it took up; 0 when it cannot be reached (mid-deploy): housekeeping asks again next round."""
    url, secret = relay_url("resume"), relay_key()
    if not url or not secret:
        return 0
    try:
        response = requests.post(url, json={}, headers={"X-Transcribe-Cancel": secret}, timeout=(2, 30))
        taken = response.json().get("taken") if response.status_code == 200 else None
    except (requests.RequestException, ValueError, AttributeError):
        taken = None
    if type(taken) is not int:
        current_app.logger.warning("Local transcription resume relay unavailable")
        return 0
    return taken


def cancel_records(records, parts=None, allow_relay=True):
    """Cancel retained jobs on the current service, without sending a credential to an old host."""
    if not current_app.config.get("TRANSCRIBE_JOBS") or not current_app.config.get("TRANSCRIBE_URL"):
        return False
    if records is not None and not isinstance(records, dict):
        return False
    selected = {}
    for key, record in (records or {}).items():
        if parts is not None and str(key) not in {str(part) for part in parts}:
            continue
        if not isinstance(record, dict) or record.get("service") != namespace() or not JOB_ID.fullmatch(str(record.get("id", ""))):
            continue
        selected[str(key)] = {"id": record["id"], "service": record["service"]}
    if not selected:
        return True
    if not current_app.config.get("TRANSCRIBE_TOKEN"):
        if current_app.config.get("SIDE") == "participant":
            return _queue(selected)
        relay = relay_url("cancel")
        secret = relay_key()
        if allow_relay and relay and secret:
            try:
                for offset in range(0, len(selected), 32):
                    batch = dict(list(selected.items())[offset:offset + 32])
                    response = requests.post(relay, json={"jobs": batch}, headers={"X-Transcribe-Cancel": secret}, timeout=(2, 5))
                    if response.status_code != 200:
                        current_app.logger.warning("Local transcription cleanup relay unavailable")
                        return False
            except requests.RequestException:
                current_app.logger.warning("Local transcription cleanup relay unavailable")
                return False
            return True
        return False
    for record in selected.values():
        try:
            response = requests.delete(_url(record["id"]), headers=_headers(), timeout=(2, 3))
            if response.status_code not in (200, 404):
                current_app.logger.warning("Local transcription cleanup could not be confirmed")
                return False
        except requests.RequestException:
            current_app.logger.warning("Local transcription cleanup service unavailable")
            return False
    return True


def _queue(selected):
    """The participants' side: the jobs go to the table whisper_cancel, in a transaction of their own (this runs after
    the deletion's commit), and the housekeeping hands them on (drain_cancels). Their containers reach neither the
    transcription service nor the researchers' container (audit 2026-10-22, E-01, stage 2b)."""
    from app.extensions import db
    from app.models import TranscribeCancel, _random_id

    rows = [{"id": _random_id(), "job_id": record["id"], "service": record["service"], "created_at": _utcnow()}
            for record in selected.values()]
    try:
        with db.engine.begin() as con:
            con.execute(TranscribeCancel.__table__.insert(), rows)
    except Exception:  # noqa: BLE001 - the deletion itself stands; the job runs out on the service
        current_app.logger.warning("Transcription cancel could not be queued")
        return False
    return True


def _utcnow():
    from app.models import utcnow

    return utcnow()


DRAIN_BATCH = 320


def drain_cancels():
    """The housekeeping: hand the queued cancels of the participants' side on (cancel_records, through the
    researchers' container) and delete the rows that went through. Returns how many. Rows of another service than the
    current one are dropped: cancel_records would not send them anyway."""
    from app.extensions import db
    from app.models import TranscribeCancel

    rows = list(db.session.scalars(db.select(TranscribeCancel).order_by(TranscribeCancel.created_at).limit(DRAIN_BATCH)))
    if not rows:
        return 0
    records = {row.id: {"id": row.job_id, "service": row.service} for row in rows}
    if not cancel_records(records):
        db.session.rollback()
        return 0
    for row in rows:
        db.session.delete(row)
    db.session.commit()  # commit: job
    return len(rows)


def _body(path, fields):
    """Stream the recording; requests' files= would read the entire audio into a web worker."""
    boundary = secrets.token_hex(16)
    prefix = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                       for key, value in fields.items())
    prefix += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="recording"\r\n'
               'Content-Type: application/octet-stream\r\n\r\n').encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()
    size = storage.getsize(path)

    def chunks():
        yield prefix
        with storage.open(path, "rb") as source:
            remaining = size
            while remaining:
                piece = source.read(min(64 * 1024, remaining))
                if not piece:
                    raise OSError("Recording changed during upload")
                yield piece
                remaining -= len(piece)
        yield suffix

    length = len(prefix) + size + len(suffix)

    class Body:
        def __iter__(self):
            return chunks()

        def __len__(self):
            # requests otherwise adds Transfer-Encoding: chunked despite the explicit Content-Length.
            return length

    return Body(), {"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(length)}


POLL_GRACE = 600  # seconds the service may stay unreachable before a job counts as lost (a restart of a container)


def _job(job_id):
    """The job's state as (status code, data). A connection error or a 5xx is tried again for up to POLL_GRACE seconds:
    the job runs on in WhisperX while the network or a container restarts, so a short gap never fails it."""
    until = time.monotonic() + POLL_GRACE
    while True:
        try:
            response = requests.get(_url(job_id), headers=_headers(), timeout=(5, 15))
            if response.status_code < 500:
                return response.status_code, response.json() if response.status_code == 200 else {}
            if time.monotonic() >= until:
                return response.status_code, {}
        except requests.RequestException:
            if time.monotonic() >= until:
                raise
        time.sleep(5)


WAIT_FOR_PLACE = (20, 40)  # seconds between two looks for a free place in the service, at random so waiters spread


def _free():
    """Free places in the service, None when it does not say (an older service, or not reachable): then just send."""
    try:
        response = requests.get(current_app.config["TRANSCRIBE_URL"].rstrip("/") + "/v1/status", headers=_headers(),
                                timeout=(2, 5), allow_redirects=False)
        free = response.json().get("free") if response.status_code == 200 else None
    except (requests.RequestException, ValueError, AttributeError):
        return None
    return free if type(free) is int and free >= 0 else None


def _submit(path, fields, progress):
    """Sends the recording once the service has a free place. While it is full (all open places taken, or too little disk), the
    request waits here in the app instead of failing, however many come together (Ralf, 2026-10-19: 50 and more
    overlapping requests during an analysis). The service's own copy of the audio so still waits at most a few jobs,
    within the 24 hours of the privacy statement; the recording itself is kept by the app anyway. Cancelling works
    through progress(), as while the service computes."""
    while True:
        if _free() != 0:
            body, extra = _body(path, fields)
            response = requests.post(_url(), headers={**_headers(), **extra}, data=body, timeout=(5, 30))
            if response.status_code != 429:
                return response
        if progress is not None:
            progress({"stage": "waiting", "position": 0, "checked": int(time.time())})  # changes, so it is stored
        time.sleep(random.uniform(*WAIT_FOR_PLACE))


def _signature(fields):
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def _resumable(previous, fields):
    """(signature, id of the earlier job to wait for or None): the job sent before for the same part and options, if
    the service still has it. A job sent before the change of models (2026-12-12) names an old key in its options;
    the service runs it on the same model, so it is picked up instead of sent again."""
    signature = _signature(fields)
    accepted = {signature} | {_signature({**fields, "model": old}) for old, new in LEGACY_MODELS.items()
                              if new == fields["model"]}
    if not (isinstance(previous, dict) and previous.get("service") == namespace()
            and previous.get("options") in accepted):
        return signature, None
    candidate = str(previous.get("id", ""))
    if JOB_ID.fullmatch(candidate):
        code, data = _job(candidate)
        if code == 200 and data.get("state") not in ("failed", "cancelled"):
            return previous["options"], candidate
    return signature, None


def transcribe(path, language, prompt, previous=None, created=None, progress=None, model=None, diarize=None):
    """One job of the service for the recording at path. diarize=None follows TRANSCRIBE_DIARIZE; False sends a part
    that holds one voice without speaker assignment (Zoom's file per person: the app sets its speaker itself)."""
    config = current_app.config
    if language not in LANGUAGES:
        raise RuntimeError(language_message(language))
    fields = {"model": model_key(model) or default_model(config), "language": language, "prompt": prompt,
              "align": str(bool(config.get("TRANSCRIBE_ALIGN", True))).lower(),
              "diarize": str(bool(config.get("TRANSCRIBE_DIARIZE", True)) and diarize is not False).lower()}
    signature, job_id = _resumable(previous, fields)
    if job_id is None:
        response = _submit(path, fields, progress)
        if response.status_code != 202:
            raise (TransientError if response.status_code >= 500 or response.status_code == 429 else RuntimeError)(de_en("Der Transkriptionsdienst nimmt den Auftrag nicht an ({s}).",
                                     "The transcription service does not accept the job ({s}).", s=response.status_code))
        job_id = str(response.json().get("id", ""))
        if not JOB_ID.fullmatch(job_id):
            raise RuntimeError(de_en("Ungültige Antwort des Transkriptionsdienstes.", "Invalid response from the transcription service."))
    record = {"id": job_id, "service": namespace(), "options": signature}
    if created is not None:
        try:
            created(record)
        except BaseException:
            cancel_records({"job": record})
            raise
    limit = int(config.get("TRANSCRIBE_TIMEOUT") or 21600)
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        code, data = _job(job_id)
        if code == 200 and data.get("state") == "queued":  # the limit counts from the start of computing, not the wait
            deadline = time.monotonic() + limit
        if code != 200:  # 404: the service lost it with a restart; a new try sends the part again
            raise (TransientError if code == 404 or code >= 500 else RuntimeError)(de_en("Der Transkriptionsauftrag ist nicht mehr erreichbar ({s}).",
                                     "The transcription job can no longer be reached ({s}).", s=code))
        if progress is not None and data.get("state") in ("queued", "running"):
            stage = data.get("stage")
            position = data.get("position", 0)
            stage = stage if isinstance(stage, str) and stage in {"queued", "loading", "decoding", "transcribing", "aligning", "diarizing"} else data["state"]
            position = position if type(position) is int and 0 <= position <= 8 else 0
            try:
                value = {"stage": stage, "position": position}
                estimate = data.get('estimate')
                if isinstance(estimate, dict) and type(estimate.get('seconds')) is int and 0 < estimate['seconds'] <= 7 * 86400:
                    value.update(eta_until=round((time.time() + estimate['seconds']) / 60) * 60,
                                 eta_sampled=estimate.get('sampled') is True, eta_overdue=estimate.get('overdue') is True)
                    low, high = estimate.get('low_seconds'), estimate.get('high_seconds')
                    if type(low) is int and type(high) is int and 0 < low <= high <= 7 * 86400:
                        value.update(eta_low_until=round((time.time() + low) / 60) * 60,
                                     eta_high_until=round((time.time() + high) / 60) * 60)
                progress(value)
            except BaseException:
                cancel_records({"job": record})
                raise
        if data.get("state") == "done":
            return data["result"]
        if data.get("state") in ("failed", "cancelled"):
            if data.get('error') == 'memory_limit':
                raise MemoryLimitError(memory_limit_message())
            if data.get("error") == "duration_limit":
                raise RuntimeError(de_en("Der Aufnahmeteil ist länger, als der Transkriptionsdienst je Teil annimmt (in der Regel 3 Stunden). Bitte vor der Transkription aufteilen.",
                                         "The recording part is longer than the transcription service takes per part (usually 3 hours). Please split it before transcription."))
            # cancelled or failed otherwise (a restart of the service ends its jobs): tried again; a cancel by
            # "Abbrechen" ends the run before that, as it is no longer the interview's current one
            raise TransientError(de_en("Der Transkriptionsauftrag wurde abgebrochen oder konnte nicht verarbeitet werden.",
                                     "The transcription job was cancelled or could not be processed."))
        time.sleep(5)
    # Timeout ends the app's wait, not a still-running durable job. Its retained id allows a later retry.
    raise TransientError(de_en("Der Auftrag ist noch nicht fertig. Bitte später erneut starten; fertige Teile bleiben erhalten.",
                             "The job is not finished yet. Please start again later; completed parts are retained."))
