"""Sections to unfold in the consent text (Ralf 2026-12-07): <details>, <summary> and <p> are built only in the
consent, with no attribute but `open`; every other text shows them as typed, and every place outside the participant
page (plain text, Word, PDF, questionnaire.md) writes the sections out."""
import time

from app import export_documents
from app.extensions import db
from app.items.base import legal_flat, plain, rich
from app.models import Survey
from tests.conftest import CONSENT_OK, add, fill_consent

TEXT = ("**Worum geht es?** Eine Studie.\n\n"
        "<details>\n<summary>Datenschutz im Einzelnen</summary>\n\nWir speichern **nur** Antworten.\n\n"
        "- keine IP-Adresse\n- kein Cookie\n</details>\n\n"
        "<details open><summary>Ihre Rechte</summary><p>Auskunft und Löschung.</p></details>")


def test_consent_builds_folded_sections():
    html = str(rich(TEXT, legal=True))
    assert "<p><strong>Worum geht es?</strong> Eine Studie.</p>" in html
    assert "<details><summary>Datenschutz im Einzelnen</summary><p>Wir speichern <strong>nur</strong> Antworten.</p>" in html
    assert "<ul><li>keine IP-Adresse</li><li>kein Cookie</li></ul></details>" in html
    assert "<details open><summary>Ihre Rechte</summary><p>Auskunft und Löschung.</p></details>" in html


def test_other_texts_show_the_tags_as_typed():
    html = str(rich(TEXT))
    assert "<details" not in html and "<summary" not in html and "&lt;details&gt;" in html


def test_no_attribute_and_no_other_tag():
    for text in ('<details onclick="x"><summary>a</summary>b</details>', '<details open style="x">b</details>',
                 '<summary onmouseover="x">a</summary>', '<p class="x">a</p>', "<div>a</div>", "<script>x</script>",
                 "<details><summary>a<img src=x onerror=y></summary>b</details>"):
        html = str(rich(text, legal=True))
        for bad in ("<details onclick", "<details open style", "<summary onmouseover", '<p class="x"', "<div>",
                    "<script>", "<img"):
            assert bad not in html, (text, html)


def test_unbalanced_tags_are_repaired():
    assert str(rich("a</details>b", legal=True)).count("</details>") == 0  # a stray closing tag is dropped
    html = str(rich("<details><summary>a</summary>b", legal=True))  # an open section is closed at the end
    assert html.endswith("</details>") and html.count("<details>") == 1
    assert "<summary>" not in str(rich("x <summary>lose</summary> y", legal=True))  # not after <details>: a paragraph
    nested = str(rich("<details><summary>a</summary><details><summary>b</summary>c</details></details>", legal=True))
    assert nested.count("<details>") == nested.count("</details>") == 2


def test_piped_values_never_open_a_section():
    html = str(rich("<details><summary>{{x}}</summary>Text {{x}}</details>", {"x": "<details open><p>"}, legal=True))
    assert html.count("<details") == 1 and "&lt;details open&gt;&lt;p&gt;" in html


def test_unclosed_summaries_stay_linear():
    start = time.process_time()
    rich("<details><summary>" * 2500, legal=True)
    legal_flat("<summary>" * 2500)
    assert time.process_time() - start < 2


def test_plain_and_flat_write_the_sections_out():
    flat = legal_flat(TEXT)
    assert "<" not in flat and "**Datenschutz im Einzelnen**\n\nWir speichern" in flat
    assert "**Ihre Rechte**\n\nAuskunft und Löschung." in flat and "\n\n\n" not in flat
    text = plain(TEXT)
    assert "<" not in text and "Datenschutz im Einzelnen\n\nWir speichern nur Antworten." in text
    assert legal_flat("ohne Tags") == "ohne Tags" and plain("<p>a</p>") == "a"


def _start(app, client):
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        return f"/s/{db.session.get(Survey, 1).code}"


def test_participants_see_the_sections_and_exports_write_them_out(app, client, survey):
    fill_consent(client)
    client.post("/surveys/1/editor/items/1", data={
        "code": "consent", "question": "Einwilligung", "body": TEXT, "duration": "5", "confirm_voluntary": "1",
        "confirm_data": "1", "confirm_commitment": "1", "agree": "Weiter", "disagree": "Nein"})
    add(client, "info")
    client.post("/surveys/1/editor/items/2", data={"code": "hi", "question": "<details>Hallo</details>"})
    url = _start(app, client)
    p = app.test_client()
    page = p.get(url).data.decode()
    assert "<details><summary>Datenschutz im Einzelnen</summary>" in page
    assert "<details open><summary>Ihre Rechte</summary>" in page
    page = p.post(url, data=CONSENT_OK, follow_redirects=True).data.decode()
    assert "&lt;details&gt;Hallo&lt;/details&gt;" in page  # an info text is no legal text
    with app.app_context():
        md = export_documents.questionnaire_md(db.session.get(Survey, 1))
    assert "<summary>" not in md and "<details open>" not in md and "**Datenschutz im Einzelnen**" in md
    assert "<details>Hallo</details>" in md  # the info text as typed, as its page shows it
    docx = client.get("/surveys/1/export/questionnaire.docx")
    assert docx.status_code == 200 and b"&lt;details" not in docx.data
