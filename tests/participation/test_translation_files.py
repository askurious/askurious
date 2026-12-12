"""Translations as a file for a translator and back (app/translation_files.py, concept uebersetzung-extern-konzept.md):
the Excel export, the preview of a file read back, taking it as one undo step, and the limits of the reader."""
import io
import zipfile

from werkzeug.datastructures import MultiDict

from app import translation_files, xlsx
from app.extensions import db
from app.models import EditStep, Item, Survey, SurveyMember, TranslationMark
from tests.conftest import add
from tests.instrument_permissions import grant_instrument

KEY, SOURCE, TARGET = translation_files.KEY, translation_files.SOURCE, translation_files.TARGET


def choice(client, question="Wie oft nutzen Sie KI, {{name}}?", options=("nie", "oft")):
    add(client, "single_choice")                                                  # item 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([("code", "q1"), ("question", question),
        *[("option_id", "") for o in options], *[("option_label", o) for o in options],
        *[("option_code", str(n)) for n in range(1, len(options) + 1)]]))


def export(client, scope="open", sid=1, lang="en"):
    r = client.get(f"/surveys/{sid}/translation/export?lang={lang}&scope={scope}")
    assert r.status_code == 200 and r.headers["Content-Disposition"].endswith(f"uebersetzung-{sid}-{lang}.xlsx")
    return r.data


def rows_of(data):
    return xlsx.read_sheet(data, translation_files.MAX_UNPACKED, translation_files.MAX_ROWS).rows


def rewrite(data, change):
    """The file as a translator leaves it: `change(rows)` edits the rows (header first), Excel writes them anew."""
    rows = rows_of(data)
    change(rows)
    return xlsx.workbook([("Texte", rows[0], rows[1:], [10] * len(rows[0]))])


def fill(rows, texts):
    """Put translations into the column "Übersetzung": texts {(unit, path): text}."""
    for r in rows[1:]:
        unit, rest = r[KEY].split("/", 1)
        path = rest.split(" · ")[0]
        if (unit, path) in texts:
            r[TARGET] = texts[(unit, path)]


def read_in(client, data, name="datei.xlsx", sid=1, lang="en"):
    return client.post(f"/surveys/{sid}/translation/import?lang={lang}", data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


def token_of(html):
    return html.split('name="token" value="', 1)[1].split('"', 1)[0]


def take(client, html, sid=1, lang="en"):
    return client.post(f"/surveys/{sid}/translation/import/apply?lang={lang}", data={"token": token_of(html)})


def fields(app, sid=1):
    from app import translations

    with app.app_context():
        rows, _ = translations.overview(db.session.get(Survey, sid), "en", write=False)
        return {(u.key, f["path"]): f for u in rows for f in u.fields}


def test_export_open_and_all_with_key_and_fingerprint(app, client, survey):
    choice(client)
    client.post("/surveys/1/translation/fieldwork?lang=en", data={"unit": "item:2", "path": "question",
                                                                   "text": "How often do you use AI, {{name}}?"})
    open_rows, all_rows = rows_of(export(client)), rows_of(export(client, "all"))
    assert open_rows[0][translation_files.FILE] == "askurious-translation 1 en"
    keys = {r[KEY].split(" · ")[0] for r in open_rows[1:]}
    assert "item:2/question" not in keys and "title/title" in keys                # translated: only in "all"
    row = next(r for r in all_rows[1:] if r[KEY].startswith("item:2/question"))
    assert row[KEY].endswith(" · " + translation_files.fingerprint("Wie oft nutzen Sie KI, {{name}}?"))
    assert row[TARGET] == "How often do you use AI, {{name}}?" and "{{…}}" in row[translation_files.HINT]
    html = client.get("/surveys/1/translation/").data.decode()
    assert 'data-dialog-open="tr-export"' in html and 'data-dialog-open="tr-import"' in html


def test_round_trip_without_changes_changes_nothing(app, client, survey):
    choice(client)
    for path, text in (("question", "How often do you use AI, {{name}}?"), ("title", "x")):
        client.post("/surveys/1/translation/fieldwork?lang=en", data={"unit": "item:2" if path == "question" else "title",
                                                                       "path": path, "text": text})
    html = read_in(client, export(client, "all")).data.decode()
    assert "Vorschau: datei.xlsx" in html and "data-open-now" in html
    assert ">neu <b>0</b>" in html and ">geändert <b>0</b>" in html and ">gleich <b>2</b>" in html
    with app.app_context():
        steps = db.session.scalar(db.select(db.func.count(EditStep.id)))
    take(client, html)
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(EditStep.id))) == steps       # nothing taken, no step


