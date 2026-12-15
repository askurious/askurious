"""Datei hochladen: participants answer with photos or PDF files (experimental, feature "file_upload").

Each element has slots for at most `max_files` files (1 to 10); a required element needs at least one. A slot takes an
image (JPEG, PNG, WebP; HEIC where the server can read it) or, unless the element takes images only, a PDF, and,
where the element asks for it, a short description. On a phone the field offers camera and gallery; "nur direkt
aufnehmen" asks for the camera (the browser decides, the attribute capture is a wish).

The files travel with the page itself (multipart), as the voice message does (items/voice.py): participant-files.js
makes an image smaller before the page goes, the server reads every file again (app/upload_check.py: images written
anew without metadata, PDFs written anew as their pages alone and refused with JavaScript, embedded files or
actions). A file is written only when the page passes and the person goes forward (commit, called in
runtime.go_forward); an error on the page, "Back" or the language switch keep the files given before (discard), and
a file whose page was not stored after all goes when the request ends (_settle). Bounds: MAX_BYTES per file, the
page as a whole (records, routing), FILES_MAX_MB per survey and the sender's share of it (limits.allow_files_bytes),
the work of reading per sender, counted before a file is read (limits.allow_file_work), the free disk.

Files lie outside everything Askurious serves: instance/participant-files/<survey uid>/<pid>/<item id>-<random>.<ext>.
They go with the participation (deleting one, a declined consent, a test run), with the period "answers" of the survey
(app/retention.py) and with the survey; `run` sweeps files no participation names any more. Researchers see them on
the page "Dateien der Teilnehmenden" (surveys/files.py) and download them as a ZIP; they never go to an AI, an
agent or a program interface, and the results page only counts them.

  answer = {"files": [{"file": "12-<32 hex>.jpg", "kind": "image" | "pdf", "bytes": int, "text": "..."}]}
  (None when nothing was given)"""
import contextlib
import os
import re
import secrets
import tempfile
import time
import zipfile
from types import SimpleNamespace

from flask import current_app, g, has_request_context, request_tearing_down
from sqlalchemy import event
from sqlalchemy.orm import Session

from app import limits, links, storage, upload_check
from app.extensions import db
from app.items import file_upload_web, register
from app.items.base import AnswerError, FactSheet, ItemType, in_lang, r_flag, r_int, whole
from app.lang import Both
from app.models import Response, Survey
from app.ui_i18n import pick, tr

FEATURE = "file_upload"
MAX_BYTES = 8 * 1024 * 1024  # one file as sent
EXTRA_BYTES = 8 * 1024 * 1024  # what the files of a page may add to the form at most: the page stays below 10 MB
MIN_FILES, MAX_FILES, DEFAULT_FILES = 1, 10, 1
MAX_TEXT = 1000
EXT = {"image/jpeg": "jpg", "image/png": "png", "application/pdf": "pdf"}
FILE_RE = re.compile(r"\d{1,12}-[a-f0-9]{32}\.(jpg|png|pdf)\Z")
PID_RE = re.compile(r"[A-Za-z0-9_-]{1,40}\Z")
STALE_HOURS = 48  # a file no participation names (the page was never stored) goes after this
USED_SECONDS = 5  # how long the bytes of a survey's files are counted once (closed(), per process)
USED_NEAR = 0.8  # from this share of FILES_MAX_MB on they are counted anew for every file: other processes write too
PDF_WORK = 10  # what reading a PDF counts against the sender's work (an image: its megapixels)
_PENDING = "files_pending"
_WRITTEN = "files_written"
_CLEAR = "files_clear"
_DOOMED = "files_doomed"
_used = {}  # survey uid -> (time counted, bytes)

