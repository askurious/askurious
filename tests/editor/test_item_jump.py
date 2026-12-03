"""A jump at a filter question, "Bei Antwort … weiter mit Frage …" (app/item_jump.py)."""
import json

from werkzeug.datastructures import MultiDict

from app import design, item_jump, runtime
from app.extensions import db
from app.models import Item, Response, Survey, User
from tests.conftest import CONSENT_OK, add, fill_consent

E = "/surveys/1/editor"
YES_NO = [("option_id", "a"), ("option_code", "1"), ("option_label", "Ja"),
          ("option_id", "b"), ("option_code", "2"), ("option_label", "Nein")]
QUESTION = [("code", "raucher"), ("question", "Rauchen Sie?"), ("answer_mode", "required")] + YES_NO


def rule(n=0, codes=("2",), to="8", mode="is"):
    return [("jump", str(n)), (f"jump_{n}_mode", mode), (f"jump_{n}_to", to)] + [(f"jump_{n}_codes", c) for c in codes]


def save(client, *rules):
    return client.post(f"{E}/items/2", data=MultiDict(QUESTION + [("jump_shown", "1")] + [f for r in rules for f in r]))


def build(app, client):
    """Page 1: smoker (2; 1 = ja, 2 = nein); page 2: how often (4, required) and since when (5); page 3: brand (7) and
    health (8). Who does not smoke goes on with health."""
    fill_consent(client)
    for kind in ("single_choice", "page_break", "text_input", "text_input", "page_break", "text_input", "single_choice"):
        add(client, kind)                                           # 2, 3, 4, 5, 6, 7, 8
    for n, code in ((4, "wieoft"), (5, "seit"), (7, "marke")):
        client.post(f"{E}/items/{n}", data={"code": code, "question": f"{code}?", "answer_mode": "required"})
    client.post(f"{E}/items/8", data=MultiDict([("code", "gesund"), ("question", "Gesund?"), ("answer_mode", "optional")]
                                               + YES_NO))
    save(client, rule())


def start(app, client):
    r = client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        s = db.session.get(Survey, 1)
        assert not s.is_editable, r.data.decode()[:300]
        uid = s.code
    p = app.test_client()
    p.get(f"/s/{uid}")
    p.post(f"/s/{uid}", data=CONSENT_OK)
    return p, uid


def test_the_jump_is_stored_kept_and_removed_in_the_editor(app, client, survey):
    build(app, client)
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.config["jump"] == [{"op": "eq", "value": "2", "to": 8}]
        assert item_jump.rule_texts(item) == ["Bei Nein: weiter mit gesund"]
        assert item_jump.rule_texts(item, ui="en") == ["If Nein: continue with gesund"]
    html = client.get(f"{E}/items/2").data.decode()
    assert 'name="jump_0_codes" value="2" checked' in html and 'value="8" selected' in html
    assert "Ende des Blocks" in html and "data-jump-template" in html
    assert "data-jumps" not in client.get(f"{E}/items/4").data.decode()  # nothing to tick in a text field
    # a form without the fields (an older page, a script) keeps it; a form without rules removes it
    client.post(f"{E}/items/2", data=MultiDict(QUESTION))
    with app.app_context():
        assert db.session.get(Item, 2).config["jump"]
    save(client)
    with app.app_context():
        assert "jump" not in db.session.get(Item, 2).config
    # several answers, the end of the block, an empty line, and a target that is not offered (the consent)
    save(client, rule(0, ("1", "2"), "end"), rule(1, (), ""), rule(3, ("1",), "1"))
    with app.app_context():
        assert db.session.get(Item, 2).config["jump"] == [{"op": "in", "value": "1, 2", "to": "end"},
                                                          {"op": "eq", "value": "1", "to": None}]
        assert item_jump.rule_texts(db.session.get(Item, 2)) == ["Bei Ja oder Nein: weiter am Ende des Blocks"]


def test_labels_in_the_questionnaire(app, client, survey):
    build(app, client)
    html = client.get(E + "/").data.decode()
    assert html.count("übersprungen bei raucher") == 3                # wieoft, seit, marke
    assert "Übersprungen, wenn raucher: Nein" in html and "Bei Nein: weiter mit gesund" in html


