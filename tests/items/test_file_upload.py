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


def _pdf(body=b"<< /Type /Catalog /Pages 2 0 R >>", extra=b""):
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
    assert upload_check.pdf_problem(_pdf(b"<< /Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >>")) \
        == "active"
    assert upload_check.pdf_problem(_pdf(b"<< /Type /Catalog /Names << /Embedded#46iles 3 0 R >> >>")) == "active"
    assert upload_check.pdf_problem(_pdf(extra=b"trailer << /Encrypt 5 0 R >>")) == "encrypted"
    assert upload_check.pdf_problem(b"%PDF-1.7 cut off") == "pdf"


def test_javascript_inside_a_compressed_object_stream_is_found():
    hidden = zlib.compress(b"<< /S /JavaScript /JS (x) >>")
    stream = (b"3 0 obj\n<< /Type /ObjStm /N 1 /First 4 /Filter /FlateDecode /Length " + str(len(hidden)).encode()
              + b" >>\nstream\n" + hidden + b"\nendstream\nendobj")
    assert upload_check.pdf_problem(_pdf(extra=stream)) == "active"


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
    page = _send(p, url, [(_pdf(b"<< /OpenAction << /S /JavaScript /JS (x) >> >>"), "a.pdf")])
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