MESSAGES = {
    "de": {"required": "Bitte laden Sie mindestens eine Datei hoch.",
           "type": "Diese Datei kann nicht angenommen werden. Bitte wählen Sie ein Foto oder Bild (JPEG, PNG, WebP).",
           "type_pdf": "Diese Datei kann nicht angenommen werden. Bitte wählen Sie ein Foto, ein Bild oder ein PDF.",
           "large": "Die Datei ist zu groß (höchstens 8 MB).",
           "image": "Das Bild konnte nicht gelesen werden. Bitte wählen Sie ein anderes.",
           "busy": "Gerade werden viele Bilder verarbeitet. Bitte senden Sie die Seite gleich noch einmal.",
           "active": "Dieses PDF enthält Skripte, eingebettete Dateien oder Formularaktionen und kann deshalb nicht "
                     "angenommen werden. Bitte speichern Sie es ohne diese Inhalte (z. B. über „Drucken als PDF“).",
           "encrypted": "Dieses PDF ist verschlüsselt und kann nicht angenommen werden.",
           "pdf": "Das PDF konnte nicht gelesen werden. Bitte wählen Sie eine andere Datei.",
           "full": "Dateien können gerade nicht gespeichert werden.",
           "refused": "Die Datei konnte nicht angenommen werden. Bitte wählen Sie sie noch einmal."},
    "en": {"required": "Please upload at least one file.",
           "type": "This file cannot be accepted. Please choose a photo or image (JPEG, PNG, WebP).",
           "type_pdf": "This file cannot be accepted. Please choose a photo, an image or a PDF.",
           "large": "The file is too large (at most 8 MB).",
           "image": "The image could not be read. Please choose another one.",
           "busy": "Many images are being processed right now. Please send the page again in a moment.",
           "active": "This PDF contains scripts, embedded files or form actions and therefore cannot be accepted. "
                     "Please save it without them (e.g. with “Print to PDF”).",
           "encrypted": "This PDF is encrypted and cannot be accepted.",
           "pdf": "The PDF could not be read. Please choose another file.",
           "full": "Files cannot be stored at the moment.",
           "refused": "The file could not be accepted. Please choose it again."},
}


# --- the files ---------------------------------------------------------------------------------------------------


def root():
    return storage.area("participant-files")


def folder(survey_uid, pid):
    if not PID_RE.match(str(pid or "")):
        return None
    return os.path.join(root(), survey_uid, pid)


def files_of(answer):
    """The stored files of an answer, [] for none (and for entries this module does not write)."""
    found = (answer or {}).get("files") if isinstance(answer, dict) else None
    return [f for f in found if isinstance(f, dict) and FILE_RE.match(str(f.get("file") or ""))] \
        if isinstance(found, list) else []


def path(survey_uid, pid, name):
    """The file `name` of a participation, or None if there is none (also when the name is not one this module
    writes)."""
    where = folder(survey_uid, pid)
    if not where or not FILE_RE.match(str(name or "")):
        return None
    full = os.path.join(where, name)
    return full if storage.isfile(full) else None


def used_bytes(survey_uid, fresh=False):
    """Bytes the files of a survey take on the disk, counted at most every USED_SECONDS per process (fresh: now)."""
    now = time.monotonic()
    seen = _used.get(survey_uid)
    if seen and not fresh and now - seen[0] < USED_SECONDS:
        return seen[1]
    total = 0
    for top, _, names in storage.walk(os.path.join(root(), survey_uid)):
        for name in names:
            with contextlib.suppress(OSError):  # removed meanwhile
                total += storage.getsize(os.path.join(top, name))
    _used[survey_uid] = (now, total)
    return total


def closed(survey_uid, size=0):
    """Why a file of `size` bytes cannot be stored now, or None: the survey holds FILES_MAX_MB already, or the disk
    would keep less than STORAGE_MIN_FREE_MB."""
    cap = int(current_app.config["FILES_MAX_MB"]) * 1024 * 1024
    taken = used_bytes(survey_uid)
    if taken + max(size, 1) > cap * USED_NEAR:  # near the bound the count of this process alone is not enough
        taken = used_bytes(survey_uid, fresh=True)
    if taken + max(size, 1) > cap:
        return "survey"
    try:
        free = storage.disk_usage(storage.root()).free
    except OSError:
        return None
    if free - size < int(current_app.config.get("STORAGE_MIN_FREE_MB") or 0) * 1024 * 1024:
        return "disk"
    return None