def test_read_in_shows_preview_then_takes_all_as_one_undo_step(app, client, survey):
    choice(client)
    opts = [p for (u, p) in fields(app) if u == "item:2" and p.startswith("options.")]
    data = rewrite(export(client), lambda rows: fill(rows, {
        ("item:2", "question"): "How often do you use AI, {{name}}?", ("item:2", opts[0]): "never",
        ("title", "title"): "Test survey"}))
    html = read_in(client, data, "agentur.xlsx").data.decode()
    assert ">neu <b>3</b>" in html and "3 Texte übernehmen" in html
    with app.app_context():                                                       # nothing stored before the button
        assert not ((db.session.get(Item, 2).texts or {}).get("en") or {}).get("question")
    r = take(client, html)
    assert r.status_code == 302
    f = fields(app)
    assert f[("item:2", "question")]["status"] == "ok" and f[("title", "title")]["status"] == "ok"
    with app.app_context():
        assert not db.session.scalar(db.select(TranslationMark).filter_by(unit="item:2", path="question")).ai
        step = db.session.scalars(db.select(EditStep).order_by(EditStep.id.desc())).first()
        assert "agentur.xlsx" in step.label
    client.post("/surveys/1/editor/undo")
    f = fields(app)
    assert all(f[k]["status"] == "missing" for k in (("item:2", "question"), ("item:2", opts[0]), ("title", "title")))


def test_changed_source_still_taken_but_to_check(app, client, survey):
    choice(client)
    data = rewrite(export(client), lambda rows: fill(rows, {("item:2", "question"): "How often do you use AI, {{name}}?"}))
    with app.app_context():
        item = db.session.get(Item, 2)
        item.texts = {**item.texts, "de": {**item.texts["de"], "question": "Wie oft nutzen Sie KI bei der Arbeit, {{name}}?"}}
        db.session.commit()
    html = read_in(client, data).data.decode()
    assert "seit dem Export geändert" in html and "neu, zu prüfen" in html
    take(client, html)
    f = fields(app)[("item:2", "question")]
    assert f["status"] == "changed" and "<ins>" in str(f["diff"])
    with app.app_context():
        mark = db.session.scalar(db.select(TranslationMark).filter_by(unit="item:2", path="question"))
        assert mark.source == "Wie oft nutzen Sie KI, {{name}}?"                  # the source of the export


def test_missing_placeholder_and_empty_cell(app, client, survey):
    choice(client)
    opts = [p for (u, p) in fields(app) if u == "item:2" and p.startswith("options.")]
    data = rewrite(export(client), lambda rows: fill(rows, {("item:2", "question"): "How often do you use AI?",
                                                             ("item:2", opts[0]): "   "}))
    html = read_in(client, data).data.decode()
    assert "Platzhalter passen nicht" in html and "{{name}}" in html and ">übersprungen <b>1</b>" in html
    assert "0 Texte übernehmen" in html


def test_admin_unit_skipped_for_the_role_editor(app, client, survey):
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.end_texts = {"de": {"thanks": "Danke!"}}
        db.session.commit()
    data = rewrite(export(client), lambda rows: fill(rows, {("end", "thanks"): "Thank you!", ("title", "title"): "T"}))
    assert any(r[KEY].startswith("end/thanks") for r in rows_of(data)[1:])      # admin texts are exported
    with app.app_context():
        for m in db.session.scalars(db.select(SurveyMember).filter_by(survey_id=1)):
            m.role = "editor"
        db.session.commit()
    html = read_in(client, data).data.decode()
    assert "Nur die Rolle „Admin“ übernimmt diesen Text." in html and "1 Text übernehmen" in html
    take(client, html)
    with app.app_context():
        assert "en" not in (db.session.get(Survey, 1).end_texts or {})