def test_skips_questions_and_pages(app, client, survey):
    build(app, client)
    p, uid = start(app, client)
    p.post(f"/s/{uid}", data={"nav": "next", "i2": "2"})            # no smoker: page 2 is skipped, page 3 from gesund on
    html = p.get(f"/s/{uid}").data.decode()
    assert 'name="i4"' not in html and 'name="i7"' not in html and 'name="i8"' in html
    p.post(f"/s/{uid}", data={"nav": "next", "i8": "1"})            # "marke" is required but left out
    q = app.test_client()
    q.get(f"/s/{uid}")
    q.post(f"/s/{uid}", data=CONSENT_OK)
    q.post(f"/s/{uid}", data={"nav": "next", "i2": "1"})
    assert 'name="i4"' in q.post(f"/s/{uid}", data={"nav": "next", "i4": "", "i5": ""}, follow_redirects=True).data.decode()
    q.post(f"/s/{uid}", data={"nav": "next", "i4": "12", "i5": "2001"})
    assert 'name="i7"' in q.get(f"/s/{uid}").data.decode()
    q.post(f"/s/{uid}", data={"nav": "next", "i7": "x", "i8": "2"})
    with app.app_context():
        from app import ddi, export, export_documents

        s = db.session.get(Survey, 1)
        done = db.session.scalars(db.select(Response).filter_by(is_preview=False).order_by(Response.id)).all()
        assert [r.status for r in done] == [Response.COMPLETED] * 2
        assert not {"4", "5", "7"} & set(done[0].answers) and done[1].answers["7"] == "x"
        rows = export.rows(s)
        assert rows[0]["wieoft"] in (None, "") and rows[1]["wieoft"] == "12"   # empty, not -77
        assert rows[0]["qc_missing"] == 0                           # not shown is not left out
        book = {r[0]: r for r in export.codebook(s)}
        assert "Sprung übersprungen, wenn raucher: Nein" in book["marke"][4] and "-77" not in book["marke"][3]
        assert "Bei Nein: weiter mit gesund" in book["raucher"][4] and "Sprung" not in book["gesund"][4]
        text = export_documents.questionnaire_md(s)
        assert "*Jump:* If Nein: continue with gesund" in text and "*Skipped if:* raucher: Nein" in text
        assert export.paths_differ(s)
        words, expression = ddi.shown_if(s)[4][-1]
        assert words == "not (raucher: Nein)" and expression.startswith("not (raucher")
        assert 8 not in ddi.shown_if(s)


def test_going_back_and_changing_the_filter_drops_the_answers(app, client, survey):
    build(app, client)
    with app.app_context():
        db.session.get(Survey, 1).allow_back = True
        db.session.commit()
    p, uid = start(app, client)
    p.post(f"/s/{uid}", data={"nav": "next", "i2": "1"})
    p.post(f"/s/{uid}", data={"nav": "next", "i4": "20", "i5": "1999"})
    p.post(f"/s/{uid}", data={"nav": "back", "i7": "x"})
    p.post(f"/s/{uid}", data={"nav": "back", "i4": "20", "i5": "1999"})
    p.post(f"/s/{uid}", data={"nav": "next", "i2": "2"})
    assert 'name="i7"' not in p.get(f"/s/{uid}").data.decode()
    p.post(f"/s/{uid}", data={"nav": "next", "i8": "1"})
    with app.app_context():
        response = db.session.scalars(db.select(Response).filter_by(is_preview=False)).one()
        assert response.status == Response.COMPLETED and not {"4", "5", "7"} & set(response.answers)