def used(survey):
    return any(i.type == "file_upload" for b in survey.blocks for i in b.items)


def records(survey):
    """Bytes a page of `survey` may carry in files beyond the form: EXTRA_BYTES where it has the element, else 0."""
    return EXTRA_BYTES if survey is not None and used(survey) else 0


def records_of(uid):
    """The same for the survey behind the participant link `uid` (the form size of a page, app/factory/routing.py)."""
    return records(links.resolve(uid) if uid else None)


def remove_survey(survey_uid):
    """Every file of a survey (the period "answers", deleting the survey)."""
    storage.rmtree(os.path.join(root(), survey_uid), ignore_errors=True)
    _used.pop(survey_uid, None)


def export_name(item, pid, number, entry):
    """The name of a file in the ZIP and in the column <code>_dateien: <code>_<pid>_<number>.<ext>."""
    return f"{item.code}_{pid}_{number}.{entry['file'].rsplit('.', 1)[1]}"


def zip_file(survey, responses):
    """The files of these participations as a ZIP, named as in <code>_dateien; JPEG, PNG and PDF are compressed
    already: stored, not deflated again. In a temporary file that goes to the disk past 16 MB."""
    items = [i for b in survey.blocks for i in b.items if i.type == "file_upload"]
    buf = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)  # noqa: SIM115 (handed to send_file, which closes it)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for r in responses:
            for item in items:
                for number, entry in enumerate(files_of((r.answers or {}).get(str(item.id))), start=1):
                    full = path(survey.uid, r.pid, entry["file"])
                    if full:
                        with storage.open(full, "rb") as source:
                            z.writestr(export_name(item, r.pid, number, entry), source.read())
    buf.seek(0)
    return buf


def find(survey, pid, name):
    """(item, pid, number, entry) of the file `name` that an answer of the participation `pid` of `survey` names, or
    None: a file is handed out only while an answer holds it."""

    if not PID_RE.match(str(pid or "")) or not FILE_RE.match(str(name or "")):
        return None
    response = db.session.scalar(db.select(Response).filter_by(survey_id=survey.id, pid=pid))
    for item in (i for b in survey.blocks for i in b.items if i.type == "file_upload") if response else ():
        for number, entry in enumerate(files_of((response.answers or {}).get(str(item.id))), start=1):
            if entry["file"] == name:
                return item, pid, number, entry
    return None


def listing(survey, responses):
    """[(response, [(item, number, entry, name in the ZIP)])] of the participations that sent files, for the page
    "Dateien der Teilnehmenden"; only files that are there."""
    items = [i for b in survey.blocks for i in b.items if i.type == "file_upload"]
    out = []
    for r in responses:
        found = [(item, number, entry, export_name(item, r.pid, number, entry)) for item in items
                 for number, entry in enumerate(files_of((r.answers or {}).get(str(item.id))), start=1)
                 if path(survey.uid, r.pid, entry["file"])]
        if found:
            out.append((r, found))
    return out


# --- written only when the page goes on ---------------------------------------------------------------------------


