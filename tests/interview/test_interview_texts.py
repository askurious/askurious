"""Texts from an earlier project uploaded to an interview guide (app/interview/texts.py; concept
textauswertung-konzept.md, Ralf 2026-12-16): PDF with text, Word, plain text, many at once, each one an interview
with its checked transcript, the legal basis confirmed per upload."""
import io

import pytest

from app.extensions import db
from app.interview import texts as interview_texts
from app.interview.transcribe import read_upload
from app.models import Response, Survey
from tests.interview.test_interview import make


def pdf_with_text(*lines):
    """A small PDF of one page with `lines` as text (Helvetica), written by hand with a correct table of offsets."""
    stream = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({line}) Tj 0 -16 Td" for line in lines) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def scanned_pdf():
    """A page without any text (as a scan is: a picture, here not even that)."""
    return pdf_with_text().replace(b"BT /F1 12 Tf 72 720 Td  ET", b"q Q" + b" " * 22)


def test_a_pdf_is_read_as_text_and_a_scan_is_refused():
    assert "Wie sieht ein Dienst aus" in read_upload("a.pdf", pdf_with_text("I: Wie sieht ein Dienst aus?", "B: Lang."))
    with pytest.raises(ValueError, match="keinen Text"):
        read_upload("scan.pdf", scanned_pdf())
    with pytest.raises(ValueError, match="nicht lesen"):
        read_upload("kaputt.pdf", b"%PDF-1.4 nothing")


def test_labels_come_from_the_file_names_and_stay_unique():
    taken = {"PK03"}
    assert interview_texts.label_from("Interview PK01.pdf", taken) == "Interview_PK01"
    assert interview_texts.label_from("PK03.docx", taken) == "PK03-2"
    assert interview_texts.label_from("pk03.txt", taken) == "pk03-3"
    assert len(interview_texts.label_from("x" * 40 + ".txt", taken)) == interview_texts.LABEL_MAX
    assert interview_texts.label_from("§§.txt", taken) == "T"


def _upload(client, code, files, basis="1", fetch=False):
    data = {"files": [(io.BytesIO(body), name) for name, body in files]}
    if basis:
        data["basis"] = basis
    return client.post(f"/guide/{code}/interviews/texts", data=data, content_type="multipart/form-data",
                       headers={"X-Requested-With": "fetch"} if fetch else {})


def test_many_texts_at_once_become_checked_transcripts(app, client):
    code, sid = make(app, client)
    r = _upload(client, code, [("PK01.pdf", pdf_with_text("I: Erste Frage", "B: Antwort")),
                               ("PK02.txt", "I: Hallo\nB: Ja".encode()), ("Scan.pdf", scanned_pdf()),
                               ("Bild.png", b"\x89PNG")], fetch=True)
    assert r.json["added"] == ["PK01", "PK02"]
    assert [x["file"] for x in r.json["refused"]] == ["Scan.pdf", "Bild.png"]
    with app.app_context():
        rows = db.session.scalars(db.select(Response).filter_by(survey_id=sid).order_by(Response.id)).all()
        assert [row.interview["label"] for row in rows] == ["PK01", "PK02"]
        for row in rows:
            assert row.status == Response.COMPLETED and row.source == "real"
            tr = row.interview["transcript"]
            assert tr["state"] == "done" and tr["checked"] and tr["source"] == "upload"
            consent = row.interview["consent"]
            assert consent["form"] == "hochgeladen" and consent["basis"] and consent["by"]
        assert "Erste Frage" in rows[0].interview["transcript"]["text"]


def test_nothing_is_added_without_the_legal_basis(app, client):
    code, sid = make(app, client)
    r = _upload(client, code, [("PK01.txt", b"I: Hallo")], basis="")
    assert r.status_code == 302
    with app.app_context():
        assert not db.session.scalars(db.select(Response).filter_by(survey_id=sid)).all()


def test_the_page_offers_the_upload(app, client):
    code, _sid = make(app, client)
    page = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert 'data-dialog-open="tx-upload"' in page and "data-tx-upload" in page and 'name="basis"' in page


def test_settings_alone_in_their_group_get_no_second_line(app, client):
    """A text analysis has no tab "Leitfaden": the line between the groups suffices after "Einstellungen"."""
    code, sid = make(app, client)
    nav = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert nav.count("tab-group-sep") == 1
    with app.app_context():
        survey = db.session.get(Survey, sid)
        survey.interview = {**(survey.interview or {}), "texts": True}
        db.session.commit()
    nav = client.get(f"/guide/{code}/interviews").get_data(as_text=True)
    assert "tab-group-sep" not in nav
