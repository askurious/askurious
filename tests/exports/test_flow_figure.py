"""The flow as a drawing in the survey material (app/flow_figure.py, app/study_material.py; Ralf 2026-12-18, E1–E9):
blocks with their numbers, conditions, randomisations, loops and ends on the page "Ablauf auf einen Blick", links to
part 2, the variants of two randomisations and the grey levels of a variant's PDF."""
import io
import zipfile

from pypdf import PdfReader

from app import flow_figure, study_conditions, study_material
from app.extensions import db
from app.models import Block, Item, Survey
from tests.conftest import fill_consent


def _pages(body):
    return [page.extract_text().replace("\n", " ") for page in PdfReader(io.BytesIO(body)).pages]


def _before_part_1(body):
    return " ".join(_pages(body)).split("Teil 1: Fragebogen")[0]


def build_sample(app, client, second_rand=True, levels=3):
    """A survey like the mock-up: a screening question with a condition that ends the young, a quota calculation, a
    randomisation of `levels` texts, a loop, a block with display logic and, with second_rand, a second randomisation."""
    fill_consent(client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        lang = s.default_language
        made = {}

        def block(name, *items):
            b = Block(survey=s, position=10 + len(made), titles={lang: name}, show_title=True)
            db.session.add(b)
            db.session.flush()
            for n, (kind, code, config) in enumerate(items, start=1):
                db.session.add(Item(block=b, type=kind, code=code, answer_mode="optional", position=n, config=config,
                                    texts={lang: {"question": f"Frage {code}", "options": {"o1": "ja", "o2": "nein"}}}))
            db.session.flush()
            made[name] = b.id
            return b.id

        options = {"options": [{"id": "o1", "code": "1"}, {"id": "o2", "code": "2"}]}
        block("Soziodemografie", ("single_choice", "jung", options), ("text_input", "beruf", {}))
        young = db.session.scalar(db.select(Item).filter_by(code="jung"))
        texts = [block(f"Text {n}", ("info", f"T{n}", {})) for n in range(1, levels + 1)]
        block("Produktbewertung", ("text_input", "produkt", {}))
        block("Einstellungen", ("text_input", "e1", {}), ("text_input", "e2", {"when": {"item": young.id, "op": "eq", "value": "2"}}))
        sources = [block(f"Quelle {n}", ("info", f"Q{n}", {})) for n in (1, 2)] if second_rand else []
        block("Abschluss", ("text_input", "ende", {}))
        consent = [c for c in s.flow.get("children", []) if c.get("t") == "block"][:1] if s.flow else []
        children = consent + [
            {"t": "block", "block": made["Soziodemografie"]},
            {"t": "branch", "id": "b1", "cond": {"item": young.id, "op": "eq", "value": "1"},
             "children": [{"t": "end", "id": "e1", "kind": "screenout", "text": {}}]},
            {"t": "else", "id": "x1", "of": "b1", "children": [{"t": "quota", "id": "q1", "quotas": []}]},
            {"t": "rand", "id": "r1", "code": "cond1", "name": "Rahmung", "k": 1, "balanced": True, "shuffle": False,
             "children": [{"t": "block", "block": b} for b in texts]},
            {"t": "loop", "id": "l1", "name": "Produkte", "code": "loop1", "columns": [], "rows": [{}, {}, {}, {}, {}, {}],
             "mode": "k", "k": 3, "order": "random", "balanced": True,
             "children": [{"t": "block", "block": made["Produktbewertung"]}]},
            {"t": "block", "block": made["Einstellungen"]}]
        if second_rand:
            children.append({"t": "rand", "id": "r2", "code": "cond2", "name": "Quelle", "k": 1, "balanced": True,
                             "shuffle": False, "children": [{"t": "block", "block": b} for b in sources]})
        children.append({"t": "block", "block": made["Abschluss"]})
        s.flow = {"t": "root", "children": children}
        db.session.commit()
        return made


def _say(de, en):
    return de


def _outline(s, numbers, has_logic):
    from app import flow

    words = flow_figure.Words(_say, numbers, has_logic, lambda block: block.title(s.default_language),
                              lambda cond: "Bedingung", lambda node: ("Screen-out", True), lambda node, i: f"Stufe {i + 1}")
    return flow_figure.outline(flow.tree(s), s.blocks, words)


def test_the_outline_holds_every_step_with_the_numbers_of_its_questions(app, client, survey):
    build_sample(app, client)
    with app.test_request_context():
        s = db.session.get(Survey, 1)
        numbers = {i.id: n for n, i in enumerate((i for b in s.blocks for i in b.items if i.code != "consent"), start=1)}
        tree = _outline(s, numbers, lambda item: bool((item.config or {}).get("when")))
    kinds = [box["k"] for box in tree["items"]]
    assert kinds[:2] == ["block", "block"] and "decide" in kinds and "loop" in kinds  # consent, screening
    branch = next(box for box in tree["items"] if box["k"] == "decide" and box["kind"] == "branch")
    assert branch["label"] == "Wenn Bedingung" and [arm["tag"] for arm in branch["arms"]] == ["ja", "sonst"]
    assert flow_figure.stops(branch["arms"][0]["body"]) and not flow_figure.stops(branch)  # the young leave there
    rand = next(box for box in tree["items"] if box.get("kind") == "rand")
    assert "1 von 3 je Person, ausbalanciert" in rand["label"] and [a["tag"][:1] for a in rand["arms"]] == ["A", "B", "C"]
    loop = next(box for box in tree["items"] if box["k"] == "loop")
    assert loop["meta"] == "3 von 6 Zeilen je Person, zufällige Reihenfolge"
    attitudes = next(box for box in tree["items"] if box.get("title") == "Einstellungen")
    assert attitudes["logic"] == "1 Element mit Anzeigelogik" and "2 Elemente" in attitudes["meta"]
    assert "Nr. " in attitudes["meta"]


def test_the_page_before_part_1_shows_the_flow_and_the_variants(app, client, survey):
    build_sample(app, client)
    with app.test_request_context():
        body = study_material.build(db.session.get(Survey, 1), "de")
    first = _before_part_1(body)
    assert "Ablauf auf einen Blick" in first
    for words in ("Soziodemografie", "Ende: Screen-out", "Quotenberechnung", "Randomisierung cond1", "Schleife „Produkte“",
                  "1 Element mit Anzeigelogik", "Abgeschlossen", "Varianten der Randomisierungen", "Variante 6 · 1/6"):
        assert words in first, words
    assert "Format 4" in " ".join(_pages(body))


def test_a_box_links_to_its_block_in_part_2(app, client, survey):
    build_sample(app, client, second_rand=False)
    with app.test_request_context():
        body = study_material.build(db.session.get(Survey, 1), "de")
    reader = PdfReader(io.BytesIO(body))
    part_2 = next(n for n, page in enumerate(reader.pages) if "Teil 2: Fragebogen mit Anmerkungen" in page.extract_text())
    targets = [reader.get_page_number(a.get_object()["/Dest"][0].get_object())
               for page in reader.pages[:part_2] for a in page.get("/Annots") or []]
    assert len(targets) == 8 and all(t >= part_2 for t in targets)  # each block of the drawing, into part 2
    assert "Block 1" not in _before_part_1(body)  # an empty block is no step


def test_many_levels_stand_one_below_the_other(app, client, survey):
    build_sample(app, client, second_rand=False, levels=6)
    with app.test_request_context():
        s = db.session.get(Survey, 1)
        tree = _outline(s, {}, lambda item: False)
        rand = next(box for box in tree["items"] if box.get("kind") == "rand")
        assert flow_figure._list_mode(rand, 480)
        body = study_material.build(s, "de")
    assert "F Stufe 6" in _before_part_1(body) or "F Text 6" in _before_part_1(body)


def test_a_variant_shows_its_own_level_and_the_others_grey(app, client, survey):
    build_sample(app, client)
    with app.test_request_context():
        body = study_material.variants_zip(db.session.get(Survey, 1), "de")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = sorted(n for n in z.namelist() if n.startswith("variante-"))
        one = z.read(names[0])
    assert len(names) == 6
    assert "Ablauf auf einen Blick" not in " ".join(_pages(one))  # the drawing stands under the variant's own heading
    assert "Randomisierung cond1" in " ".join(_pages(one))
    reader = PdfReader(io.BytesIO(one))
    assert not any(page.get("/Annots") for page in reader.pages)  # no part 2, so no links


def test_shares_and_the_cross_of_two_randomisations():
    rands = [{"id": "r1", "k": 1, "children": [{}, {}, {}]}, {"id": "r2", "k": 1, "children": [{}, {}]}]
    found = [{"r1": (i,), "r2": (j,)} for i in range(3) for j in range(2)]
    assert flow_figure.grid(rands, found) == [[1, 2], [3, 4], [5, 6]]
    assert str(flow_figure.share(rands, found[0])) == "1/6"
    nested = [{"r1": (0,), "r2": (0,)}, {"r1": (0,), "r2": (1,)}, {"r1": (1,)}]
    assert flow_figure.grid(rands, nested) is None  # r2 lies behind a level of r1: a list, not a cross
    assert str(flow_figure.share([{"id": "r", "k": 2, "children": [{}, {}, {}, {}]}], {"r": (0, 1)})) == "1/6"


def _bookmarks(outline):
    out = []
    for entry in outline:
        out += _bookmarks(entry) if isinstance(entry, list) else [entry.title]
    return out


def test_the_material_reads_the_same_everywhere(app, client, survey):
    """Review of 2026-12-18: one word for the levels (E1), level A not in the blue of display logic (E2), one sentence
    for a randomisation in the drawing and parts 2 and 3 (E3), the loop's rows in part 2 (E4), the legend where its
    colours are (E7), no word counts (E8), bookmarks (E6), no empty separated section (E12)."""
    build_sample(app, client)
    with app.test_request_context():
        body = study_material.build(db.session.get(Survey, 1), "de")
    text = " ".join(_pages(body))
    first, rest = text.split("Teil 1: Fragebogen", 1)
    part_2, part_3 = rest.split("Teil 2: Fragebogen mit Anmerkungen", 1)[1].split("Teil 3: Alle Versuchsbedingungen", 1)
    assert "1 von 3 je Person, ausbalanciert" in first
    assert "Randomisierung „Rahmung“ (cond1): 1 von 3 je Person, ausbalanciert" in part_2
    assert "Ziehung: 1 von 3 je Person, ausbalanciert" in part_3
    assert "Schleife „Produkte“: 3 von 6 Zeilen je Person, zufällige Reihenfolge" in part_2
    assert "Versuchsbedingung cond1 = A" in part_2 and "Bedingung cond1" not in part_2.replace("Versuchsbedingung", "")
    assert "Die Farben der Anmerkungen" in part_2 and "Anzeigelogik und Bedingungen" not in first
    assert "Wörter in allen" not in part_3 and "Zahl in Spalte cond1_level" in part_3
    assert "Getrennter Abschnitt" not in first
    assert not set(study_material.LEVEL_COLOURS[:2]) & set(study_material.colours().values())
    marks = _bookmarks(PdfReader(io.BytesIO(body)).outline)
    assert marks[:3] == ["Ablauf auf einen Blick", "Teil 1: Fragebogen", "Teil 2: Fragebogen mit Anmerkungen"]
    assert "Teil 3: Alle Versuchsbedingungen" in marks and "Soziodemografie" in marks and "Rahmung" in marks


def test_levels_that_are_different_parts_are_listed_not_compared(app, client, survey):
    """E13: levels without the same elements are listed with their blocks, which link to part 2; a randomisation of
    versions of one text is still compared element by element."""
    made = build_sample(app, client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        tree = dict(s.flow)
        children = [c for c in tree["children"] if c.get("block") != made["Einstellungen"]]
        for c in children:
            if c.get("id") == "r2":
                c["children"] = [{"t": "block", "block": made["Quelle 1"]}, {"t": "block", "block": made["Einstellungen"]}]
        s.flow = {**tree, "children": children}
        db.session.commit()
    with app.test_request_context():
        s = db.session.get(Survey, 1)
        blocks = {b.id: b for b in s.blocks}
        rands = study_material.randomisations(s)
        assert [study_conditions.comparable(r, blocks) for r in rands] == [True, False]
        body = study_material.build(s, "de")
    part_3 = " ".join(_pages(body)).split("Teil 3: Alle Versuchsbedingungen", 1)[1]
    assert "Element: T1 / T2 / T3" in part_3
    assert "Die Stufen sind verschiedene Teile des Fragebogens" in part_3 and "Element: Q1 / e1" not in part_3
    assert "Einstellungen (2 Elemente, Nr." in part_3


def test_long_titles_take_a_second_line_and_numbers_are_never_cut():
    """E10: a title wider than its box goes on in a second line; the line below drops pages and elements first."""
    box = {"title": "Lernen mit KI-Chatbots: Funktionen und Tools", "parts": ["3 Seiten", "7 Elemente", "Nr. 21–27"]}
    assert len(flow_figure.title_lines(box["title"], 120)) == 2 and flow_figure.title_lines("Kurz", 120) == ["Kurz"]
    assert flow_figure.meta_line(box, 60).endswith("Nr. 21–27")
    assert flow_figure.meta_line(box, 400) == "3 Seiten · 7 Elemente · Nr. 21–27"