def _write(survey_uid, pid, name, data):
    where = folder(survey_uid, pid)
    storage.makedirs(where, exist_ok=True)
    with storage.open(os.path.join(where, name), "xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    seen = _used.get(survey_uid)
    if seen:
        _used[survey_uid] = (seen[0], seen[1] + len(data))
    if has_request_context():
        g.setdefault(_WRITTEN, []).append((survey_uid, pid, name))


@request_tearing_down.connect
def _settle(sender, **extra):
    """The request ends: a file written with its page that no answer names (the page was not stored after all: the
    commit failed, or an error came after the files were written) goes now, not only with the sweep. Never raises."""
    written = g.pop(_WRITTEN, None) if has_request_context() else None
    if not written:
        return
    try:
        db.session.rollback()  # what was not committed by now is not stored
        for uid, pid in {(uid, pid) for uid, pid, _ in written}:
            answers = db.session.scalar(db.select(Response.answers).join(Survey, Survey.id == Response.survey_id)
                                        .filter(Survey.uid == uid, Response.pid == pid))
            named = {f["file"] for a in (answers or {}).values() for f in files_of(a)}
            for name in (n for u, p, n in written if (u, p) == (uid, pid) and n not in named):
                full = path(uid, pid, name)
                if full:
                    storage.remove(full)
                    _used.pop(uid, None)
    except Exception as e:  # noqa: BLE001 - the end of a request; the sweep takes what stays
        current_app.logger.warning("Files of a page not stored were not removed: %s", type(e).__name__)


def commit():
    """Write the files of the page that is left forward, before their reference is committed (a unique name each;
    a failed commit leaves files no answer names, which `run` sweeps). Files replaced or removed go after the
    commit."""
    if not has_request_context():
        return

    for p in g.pop(_PENDING, []):
        response = p["response"]
        for name, data in p["writes"]:
            _write(response.survey.uid, response.pid, name, data)
        for name in p["clears"]:
            db.session.info.setdefault(_CLEAR, []).append((response.survey.uid, response.pid, name))


def discard(response):
    """The page does not go on: new files are dropped and the answer keeps the files given before (with what was
    typed then); removing a file without a new one stands, its file goes with the next sweep."""
    if not has_request_context():
        return
    pending = g.pop(_PENDING, [])
    stored = dict(response.answers or {})
    for p in pending:
        if p["response"] is not response or not p["writes"]:
            continue
        key = str(p["item"])
        if p["previous"] is None:
            stored.pop(key, None)
        else:
            stored[key] = p["previous"]
        g.files_dropped = {*g.get("files_dropped", ()), p["item"]}  # the page shown again says so
    if pending:
        response.answers = stored


@event.listens_for(Session, "before_flush")
def _note_doomed(session, flush_context, instances):
    """A participation that goes takes its files along, once the deletion is committed."""

    for obj in session.deleted:
        if isinstance(obj, Response) and obj.pid and obj.survey is not None:
            session.info.setdefault(_DOOMED, []).append((obj.survey.uid, obj.pid))


@event.listens_for(Session, "after_commit")
def _after_commit(session):
    for uid, pid in session.info.pop(_DOOMED, []):
        where = folder(uid, pid)
        if where:
            storage.rmtree(where, ignore_errors=True)
            _used.pop(uid, None)
    for uid, pid, name in session.info.pop(_CLEAR, []):
        full = path(uid, pid, name)
        if full:
            try:
                storage.remove(full)
            except OSError as e:
                current_app.logger.warning("Old file %s/%s/%s could not be removed: %s", uid, pid, name, e)
        _used.pop(uid, None)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    session.info.pop(_DOOMED, None)
    session.info.pop(_CLEAR, None)


def run(now=None):
    """Sweep what no participation holds any more: folders of deleted surveys, of participations deleted in bulk,
    and files no answer names (a page never stored, a file replaced while the commit failed), after STALE_HOURS.
    Returns the number of folders and files removed. Never raises."""

    base = root()
    if not storage.isdir(base):
        return 0
    cutoff = (now.timestamp() if now else time.time()) - STALE_HOURS * 3600
    gone = 0
    try:
        for uid in storage.listdir(base):
            survey = db.session.scalar(db.select(Survey).filter_by(uid=uid))
            if survey is None:
                remove_survey(uid)
                gone += 1
                continue
            folders = storage.listdir(os.path.join(base, uid))
            named = {}
            for start in range(0, len(folders), 500):
                rows = db.session.execute(db.select(Response.pid, Response.answers).filter(
                    Response.survey_id == survey.id, Response.pid.in_(folders[start:start + 500]))).all()
                named.update({pid: {f["file"] for a in (answers or {}).values() for f in files_of(a)}
                              for pid, answers in rows})
            for pid in folders:
                where = os.path.join(base, uid, pid)
                if pid not in named:
                    if storage.getmtime(where) < cutoff:
                        storage.rmtree(where, ignore_errors=True)
                        gone += 1
                    continue
                for name in storage.listdir(where):
                    full = os.path.join(where, name)
                    if name not in named[pid] and storage.getmtime(full) < cutoff:
                        storage.remove(full)
                        _used.pop(uid, None)
                        gone += 1
    except OSError as e:
        current_app.logger.error("Files of participants not swept: %s", e)
    return gone


# --- the item type -----------------------------------------------------------------------------------------------


def _read(upload, images_only, m, survey):
    """(bytes, mime, kind) of an uploaded file as it is kept, or AnswerError with the message for the person. What
    reading it costs is counted for the sender before it is read."""
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise AnswerError(m["large"])
    found = upload_check.sniff(data[:1024])
    if found is None or (found == "pdf" and images_only):
        raise AnswerError(m["type" if images_only else "type_pdf"])
    try:
        work = PDF_WORK if found == "pdf" else upload_check.megapixels(data)
        if not limits.allow_file_work(survey, work):
            current_app.logger.warning("File not read for survey %s: the sender's work is used up", survey.uid)
            raise AnswerError(m["busy"])
        if found == "pdf":
            return upload_check.pdf_rewrite(data), "application/pdf", "pdf"
        kept, mime = upload_check.rewrite(data)
    except upload_check.Refused as e:
        raise AnswerError(m.get(e.reason) or m["pdf" if found == "pdf" else "image"]) from e
    return kept, mime, "image"


@register
class FileUpload(ItemType):
    key = "file_upload"
    # what other modules ask of the files (app.items.get("file_upload").files): they reach this module through the
    # registry, so the modules around every page do not import it (tests/platform/test_import_cycles.py)
    files = SimpleNamespace(used=used, root=root, records=records_of, remove_survey=remove_survey, commit=commit,
                            discard=discard, run=run, find=find, listing=listing, path=path, export_name=export_name,
                            zip_file=zip_file)
    experimental = FEATURE
    label = Both("Datei hochladen", "File upload")
    short = Both("Foto oder Datei senden", "Send a photo or file")
    description = Both("Teilnehmende laden Fotos, Bilder oder PDF-Dateien hoch, auf Wunsch mit einer kurzen Beschreibung",
                       "Participants upload photos, images or PDF files, with a short description if you wish")
    order = 23
    fact_sheet = FactSheet(
        "structure",
        keywords=["Datei", "File", "Foto", "Photo", "Upload", "Hochladen", "Bild", "Image", "PDF", "Kamera", "Camera"],
        can=[("Teilnehmende laden bis zu zehn Fotos, Bilder oder PDF-Dateien hoch, auf Wunsch je mit einer "
              "Beschreibung.", "Participants upload up to ten photos, images or PDF files, each with a description "
              "if you wish.")],
        good_for=[("Fotos aus dem Alltag (Photovoice, Tagebuch)", "Photos from everyday life (photovoice, diary)"),
                  ("Belege oder Dokumente, die Teilnehmende ohnehin haben", "Receipts or documents participants "
                   "already have")],
        not_for=[("Video, Ton oder Office-Dateien", "Video, sound or office files"),
                 ("Angaben, die sich als Frage erheben lassen", "Information that a question can collect")],
        designs=["cross", "panel"],
        examples=[("Fotografieren Sie einen Ort, an dem Sie sich wohlfühlen.",
                   "Take a photo of a place where you feel at ease.")],
    )
    result_kind = "auto"  # the columns stay off the page (result_column); results.py shows results() instead
    allowed_in_loop = False  # one set of files per item and participation
    allowed_in_separated = False
    import_rules = {"max_files": r_int(MIN_FILES, MAX_FILES), "images_only": r_flag, "capture": r_flag,
                    "describe": r_flag}

    def default_config(self):
        return {"max_files": DEFAULT_FILES, "images_only": False, "capture": False, "describe": True}

    def default_texts(self, lang):
        return {"question": tr(lang, "Bitte laden Sie ein Foto hoch.", "Please upload a photo.")}

    def max_files(self, item):
        n = (item.config or {}).get("max_files")
        return min(max(int(n), MIN_FILES), MAX_FILES) if isinstance(n, int) else DEFAULT_FILES

    def images_only(self, item):
        c = item.config or {}
        return bool(c.get("images_only") or c.get("capture"))

    def capture(self, item):
        return bool((item.config or {}).get("capture"))

    def describe(self, item):
        return bool((item.config or {}).get("describe", True))

    def accept(self, item):
        """The attribute accept of the file fields."""
        return "image/*" if self.images_only(item) else "image/*,application/pdf"

    def slots(self, item, answer):
        """[(number, stored entry or None)] for the page: one row per possible file."""
        stored = files_of(answer)
        return [(n, stored[n - 1] if n <= len(stored) else None) for n in range(1, self.max_files(item) + 1)]

    def update_from_form(self, item, form, lang, structural):
        super().update_from_form(item, form, lang, structural)
        if structural:
            n = whole(str(form.get("max_files", "")).strip())
            item.config = {**(item.config or {}),
                           "max_files": min(max(n, MIN_FILES), MAX_FILES) if n else DEFAULT_FILES,
                           "images_only": bool(form.get("images_only")), "capture": bool(form.get("capture")),
                           "describe": bool(form.get("describe"))}

    # --- answers ---------------------------------------------------------------------------------------------

    def _participation(self):
        response = g.get("participation") if has_request_context() else None
        return response if response is not None and getattr(response, "pid", None) else None

    def _previous(self, item, response):
        old = (response.answers or {}).get(str(item.id)) if response is not None else None
        return old if files_of(old) else None

    def _text(self, item, form, n):
        if not self.describe(item):
            return ""
        return str(form.get(f"i{item.id}_text_{n}", "") or "").strip()[:MAX_TEXT]

    def _new_file(self, item, response, upload, m):
        """(entry, (name, bytes)) of a file sent in a slot, or AnswerError."""
        if response is None or not folder(response.survey.uid, response.pid):
            raise AnswerError(m["refused"])
        data, mime, kind = _read(upload, self.images_only(item), m, response.survey)
        why = closed(response.survey.uid, len(data))
        if not why and not limits.allow_files_bytes(response.survey, len(data)):
            why = "sender"
        if why:
            current_app.logger.warning("File refused for survey %s: %s", response.survey.uid, why)
            raise AnswerError(m["full"])
        name = f"{item.id}-{secrets.token_hex(16)}.{EXT[mime]}"
        return {"file": name, "kind": kind, "bytes": len(data)}, (name, data)

    def parse_answer(self, item, form, lang="de", meta=None):
        m = pick(MESSAGES, lang)
        response = self._participation()
        previous = self._previous(item, response)
        stored = files_of(previous)
        files = file_upload_web.sent_files()
        kept, writes, clears = [], [], []
        for n in range(1, self.max_files(item) + 1):
            upload = files.get(f"i{item.id}_file_{n}") if files else None
            old = stored[n - 1] if n <= len(stored) else None
            text = self._text(item, form, n)
            if upload is not None and upload.filename:
                entry, write = self._new_file(item, response, upload, m)
                writes.append(write)
                if old:
                    clears.append(old["file"])
            elif old and form.get(f"i{item.id}_drop_{n}") != "1":
                entry = {k: v for k, v in old.items() if k != "text"}
            else:
                if old:
                    clears.append(old["file"])
                continue
            kept.append({**entry, **({"text": text} if text else {})})
        if writes or clears:
            g.setdefault(_PENDING, []).append({"response": response, "item": item.id, "writes": writes,
                                               "clears": clears, "previous": previous})
        if not kept:
            if item.required:
                raise AnswerError(m["required"])
            return None
        return {"files": kept}

    def display_value(self, item, form, meta=None):
        return self._previous(item, self._participation())

    def is_missing(self, item, answer):
        return not files_of(answer)

    def fixed_summary(self, item, answer, lang):
        n = len(files_of(answer))
        return [("", tr(lang, "{n} Datei(en) gespeichert", "{n} file(s) stored", n=n))] if n else []

    def dummy_fields(self, item, rng, meta, answers=None):
        return {}  # dummy participations send no files

    # --- results: counts only --------------------------------------------------------------------------------

    def result_column(self, item, column):
        return None, "", None  # one line for the element instead (results(), surveys/_file_results.html)

    def results(self, item, table, lang, passes=()):
        """How many persons sent files, how many files and of which kind; nothing of their content."""
        persons = images = pdfs = described = 0
        for row in table:
            response = table.numbered.get(row.get("resp_id"))
            found = files_of((response.answers or {}).get(str(item.id))) if response is not None else []
            if found:
                persons += 1
                images += sum(f.get("kind") == "image" for f in found)
                pdfs += sum(f.get("kind") == "pdf" for f in found)
                described += sum(bool(f.get("text")) for f in found)
        return {"persons": persons, "files": images + pdfs, "images": images, "pdfs": pdfs, "described": described}

    # --- export ------------------------------------------------------------------------------------------------

    def open_columns(self, item):
        # the names hold the participation id; the descriptions are typed freely
        return [c for c, _ in self.export_columns(item) if not c.endswith("_n")]

    def export_columns(self, item):
        cols = [(f"{item.code}_n", "Anzahl hochgeladener Dateien"),
                (f"{item.code}_dateien", f"{item.text('question')} (Dateien im ZIP „Dateien der Teilnehmenden“)")]
        return cols + [(f"{item.code}_text_{n}", f"Beschreibung der Datei {n}")
                       for n in range(1, self.max_files(item) + 1)]

    def export_values(self, item, answer):
        found = files_of(answer)
        values = {f"{item.code}_n": len(found) if answer is not None else None, f"{item.code}_dateien": None}
        for n in range(1, self.max_files(item) + 1):
            values[f"{item.code}_text_{n}"] = found[n - 1].get("text") if n <= len(found) else None
        return values

    def export_response_values(self, item, answer, response):
        found = files_of(answer)
        if not found or not response.pid:
            return {}
        return {f"{item.code}_dateien": "; ".join(export_name(item, response.pid, n, f)
                                                  for n, f in enumerate(found, start=1))}

    def column_level(self, item, column):
        return "metric" if column == f"{item.code}_n" else "nominal"

    def codebook_info(self, item, column, lang, ui=None):
        if column == f"{item.code}_n":
            return "Zahl", f"0–{self.max_files(item)}", [in_lang(ui, "leer, wenn die Frage nicht gezeigt wurde",
                                                                  "empty if the question was not shown")]
        if column == f"{item.code}_dateien":
            return "Text", in_lang(ui, "Dateinamen, durch „; “ getrennt", "file names, separated by “; ”"), [
                in_lang(ui, "die Dateien liegen im ZIP „Dateien der Teilnehmenden“ (Reiter „Export“)",
                        "the files are in the ZIP “Dateien der Teilnehmenden” (participants' files, tab “Export”)")]
        return "Text", "", [in_lang(ui, "von der Person zur Datei geschrieben", "written by the person about the file")]

    def questionnaire_lines(self, item, lang):
        what = tr(lang, "Fotos oder Bilder", "photos or images") if self.images_only(item) else \
            tr(lang, "Fotos, Bilder oder PDF", "photos, images or PDF")
        return [tr(lang, "[Datei hochladen: höchstens {n}, {what}{d}]", "[File upload: at most {n}, {what}{d}]",
                   n=self.max_files(item), what=what,
                   d=tr(lang, "; mit Beschreibung", "; with a description") if self.describe(item) else "")]