def test_not_shared_instrument_never_exported(app, client):
    from app import constructs, translations

    client.post("/surveys/new", data={"title": "GDMS", "languages": ["en", "de"], "default_language": "en"})
    with app.app_context():
        s = db.session.scalar(db.select(Survey).filter_by(title="GDMS"))
        sid, block = s.id, s.blocks[-1].id
    grant_instrument(client.application, "gdms", survey_id=sid)
    client.post(f"/surveys/{sid}/editor/blocks/{block}/items", data={"type": "construct:gdms"})
    with app.app_context():
        item = next(i for b in db.session.get(Survey, sid).blocks for i in b.items if (i.config or {}).get("construct"))
        assert item.config["construct"]["key"] in constructs.NOT_SHARED
        wordings = [t for _, t in translations.flatten(item.texts["en"])]
        unit = f"item:{item.id}"
    for scope in ("open", "all"):
        rows = rows_of(export(client, scope, sid=sid, lang="de"))
        assert not any(r[KEY].startswith(unit + "/") for r in rows[1:])
        assert not any(r[SOURCE] in wordings for r in rows[1:])


def test_file_of_another_survey_or_language_refused(app, client, survey):
    choice(client)
    data = export(client)
    client.post("/surveys/new", data={"title": "Zwei", "languages": ["de", "en"], "default_language": "de"})
    html = read_in(client, data, sid=2).data.decode()
    assert "gehört zu einer anderen Befragung oder Sprache" in html and "data-open-now" in html
    assert "Vorschau:" not in html
    html = read_in(client, b"no zip at all").data.decode()
    assert "ließ sich nicht als Excel-Tabelle" in html
    html = read_in(client, data, name="datei.csv").data.decode()
    assert ".xlsx- oder .xlf-Datei" in html