def test_end_of_the_block_several_jumps_and_the_own_condition(app, client, survey):
    build(app, client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        items = {i.code: i for b in s.blocks for i in b.items}
        filt, gesund, seit, marke = (items[c] for c in ("raucher", "gesund", "seit", "marke"))
        filt.config = {**filt.config, "jump": [{"op": "eq", "value": "2", "to": "end"}, {"op": "eq", "value": "1", "to": 7}]}
        assert not runtime.applies(gesund, {2: "2"}) and runtime.applies(gesund, {2: "1"})
        assert not runtime.applies(seit, {2: "1"}) and runtime.applies(marke, {2: "1"})
        assert runtime.applies(seit, {})                            # not answered: no jump
        assert runtime.present([seit], {2: "1"}) == [] and runtime.conditional(gesund) and not item_jump.over(filt)
        # the condition of the question itself counts as well
        marke.config = {**marke.config, "when": {"item": "p:src", "op": "eq", "value": "a"}}
        assert not runtime.applies(marke, {2: "1"}) and runtime.applies(marke, {2: "1", "p:src": "a"})
        # a filter question that is not shown itself does not jump
        filt.config = {**filt.config, "jump": [{"op": "empty", "value": "", "to": "end"}]}
        assert not runtime.applies(gesund, {})
        filt.config = {**filt.config, "when": {"item": "p:src", "op": "eq", "value": "a"}}
        assert runtime.applies(gesund, {}) and not runtime.applies(gesund, {"p:src": "a"})
        # in a loop: the answers of the pass
        filt.config = {**{k: v for k, v in filt.config.items() if k != "when"}, "jump": [{"op": "eq", "value": "2", "to": 8}]}
        answers = {"2#r1": "2", "2#r2": "1"}
        assert runtime.present([seit], answers, "r1") == [] and runtime.present([seit], answers, "r2") == [seit]
        db.session.rollback()


def test_check_warns_about_a_jump_without_effect(app, client, survey):
    build(app, client)

    def found(s):
        return [f for f in design.check(s) if f.item_id == 2 and "ohne Wirkung" in f.message]

    with app.app_context():
        s = db.session.get(Survey, 1)
        filt = db.session.get(Item, 2)
        assert not found(s)
        for rules, why in (([{"op": "eq", "value": "2", "to": 2}], "späteren Seite"),
                           ([{"op": "eq", "value": "2", "to": 1}], "selben Block"),
                           ([{"op": "eq", "value": "2", "to": 999}], "nicht mehr"),
                           ([{"op": "eq", "value": "2", "to": 4}], "entfallen könnte"),
                           ([{"op": "in", "value": "", "to": 8}], "angekreuzt"),
                           ([{"op": "eq", "value": "2", "to": None}], "kein Ziel")):
            filt.config = {**filt.config, "jump": rules}
            assert len(found(s)) == 1 and why in found(s)[0].message and found(s)[0].severity == "warning"
            assert item_jump.labels(s) == ({}, {}) and runtime.applies(db.session.get(Item, 5), {2: "2"})
        db.session.rollback()
    page = client.post(f"{E}/items/8/delete", follow_redirects=True).data.decode()
    assert "Der Sprung von raucher" in page
    with app.app_context():
        assert found(db.session.get(Survey, 1))
    assert "(ohne Wirkung)" in client.get(f"{E}/items/2").data.decode()


def test_locked_in_a_running_survey(app, client, survey):
    build(app, client)
    start(app, client)
    save(client)
    with app.app_context():
        assert db.session.get(Item, 2).config["jump"] == [{"op": "eq", "value": "2", "to": 8}]
    assert "Der Sprung gehört zur Logik" in client.get(f"{E}/items/2").data.decode()


def test_dummies_duration_duplicate_copy_and_survey_file(app, client, survey):
    build(app, client)
    with app.app_context():
        from app import dummy, duplicate, duration, transfer

        s = db.session.get(Survey, 1)
        figures = design.stats(s)
        assert (figures["branches"], figures["paths"]) == (1, 2)
        dummy.generate(s, 12, seed=3)
        db.session.commit()
        dummies = [r for r in db.session.scalars(db.select(Response).filter_by(source="dummy"))
                   if r.status == Response.COMPLETED]
        assert dummies and all(("7" in r.answers) == (r.answers["2"] == "1") for r in dummies)
        est = duration.estimate(s)
        assert est["low"] < est["high"] and est["has_branches"]
        new, notes = duplicate.create(s, db.session.get(User, 1), "Welle 2")
        twin = {i.code: i for b in new.blocks for i in b.items}
        assert twin["raucher"].config["jump"][0]["to"] == twin["gesund"].id != 8 and not notes
        alone = duplicate.copy_item(db.session.get(Item, 2), new)
        assert "jump" not in alone.config and "Sprung" in alone.cond_note
        data = json.dumps(transfer.dump(s)).encode()
    with app.test_request_context():
        other, notes = transfer.create(transfer.loads(data), db.session.get(User, 1), "Dritte")
        twin = {i.code: i for b in other.blocks for i in b.items}
        assert twin["raucher"].config["jump"] == [{"op": "eq", "value": "2", "to": twin["gesund"].id}]
        raw = json.loads(data)
        for block in raw["blocks"]:
            block["items"] = [i for i in block["items"] if i["code"] != "gesund"]
        third, notes = transfer.create(raw, db.session.get(User, 1), "Vierte")
        twin = {i.code: i for b in third.blocks for i in b.items}
        assert "jump" not in twin["raucher"].config and any("ohne einen Sprung" in n for n in notes)


def test_duplicating_the_block_jumps_inside_the_copy(app, client, survey):
    build(app, client)
    client.post(f"{E}/blocks/2/duplicate")
    with app.app_context():
        twin = {i.code: i for b in db.session.get(Survey, 1).blocks for i in b.items}
        assert twin["raucher_2"].config["jump"][0]["to"] == twin["gesund_2"].id
        assert twin["raucher"].config["jump"][0]["to"] == 8
    client.post(f"{E}/items/2/duplicate")                           # the question alone: the target stays
    with app.app_context():
        twin = {i.code: i for b in db.session.get(Survey, 1).blocks for i in b.items}
        assert twin["raucher_3"].config["jump"][0]["to"] == 8


def test_preview_says_what_was_skipped(app, client, survey):
    build(app, client)
    client.get(f"{E}/preview?restart=1")
    client.post(f"{E}/preview", data={"nav": "next", **CONSENT_OK})
    page = client.post(f"{E}/preview", data={"nav": "next", "i2": "2"}, follow_redirects=True).data.decode()
    assert "Übersprungen: wieoft, seit, marke (Sprung von raucher, Bei Nein: weiter mit gesund)" in page
    client.get(f"{E}/preview?restart=1")
    client.post(f"{E}/preview", data={"nav": "next", **CONSENT_OK})
    page = client.post(f"{E}/preview", data={"nav": "next", "i2": "1"}, follow_redirects=True).data.decode()
    assert "Sprung: übersprungen, wenn raucher: Nein" in page and "Übersprungen:" not in page


def test_paper_word_and_loading_by_block(app, client, survey):
    build(app, client)
    with app.test_request_context():
        import io
        import random

        from docx import Document

        from app import blockload, paper_pdf, questionnaire_docx

        s = db.session.get(Survey, 1)
        layout = runtime.build_layout(s, random.Random(1))
        texts = " ".join(str(op) for page in paper_pdf.build_sheet(s, "de", layout)[0] for op in page)
        assert "Bei Nein: weiter mit Frage" in texts
        ctx = paper_pdf.Ctx(s, "de", layout)
        ctx.before = [(0, None, 1, 1), (1, None, 2, 2), (2, None, 4, 3), (2, None, 5, 4), (3, None, 7, 5), (3, None, 8, 6)]
        notes = paper_pdf._jump_notes(ctx, db.session.get(Item, 2), 1, None)
        assert len(notes) == 1 and "weiter mit Frage 6" in str(vars(notes[0]))
        words = "\n".join(p.text for p in Document(io.BytesIO(questionnaire_docx.build(s))).paragraphs)
        assert "Bei Nein: weiter mit „Gesund?“" in words
        # the pages of the block depend on an answer given in it: not loaded at once
        assert any("wieoft" in why and "raucher" in why for why in blockload.reasons(s, s.blocks[1]))


def test_the_jump_weighs_itself_against_a_condition(app, client, survey):
    """Handbook and learning aids 2026-12-03, E5: the field "Sprung" of the element page has its "Warum?" that sets
    the jump against "Nur zeigen, wenn …" and a condition in the flow, in German and English, phase Planen."""
    from app import learning

    build(app, client)
    html = client.get(f"{E}/items/2").data.decode()
    jump = html.split('data-jumps data-jumps-max')[1].split("</fieldset>")[0]
    assert "Warum? Sprung oder Bedingung?" in jump and "Dillman" in jump
    assert "jump_or_condition" in learning.REASONS_EN and "jump_or_condition" in learning.REASON_PLACES
    assert learning.REASON_PHASES.get("jump_or_condition", 0) == 0
