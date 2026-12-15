"""Element "Datei hochladen" (app/items/file_upload.py, app/upload_check.py, app/surveys/files.py): images written
anew without metadata, PDF files with active content refused, the files stored only when the page goes on, in the
export, the ZIP and the page of the files, and gone with the participation."""
import csv
import io
import zipfile
import zlib

import pytest
from PIL import Image

from app import upload_check
from app.extensions import db
from app.items import file_upload
from app.models import Response, Survey, User
from tests.conftest import CONSENT_OK, add, fill_consent, fill_questions

E = "/surveys/1/editor"


# --- the checks of a file ---------------------------------------------------------------------------------------


def _jpeg(size=(40, 30), gps=True):
    img = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "Kamerahersteller"  # Make
    if gps:
        exif[0x8825] = {1: "N", 2: (50.0, 46.0, 0.0)}  # GPSInfo
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def _png_alpha():
    out = io.BytesIO()
    Image.new("RGBA", (20, 20), (0, 0, 255, 128)).save(out, "PNG")
    return out.getvalue()


def _pdf(change=None, pages=1):
    """A PDF as a program writes it; `change` adds to the writer before the file is written."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    if change:
        change(writer)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _script(writer):
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject

    writer._root_object[NameObject("/OpenAction")] = DictionaryObject({
        NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(1)")})


def _raw_pdf(body=b"<< /Type /Catalog /Pages 2 0 R >>", extra=b""):
    return (b"%PDF-1.7\n1 0 obj\n" + body + b"\nendobj\n" + extra + b"\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n")


def test_sniff_reads_the_first_bytes_not_the_name():
    assert upload_check.sniff(_jpeg()[:12]) == "jpeg"
    assert upload_check.sniff(_png_alpha()[:12]) == "png"
    assert upload_check.sniff(b"%PDF-1.4\n") == "pdf"
    assert upload_check.sniff(b"MZ\x90\x00 an exe") is None


def test_an_image_is_written_anew_without_its_metadata():
    data, mime = upload_check.rewrite(_jpeg())
    assert mime == "image/jpeg"
    img = Image.open(io.BytesIO(data))
    assert not img.getexif()
    assert b"Kamerahersteller" not in data


def test_a_large_image_is_made_smaller_and_alpha_stays_png():
    data, mime = upload_check.rewrite(_jpeg(size=(4000, 1000), gps=False))
    assert max(Image.open(io.BytesIO(data)).size) == upload_check.MAX_SIDE
    assert upload_check.rewrite(_png_alpha())[1] == "image/png"


def test_what_is_no_image_is_refused():
    with pytest.raises(upload_check.Refused) as found:
        upload_check.rewrite(b"\xff\xd8\xff" + b"no image" * 10)
    assert found.value.reason == "image"


def test_a_plain_pdf_passes_and_active_content_is_refused():
    assert upload_check.pdf_problem(_pdf()) is None
    assert upload_check.pdf_problem(_pdf(_script)) == "active"
    assert upload_check.pdf_problem(_pdf(lambda w: w.add_attachment("a.txt", b"x"))) == "active"
    assert upload_check.pdf_problem(_pdf(lambda w: w.encrypt("geheim"))) == "encrypted"
    assert upload_check.pdf_problem(b"%PDF-1.7 cut off") == "pdf"
    # what only looks like a PDF, with the names written plainly or with #xx: refused either way
    assert upload_check.pdf_problem(_raw_pdf(b"<< /Type /Catalog /Names << /Embedded#46iles 3 0 R >> >>")) == "active"
    assert upload_check.pdf_problem(_raw_pdf()) == "pdf"


def test_a_pdf_is_written_anew_as_its_pages_alone():
    from pypdf import PdfReader

    def describe(writer):
        writer.add_metadata({"/Author": "Erika Mustermann", "/Title": "Zeugnis"})

    kept = upload_check.pdf_rewrite(_pdf(describe, pages=3))
    assert b"Erika Mustermann" not in kept
    assert len(PdfReader(io.BytesIO(kept)).pages) == 3


def test_an_action_on_a_page_is_refused():
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    def launch(writer):
        link = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"),
                                 NameObject("/A"): DictionaryObject({NameObject("/S"): NameObject("/Launch"),
                                                                     NameObject("/F"): TextStringObject("cmd.exe")})})
        writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(link)])

    assert upload_check.pdf_problem(_pdf(launch)) == "active"


def test_a_script_is_found_in_the_objects_when_the_bytes_do_not_show_it(monkeypatch):
    """The word "stream" in a text before the script once hid everything up to the next "endstream" from the look at
    the bytes, as did other ways of writing. The objects as the parser reads them are looked at as well."""
    monkeypatch.setattr(upload_check, "_raw_problem", lambda data: None)
    assert upload_check.pdf_problem(_pdf(_script)) == "active"
    assert upload_check.pdf_problem(_pdf()) is None


def test_javascript_inside_a_compressed_object_stream_is_refused():
    hidden = zlib.compress(b"<< /S /JavaScript /JS (x) >>")
    for mark, name in ((b"stream\n", b"/ObjStm"), (b"stream\r", b"/ObjStm"), (b"stream\n", b"/ObjS#74m")):
        stream = (b"3 0 obj\n<< /Type " + name + b" /N 1 /First 4 /Filter /FlateDecode /Length "
                  + str(len(hidden)).encode() + b" >>\n" + mark + hidden + b"\nendstream\nendobj")
        assert upload_check.pdf_problem(_raw_pdf(extra=stream)) in ("active", "pdf")


def test_a_small_file_that_unpacks_to_a_huge_image_is_refused_before_it_is_decoded():
    """Security check 2026-12-15: a PNG or WebP of a few kilobytes with 36 megapixels took some 700 MB while it was
    read. What the header promises is bounded (MAX_DECODE_BYTES) before anything is decoded."""
    for kind, mode in (("PNG", "RGBA"), ("WEBP", "RGB")):
        out = io.BytesIO()
        Image.new(mode, (6000, 6000), (1, 2, 3, 4)[:len(mode)]).save(out, kind, **({"lossless": True} if kind == "WEBP" else {}))
        assert len(out.getvalue()) < 300_000
        with pytest.raises(upload_check.Refused) as found:
            upload_check.rewrite(out.getvalue())
        assert found.value.reason == "large"
    assert upload_check.MAX_DECODE_BYTES <= 64 * 1024 * 1024
    assert upload_check.megapixels(out.getvalue()) == 36


def test_files_are_read_at_most_two_at_a_time_among_all_processes(tmp_path, monkeypatch):
    """The places are file locks in the temporary folder as well: another process that holds them all makes this one
    wait and then refuse."""
    import subprocess
    import sys

    if upload_check.fcntl is None:
        pytest.skip("no file locks on this system")
    monkeypatch.setattr(upload_check.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(upload_check, "DECODE_WAIT", 0.3)
    holder = subprocess.Popen([sys.executable, "-c", (
        "import fcntl, os, sys\n"
        f"fds = [os.open(os.path.join({str(tmp_path)!r}, 'askurious-decode-%d.lock' % n), os.O_CREAT | os.O_RDWR) "
        f"for n in range({upload_check.DECODES_AT_ONCE})]\n"
        "[fcntl.flock(fd, fcntl.LOCK_EX) for fd in fds]\n"
        "print('held', flush=True)\nsys.stdin.read()\n")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"held"
        with pytest.raises(upload_check.Refused) as found:
            upload_check.rewrite(_jpeg())
        assert found.value.reason == "busy"
    finally:
        holder.stdin.close()
        holder.wait(timeout=20)
    assert upload_check.rewrite(_jpeg())[1] == "image/jpeg"  # the process ended: its places are free again


# --- a participation --------------------------------------------------------------------------------------------


def _switch_on(app):
    with app.app_context():
        for u in db.session.scalars(db.select(User)):
            u.experiments = ["file_upload"]
        db.session.commit()


def _started(app, client, **settings):
    _switch_on(app)
    fill_consent(client)
    add(client, "file_upload")                                               # item 2
    client.post(E + "/items/2", data={"code": "foto", "question": "Ihr Arbeitsplatz", "answer_mode": "optional",
                                      "max_files": "2", "describe": "1", **settings})
    fill_questions(app)
    client.post("/surveys/1/start", data={})
    with app.app_context():
        survey = db.session.get(Survey, 1)
        assert survey.status == "running"
        return f"/s/{survey.code}", survey.uid


def _participant(app, url):
    p = app.test_client()
    p.get(url)
    p.post(url, data=CONSENT_OK)
    return p


def _send(p, url, files, **fields):
    form = {"nav": "next", **fields}
    for n, (data, name) in enumerate(files, start=1):
        form[f"i2_file_{n}"] = (io.BytesIO(data), name, "application/octet-stream")
    return p.post(url, data=form, content_type="multipart/form-data")


def _answer(app):
    with app.app_context():
        r = db.session.scalars(db.select(Response).filter_by(is_preview=False).order_by(Response.id.desc())).first()
        return r.id, r.pid, r.answers.get("2")


def test_files_are_stored_cleaned_exported_and_zipped(app, client, survey):
    url, uid = _started(app, client)
    p = _participant(app, url)
    _send(p, url, [(_jpeg(), "IMG_0001.HEIC.jpg"), (_pdf(), "zeugnis.pdf")], i2_text_1="Mein Schreibtisch")
    _rid, pid, answer = _answer(app)
    files = file_upload.files_of(answer)
    assert [f["kind"] for f in files] == ["image", "pdf"]
    assert files[0]["text"] == "Mein Schreibtisch"
    with app.app_context():
        stored = file_upload.path(uid, pid, files[0]["file"])
        assert stored
        with open(stored, "rb") as fh:  # storage: local
            kept = fh.read()
    assert b"Kamerahersteller" not in kept and not Image.open(io.BytesIO(kept)).getexif()

    rows = list(csv.DictReader(io.StringIO(client.get("/surveys/1/export/data.csv?all=1").data.decode("utf-8-sig"))))
    assert rows[-1]["foto_n"] == "2"
    assert rows[-1]["foto_dateien"] == f"foto_{pid}_1.jpg; foto_{pid}_2.pdf"
    assert rows[-1]["foto_text_1"] == "Mein Schreibtisch"

    got = client.get("/surveys/1/export/participant-files.zip?all=1")
    assert got.status_code == 200
    assert sorted(zipfile.ZipFile(io.BytesIO(got.data)).namelist()) == [f"foto_{pid}_1.jpg", f"foto_{pid}_2.pdf"]
    page = client.get("/surveys/1/participant-files?all=1")
    assert page.status_code == 200 and f"foto_{pid}_1.jpg".encode() in page.data
    pdf = client.get(f"/surveys/1/participant-files/{pid}/{files[1]['file']}")
    assert pdf.status_code == 200 and "attachment" in pdf.headers["Content-Disposition"]
    assert "sandbox" in pdf.headers["Content-Security-Policy"]
    assert client.get(f"/surveys/1/participant-files/{pid}/0-{'0' * 32}.jpg").status_code == 404


def test_a_refused_pdf_stores_nothing_and_says_why(app, client, survey):
    url, uid = _started(app, client)
    p = _participant(app, url)
    page = _send(p, url, [(_pdf(_script), "a.pdf")])
    assert "Skripte".encode() in page.data or b"scripts" in page.data
    assert not file_upload.files_of(_answer(app)[2])


def test_only_images_refuses_a_pdf(app, client, survey):
    url, _uid = _started(app, client, images_only="1")
    p = _participant(app, url)
    _send(p, url, [(_pdf(), "a.pdf")])
    assert not file_upload.files_of(_answer(app)[2])


def test_the_files_go_with_the_participation(app, client, survey):
    url, uid = _started(app, client)
    p = _participant(app, url)
    _send(p, url, [(_jpeg(), "a.jpg")])
    rid, pid, answer = _answer(app)
    name = file_upload.files_of(answer)[0]["file"]
    with app.app_context():
        assert file_upload.path(uid, pid, name)
        db.session.delete(db.session.get(Response, rid))
        db.session.commit()
        assert not file_upload.path(uid, pid, name)


def test_the_results_count_and_the_page_is_closed_to_viewers(app, client, survey):
    from app import results

    url, _uid = _started(app, client)
    p = _participant(app, url)
    _send(p, url, [(_jpeg(), "a.jpg"), (_pdf(), "b.pdf")])
    with app.app_context():
        found = results.compute(db.session.get(Survey, 1), ["real"], True)
        entry = next(e for e in found["items"] if e.get("item") is not None and e["item"].type == "file_upload")
        assert entry["files"] == {"persons": 1, "files": 2, "images": 1, "pdfs": 1, "described": 0}
        from app.surveys import DATA_GET_ENDPOINTS
        assert {"surveys.participant_files", "surveys.participant_file",
                "surveys.export_participant_files"} <= DATA_GET_ENDPOINTS


def test_files_never_reach_an_agent():
    from app.api import tools_page

    assert "file_upload" in tools_page.PERSONAL_TYPES


# --- bounds (security check 2026-12-15) -----------------------------------------------------------------------------


def test_the_work_of_reading_is_counted_per_sender_before_a_file_is_read(app, client, survey, monkeypatch):
    from app import limits

    url, uid = _started(app, client)
    p = _participant(app, url)
    monkeypatch.setattr(limits, "FILE_WORK", 1)
    read = []
    monkeypatch.setattr(upload_check, "rewrite", lambda data: read.append(1) or (data, "image/jpeg"))
    p.post(url, data={"nav": "next", "i2_file_1": (io.BytesIO(_jpeg()), "a.jpg"), "i2_file_2": (io.BytesIO(_jpeg()), "b.jpg")},
           content_type="multipart/form-data", environ_base={"REMOTE_ADDR": "203.0.113.9"})
    assert read == [1]  # the second file was not read any more
    with app.app_context():
        assert not any(file_upload.files_of(a) for r in db.session.scalars(db.select(Response))
                       for a in (r.answers or {}).values())


def test_near_the_bound_of_the_survey_the_files_are_counted_anew(app, client, survey, monkeypatch):
    """Other processes write too: the count this process keeps for a minute is not trusted near FILES_MAX_MB."""
    import os
    import time

    url, uid = _started(app, client)
    with app.app_context():
        monkeypatch.setitem(app.config, "FILES_MAX_MB", 1)
        assert file_upload.closed(uid, 10) is None
        where = os.path.join(file_upload.root(), uid, "andere")
        os.makedirs(where)
        with open(os.path.join(where, "2-" + "a" * 32 + ".jpg"), "wb") as f:
            f.write(b"x" * (900 * 1024))
        assert file_upload._used[uid][1] == 0  # this process still counts nothing
        file_upload._used[uid] = (time.monotonic() - file_upload.USED_SECONDS - 1, 0)
        assert file_upload.USED_SECONDS <= 5
        assert file_upload.closed(uid, 200 * 1024) == "survey"


def test_a_file_whose_page_was_not_stored_goes_when_the_request_ends(app, client, survey):
    import os

    from flask import g

    url, uid = _started(app, client)
    p = _participant(app, url)
    _send(p, url, [(_jpeg(), "a.jpg")])
    with app.app_context():
        response = next(r for r in db.session.scalars(db.select(Response)) if r.pid and any(
            file_upload.files_of(a) for a in (r.answers or {}).values()))
        pid = response.pid
        kept = next(f["file"] for a in response.answers.values() for f in file_upload.files_of(a))
    orphan = "2-" + "b" * 32 + ".jpg"
    with app.test_request_context("/"):
        file_upload._write(uid, pid, orphan, b"x")
        g.files_written.append((uid, pid, kept))
        assert file_upload.path(uid, pid, orphan)
    with app.app_context():
        assert file_upload.path(uid, pid, orphan) is None  # no answer names it
        assert file_upload.path(uid, pid, kept)            # the one an answer names stays
        assert os.listdir(file_upload.folder(uid, pid)) == [kept]