def test_closed_survey_exports_but_does_not_read_in(app, client, survey):
    choice(client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.status = Survey.CLOSED
        db.session.commit()
    data = export(client)
    html = read_in(client, data).data.decode()
    assert "nur noch exportieren" in html and "Vorschau:" not in html


def test_signed_field_is_checked(app, client, survey):
    choice(client)
    r = client.post("/surveys/1/translation/import/apply?lang=en", data={"token": "forged"})
    assert "abgelaufen oder ungültig" in r.data.decode()


def test_formula_is_not_computed(app, client, survey):
    choice(client)
    rows = rows_of(export(client))
    line = next(n for n, r in enumerate(rows) if r[KEY].startswith("item:2/question"))
    raw = xlsx.workbook([("Texte", rows[0], rows[1:], [10] * 8)])
    raw = _patch_sheet(raw, f'<c r="E{line + 1}" s="0"><f>A1&amp;"x"</f><v>evil</v></c>')
    html = read_in(client, raw).data.decode()
    assert "Formel" in html and "evil" not in html


def _patch_sheet(data, cell):
    """The workbook with `cell` put into the first sheet (a cell Excel wrote with a formula)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            body = zin.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                row = cell.split('r="E', 1)[1].split('"', 1)[0]
                text = body.decode()
                start = text.index(f'<row r="{row}"')
                end = text.index("</row>", start)
                text = text[:end] + cell + text[end:]
                body = text.encode()
            zout.writestr(info, body)
    return out.getvalue()


# ---- the reader of app/xlsx.py ---------------------------------------------------------------------------------


def _zip(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, body)
    return out.getvalue()


WB = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
      '<sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>')
RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="x/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _book(sheet, shared=f"<sst {NS}><si><t>eins</t></si><si><r><t>zw</t></r><r><t>ei</t></r></si></sst>"):
    return _zip({"xl/workbook.xml": WB, "xl/_rels/workbook.xml.rels": RELS, "xl/sharedStrings.xml": shared,
                 "xl/worksheets/sheet1.xml": sheet})


def test_reader_takes_shared_and_inline_strings():
    sheet = (f'<worksheet {NS}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
             '<row r="2"><c r="B2" t="inlineStr"><is><t>drei</t></is></c><c r="C2"><v>4</v></c></row></sheetData></worksheet>')
    got = xlsx.read_sheet(_book(sheet), 10**6, 100)
    assert got.rows == [["eins", "", "zwei"], ["", "drei", "4"]]


def test_reader_refuses_dtd_and_entities():
    xxe = ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>'
           f'<worksheet {NS}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&e;</t></is></c></row></sheetData></worksheet>')
    for book in (_book(xxe), _book(f"<worksheet {NS}><sheetData/></worksheet>", shared=xxe.replace("worksheet", "sst"))):
        try:
            xlsx.read_sheet(book, 10**6, 100)
        except xlsx.ReadError as e:
            assert e.code == "xml"
        else:
            raise AssertionError("a DTD was read")


def test_reader_refuses_zip_bomb_and_too_many_rows():
    big = f'<worksheet {NS}><sheetData>' + "<row/>" * 2_000_000 + "</sheetData></worksheet>"   # 12 MB, packs small
    data = _book(big)
    assert len(data) < 200_000
    try:
        xlsx.read_sheet(data, 1_000_000, 100)
    except xlsx.ReadError as e:
        assert e.code == "size"
    else:
        raise AssertionError("a bomb was unpacked")
    many = f'<worksheet {NS}><sheetData>' + "".join(f'<row r="{n}"/>' for n in range(1, 120)) + "</sheetData></worksheet>"
    try:
        xlsx.read_sheet(_book(many), 10**6, 100)
    except xlsx.ReadError as e:
        assert e.code == "rows"
    else:
        raise AssertionError("too many rows read")


# ---- XLIFF 1.2 (app/xliff.py) -------------------------------------------------------------------------------------

X = "{urn:oasis:names:tc:xliff:document:1.2}"


def export_xliff(client, scope="open"):
    r = client.get(f"/surveys/1/translation/export?lang=en&scope={scope}&format=xliff")
    assert r.status_code == 200 and r.headers["Content-Disposition"].endswith("uebersetzung-1-en.xlf")
    return r.data


def translate_xliff(data, texts, state="translated"):
    """The file as a translation program leaves it: targets with inline codes for the units {(unit, path): text}."""
    from lxml import etree

    from app import xliff

    root = etree.fromstring(data)
    for tu in root.iter(X + "trans-unit"):
        unit, rest = tu.get("id").split("/", 1)
        key = (unit, rest.split("#")[0])
        if key in texts:
            old = tu.find(X + "target")
            if old is not None:
                tu.remove(old)
            target = etree.Element(X + "target", state=state)
            tu.find(X + "source").addnext(target)
            xliff.inline(target, texts[key])
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def test_xliff_marks_placeholders_and_formatting_and_reads_back(app, client, survey):
    choice(client, question="Wie **oft** nutzen Sie KI, {{name}}?")
    data = export_xliff(client)
    assert b'original="askurious-translation 1 en"' in data and b'source-language="de"' in data
    assert b">{{name}}</ph>" in data and b">**</bpt>" in data and b">**</ept>" in data
    fp = translation_files.fingerprint("Wie **oft** nutzen Sie KI, {{name}}?")
    assert f'id="item:2/question#{fp}"'.encode() in data
    done = translate_xliff(data, {("item:2", "question"): "How **often** do you use AI, {{name}}?",
                                  ("title", "title"): "Test survey"})
    html = read_in(client, done, "agentur.xlf").data.decode()
    assert "Vorschau: agentur.xlf" in html and ">neu <b>2</b>" in html
    take(client, html)
    with app.app_context():
        assert db.session.get(Item, 2).texts["en"]["question"] == "How **often** do you use AI, {{name}}?"
    assert fields(app)[("item:2", "question")]["status"] == "ok"


def test_xliff_untranslated_state_foreign_file_and_dtd(app, client, survey):
    choice(client)
    data = export_xliff(client)
    copied = translate_xliff(data, {("title", "title"): "Test"}, state="needs-translation")
    assert ">neu <b>0</b>" in read_in(client, copied, "a.xliff").data.decode()   # a copied source is no translation
    other = data.replace(b"askurious-translation 1 en", b"askurious-translation 7 en")
    assert "anderen Befragung oder Sprache" in read_in(client, other, "a.xlf").data.decode()
    dtd = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]>'
           b'<xliff xmlns="urn:oasis:names:tc:xliff:document:1.2" version="1.2"><file original="&e;"/></xliff>')
    assert "nicht als XLIFF 1.2 lesen" in read_in(client, dtd, "a.xlf").data.decode()


def test_xliff_inline_codes_stay_balanced():
    from lxml import etree

    from app import xliff

    el = etree.Element(X + "source")
    xliff.inline(el, "a ** b <u>c [d](e) * f [g")
    tags = [(c.tag.replace(X, ""), c.text) for c in el]
    assert ("ph", "**") in tags and ("ph", "<u>") in tags and ("bpt", "<u>") not in tags
    assert ("bpt", "[") in tags and ("ept", "](e)") in tags and ("ph", "*") in tags
    assert xliff.text_of(el) == "a ** b <u>c [d](e) * f [g"


def test_contact_section_texts_go_back_with_undo(app, client, survey):
    """The texts of the separate contact section (survey.contact) are part of the undo step (undo part
    "settings:contact"): a file read back writes them, "Rückgängig" brings the state before back and "Wiederholen"
    the new one."""
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.contact = {"enabled": True, "email": True, "comment": False,
                     "texts": {"de": {"intro": "Möchten Sie an der Verlosung teilnehmen?"}}}
        db.session.commit()
    paths = [p for (u, p) in fields(app) if u == "contact"]
    assert paths
    data = rewrite(export(client), lambda rows: fill(rows, {("contact", p): "Would you like to join the raffle?"
                                                            for p in paths}))
    assert take(client, read_in(client, data).data.decode()).status_code == 302
    with app.app_context():
        contact = db.session.get(Survey, 1).contact
        assert contact["texts"]["en"] and contact["texts"]["de"] == {"intro": "Möchten Sie an der Verlosung teilnehmen?"}
        label = db.session.scalars(db.select(EditStep).order_by(EditStep.id.desc())).first().label
        assert "datei.xlsx" in label
    client.post("/surveys/1/editor/undo")
    with app.app_context():
        contact = db.session.get(Survey, 1).contact
        assert not (contact.get("texts") or {}).get("en") and contact["enabled"] and contact["email"]
    assert all(fields(app)[("contact", p)]["status"] == "missing" for p in paths)
    client.post("/surveys/1/editor/redo")
    with app.app_context():
        assert db.session.get(Survey, 1).contact["texts"]["en"]


# ---- files read back unchanged and broken files (2026-12-12) -----------------------------------------------------


MARK_ONLY = ["**{{name}}**", "{{a}}{{b}}", "[{{name}}](https://example.org)", "*{{a}}* {{b}}", "<b>{{x}}</b>",
             "`{{a}}`~{{b}}~^{{c}}^"]


def test_xliff_of_marks_alone_reads_back_unchanged():
    """A text of marks alone keeps no line breaks or indentation between its inline codes, and a control character
    XML 1.0 does not allow is left out instead of breaking the file."""
    import random

    from app import xliff

    rng = random.Random(1212)
    pieces = ["{{a}}", "{{b}}", "**", "*", "`", "~", "^", "[", "](https://x.org)", "<u>", "</u>", " ", "x"]
    texts = MARK_ONLY + ["".join(rng.choice(pieces) for _ in range(rng.randint(1, 8))) for _ in range(300)]
    units = [xliff.Unit(f"u{n}/p#000000000000", t, t, "translated") for n, t in enumerate(texts)]
    data = xliff.write("askurious-translation 1 en", "de", "en", "note", units)
    _, back = xliff.read(data, 1000)
    assert [(u.source, u.target) for u in back] == [(t, t) for t in texts]
    _, bad = xliff.read(xliff.write("o", "de", "en", "n\x01", [xliff.Unit("u/p#0", "a\x00b\x0bc", "", "")]), 10)
    assert bad[0].source == "abc"


def test_xliff_round_trip_through_the_page_counts_nothing_new_or_changed(app, client, survey):
    for n, text in enumerate(MARK_ONLY[:4], start=2):
        add(client, "text")
        client.post(f"/surveys/1/editor/items/{n}", data={"code": f"q{n}", "question": text})
    data = export_xliff(client, scope="all")
    # the same texts as translation: what a translation program leaves for texts that need no words
    done = translate_xliff(data, {(k[0], k[1]): f["source"] for k, f in fields(app).items()
                                  if f["source"] in MARK_ONLY})
    unchanged = read_in(client, done, "a.xlf").data.decode()
    took = take(client, unchanged)
    assert took.status_code == 302
    again = read_in(client, export_xliff(client, scope="all"), "b.xlf").data.decode()
    assert ">neu <b>0</b>" in again and ">geändert <b>0</b>" in again


def _broken_sheet(row="1", ref="0"):
    return _book(f'<worksheet {NS}><sheetData><row r="{row}"><c r="A1" t="s"><v>{ref}</v></c></row></sheetData>'
                 "</worksheet>")


def test_reader_refuses_row_zero_and_other_digits():
    for book in (_broken_sheet(row="0"), _broken_sheet(row="²"), _broken_sheet(ref="²"), _broken_sheet(row="١")):
        try:
            xlsx.read_sheet(book, 10**6, 100)
        except xlsx.ReadError as e:
            assert e.code == "xml"
        else:
            raise AssertionError("read a sheet with a broken number")
    assert xlsx.read_sheet(_broken_sheet(), 10**6, 100).rows == [["eins"]]


def _damaged(data):
    """The workbook with the compressed bytes of its sheet damaged (zlib.error when unpacked)."""
    out = bytearray(data)
    start = data.index(b"xl/worksheets/sheet1.xml") + len("xl/worksheets/sheet1.xml")
    for n in range(start + 4, start + 40):
        out[n] ^= 0xFF
    return bytes(out)


def test_reader_refuses_damaged_content():
    data = _broken_sheet()
    try:
        xlsx.read_sheet(_damaged(data), 10**6, 100)
    except xlsx.ReadError as e:
        assert e.code in ("zip", "xml")
    else:
        raise AssertionError("read damaged content")


def test_broken_files_answer_with_a_message_not_an_error(app, client, survey):
    choice(client)
    for book in (_broken_sheet(row="0"), _broken_sheet(ref="²"), _damaged(_broken_sheet())):
        r = read_in(client, book)
        assert r.status_code == 200 and "nicht als Excel-Tabelle" in r.data.decode()


def test_broken_files_through_the_interface_are_422(app, client, survey):
    from app.api import drafts_page
    from tests.privacy.test_api import API, _create

    client.post("/surveys/new", data={"title": "Zweisprachig", "languages": ["de", "en"], "default_language": "de"})
    _, token = _create(client, scopes=("surveys:read", "drafts:write"))
    api = app.test_client()
    for book in (_broken_sheet(row="0"), _broken_sheet(row="²"), _damaged(_broken_sheet())):
        r = api.put(API + "/surveys/2/translations/en?dry_run=1", data=book, content_type=drafts_page.XLSX,
                    headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 422


def test_signed_field_carries_the_source_only_where_it_changed(app, client, survey):
    from itsdangerous import URLSafeTimedSerializer

    from app import subkeys

    choice(client)
    data = rewrite(export(client), lambda rows: fill(rows, {("item:2", "question"): "How often, {{name}}?",
                                                            ("title", "title"): "Test"}))
    client.post("/surveys/1/editor/items/2", data=MultiDict([("code", "q1"), ("question", "Wie häufig, {{name}}?"),
        ("option_id", ""), ("option_id", ""), ("option_label", "nie"), ("option_label", "oft"),
        ("option_code", "1"), ("option_code", "2")]))
    html = read_in(client, data).data.decode()
    with app.app_context():
        payload = URLSafeTimedSerializer(subkeys.subkey("translation-file"), salt="translation-file").loads(
            token_of(html))
    rows = {tuple(r[:2]): r for r in payload["r"]}
    assert len(rows[("title", "title")]) == 4                      # unchanged source: not carried
    stale = rows[("item:2", "question")]
    assert len(stale) == 5 and stale[3] == "How often, {{name}}?" and "KI" in stale[4]
    assert take(client, html).status_code == 302
    assert fields(app)[("item:2", "question")]["status"] == "changed"   # still "zu prüfen" with the old source


def test_signed_field_of_the_earlier_form_has_expired(app, client, survey):
    with app.app_context():
        old = translation_files._serializer().dumps({"s": 1, "l": "en", "u": 1, "n": "a.xlsx",
                                                     "r": [["title", "title", "0" * 12, "Quelle", "Test"]]})
    r = client.post("/surveys/1/translation/import/apply?lang=en", data={"token": old})
    assert "abgelaufen oder ungültig" in r.data.decode()
