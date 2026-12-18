"""The survey material as one PDF (concept "Vereinheitlichung der Befragungsexporte", E10; Ralf 2026-10-23 in the thread
"Data Colada 140": A, B and C).

Part 1 shows the questionnaire as participants see it, in the flow's order, its questions numbered. Part 2 shows the same
questionnaire with what a reader of a study needs to judge it, in colour beside each element: variable names, the
display logic and the conditions of the flow, random orders and randomisations, required answers, checks of the
answers and quality rules, the instruments with their source. A condition stands beside the element it rules, not in an
appendix, so a reader sees at a glance who saw what (the reason of the thread "Data Colada 140": a study's material must
show what participants were shown and under which conditions).

The PDF is made without AI, from the survey alone, and it is deterministic: the same questionnaire gives the same bytes
(reportlab's invariant mode, no date of creation in it). The pre-registration freezes it next to the survey file
(app/prereg.py), so its SHA-256 there says which material belonged to the start of the fieldwork, and the Zenodo and
Coscine package carry it (public: without the wording of instruments that may not be passed on).

A randomised survey gets more (concept "Befragungsmaterial mit sichtbarer Randomisierung", Data Colada 140): part 1 is
one path through it, the first level of every randomisation, and says so; part 2 marks each condition's blocks with
its letter and colour; part 3 shows all conditions, how they were assigned and how they differ (app/study_conditions.py,
the differences worked out by app/variants.py). It comes last so that part 2 is part 2 in every survey, with a
randomisation or without one. Images stand in the PDF, with their prompt and model.

The texts of the questionnaire are in the survey's default language; the frame (headings, notes) in the language of the
person who downloads or freezes it. The fonts are those of app/pdf_fonts.py, as on the paper questionnaire: Noto Sans
for Latin, Greek and Cyrillic everywhere, Arabic (right to left) and Chinese where the image has their fonts."""
import functools
import io
import itertools
import math
import os
import re
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any

from app import flow, flow_figure, pdf_fonts, storage, variants
from app.items.base import legal_flat, plain

Node = dict[str, Any]  # a node of the flow
Order = Sequence[tuple[Node, int]]  # [(node, depth)] of the flow in its order
Styles = Mapping[str, Any]  # the paragraph styles of _styles
Note = tuple[str, str]  # (colour key, text) beside an element in part 2
Choice = Mapping[Any, Iterable[int]]  # {randomisation id: indices of its drawn levels}

# The notes of part 2 take the colours of the researcher pages (app/static/app.css, read below, so the two never drift
# apart): conditions in the blue of conditions there (.badge-cond), instruments in the green of constructs
# (.badge-construct), required answers, checks and ends in the orange of "check this" (--caution), variables in the
# grey of secondary text. Random orders have no colour of their own there; they take the data colour "reddish purple"
# of Okabe & Ito (--chart-4), which judges nothing and is apart from the violet of AI (Ralf 2026-10-24, thread
# "Data Colada 140"). Each is 4.5 : 1 and more on white (tests/exports/test_study_material.py).
ROLES = {"logic": "--accent", "random": "--chart-4", "check": "--caution", "variable": "--muted", "source": "--ok"}
# the values of app.css at the time of writing: used only if the style sheet cannot be read
FALLBACK = {"--accent": "#2957a4", "--chart-4": "#8d5273", "--caution": "#a35300", "--muted": "#6b6b66",
            "--ok": "#1f6b2a", "--fg": "#1c1c1a", "--border-strong": "#cfcdc5"}
MODES = {"required": ("Pflicht", "Required"), "nudge": ("Erinnern, wenn leer", "Remind if empty"),
         "optional": ("Freiwillig", "Optional")}
# app/items/text.py names the checks in German only
CHECKS = {"integer": ("Ganze Zahl", "Whole number"), "decimal": ("Dezimalzahl", "Decimal number"),
          "email": ("E-Mail-Adresse", "Email address"), "plz_de": ("Postleitzahl (DE)", "Postcode (DE)"),
          "regex": ("Eigener regulärer Ausdruck", "Own regular expression")}
INDENT = 6  # mm per level of the flow in part 2 (inside a condition, a randomisation, a loop)
PAD = 6  # pt: reportlab's frame keeps this padding inside the margins
# height of the survey's logo on the first page, by its size
LOGO_MM: dict[str | None, int] = {"s": 9, "m": 12, "l": 16}
NAME = "survey-material.pdf"
FORMAT = 4  # of this PDF, in its footer: a new format gives other bytes for the same questionnaire (app/prereg.py)
# the letters' colours of a randomisation, darkened to 4.5 : 1 on white. The first two are no colour of the notes (ROLES),
# so level A is not taken for display logic (E2); the letter stands in the text as well, so the conditions stay apart in
# black and white and for those who cannot tell the colours apart.
LEVEL_COLOURS = ("#b3261e", "#00756f", "#6f6200", "#5a4fa2", "#0072b2", "#b84f00", "#444444")
VARIANTS_WARN = 50  # from here on the export page warns of the time and the size of the ZIP of all variants
VARIANTS_MAX = 250  # more cannot be downloaded for now (Philipp 2026-11-04)
VARIANTS_TABLE = 48  # up to this many variants are listed below the flow, more only counted
FIGURE_MM = 245  # a step of the drawing of the flow taller than this is drawn collapsed
ROW_MM = 235  # a table row taller than this cannot stay whole on a page
PICTURE_PX = 900  # longest side of an embedded image
PICTURE_MM = 110  # its width in parts 1 and 2
ROUND_ORDER = {"likert": ("Aussagen in zufälliger Reihenfolge", "Statements in random order"),
               "semantic": ("Begriffspaare in zufälliger Reihenfolge", "Word pairs in random order"),
               "single_choice": ("Antworten in zufälliger Reihenfolge", "Answer options in random order"),
               "multiple_choice": ("Antworten in zufälliger Reihenfolge", "Answer options in random order")}


@functools.lru_cache(maxsize=1)
def tokens() -> dict[str, str]:
    """{token: value} of the light token block of app.css (the first ":root"), with FALLBACK for what is missing. The
    Docker image serves the style sheet minified, so comments are removed before reading."""
    path = os.path.join(os.path.dirname(__file__), "static", "app.css")
    try:
        with open(path, encoding="utf-8") as f:  # storage: local (the code)
            text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        block = re.search(r":root\s*\{([^}]*)\}", text).group(1)  # type: ignore[union-attr]  # none: caught below
        found = {k: v.strip() for k, v in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+)", block)}
    except (OSError, AttributeError):
        found = {}
    return {k: found.get(k, v) if re.fullmatch(r"#[0-9a-fA-F]{6}", found.get(k, "")) else v for k, v in FALLBACK.items()}


def colours() -> dict[str, str]:
    """{role: #rrggbb} of the notes in part 2, the same in the legend."""
    return {role: tokens()[token] for role, token in ROLES.items()}


def _cap(text: Any) -> str:
    """A text after a colon starts with a capital (house style)."""
    text = str(text or "")
    return text[:1].upper() + text[1:]


def _safe(text: Any) -> str:
    """Escaped for a Paragraph, every character in a font that has it (app/pdf_fonts.py)."""
    return pdf_fonts.markup(text)


def Paragraph(text: str, style: Any, **kw: Any) -> Any:
    """reportlab's Paragraph, set right to left or broken between Chinese characters where the text needs it."""
    return pdf_fonts.paragraph(text, style, **kw)


def _words(text: str | None) -> str:
    """A text of the questionnaire as plain words: without its formatting marks, line breaks kept."""
    return _safe(plain(text or "")).replace("\n", "<br/>")


TAGS = {"b": ("<b>", "</b>"), "i": ("<i>", "</i>"), "u": ("<u>", "</u>"), "sub": ("<sub>", "</sub>"),
        "sup": ("<super>", "</super>"), "small": ('<font size="8">', "</font>")}


def tokens_markup(tokens: Iterable[tuple[str, Any]], open_tag: str = "", close_tag: str = "") -> str:
    """Words of app/variants.py as markup, each stretch of one style in its tags, between open_tag and close_tag (a
    mark around them; line breaks stay outside it, so a mark never runs over an empty line)."""
    out: list[str]
    run: list[str]
    style: Any
    out, run, style = [], [], None

    def flush() -> None:
        if run:
            text = _safe("".join(run))
            for name in style or ():
                text = TAGS[name][0] + text + TAGS[name][1] if name in TAGS else text
            out.append(open_tag + text + close_tag)
            run.clear()

    for word, kind in tokens:
        if word.startswith("\n"):
            flush()
            out.append("<br/>" * min(2, len(word)))
        else:
            if kind != style:
                flush()
                style = kind
            run.append(word)
    flush()
    return "".join(out)


def _rich(text: str | None) -> str:
    """A text of the questionnaire as participants read it: paragraphs, bold, italic, high and low. Right-to-left text
    stays plain: it is ordered as a whole, not word by word (app/pdf_fonts.py)."""
    text = text or ""
    return _words(text) if pdf_fonts.has_rtl(plain(text)) else tokens_markup(variants.parse(text))


class _Doc:
    def __init__(self, survey: Any, ui: str | None, public: bool) -> None:
        from app import export

        self.survey, self.ui, self.public = survey, ui, public
        self.lang = survey.default_language
        self.withheld = export.withheld(survey) if public else set()
        self.numbers: dict[Any, int] = {}
        self.accent, self.logo = _look(survey)
        self.levels = _levels(survey)  # {block id: (randomisation, index of the level)}
        self.pictures: dict[str, tuple[Any, ...]] = {}

    def say(self, de: str, en: str) -> str:
        return en if self.ui == "en" else de


def _levels(survey: Any) -> dict[Any, tuple[Node, int]]:
    """{block id: (randomisation, index of its level)}: the innermost randomisation a block lies in."""
    out: dict[Any, tuple[Node, int]] = {}

    def rec(node: Node, here: tuple[Node, int] | None) -> None:
        for i, child in enumerate(node.get("children") or []):
            mine = (node, i) if node.get("t") == "rand" else here
            if child.get("t") == "block":
                if mine:
                    out[child.get("block")] = mine
            else:
                rec(child, mine)

    rec(flow.tree(survey), None)
    return out


def level_letter(i: int) -> str:
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i] if i < 26 else str(i + 1)


def level_colour(i: int) -> str:
    return LEVEL_COLOURS[i % len(LEVEL_COLOURS)]


def level_tint(i: int) -> str:
    """The level's colour, very light: behind words, with dark text on it."""
    red, green, blue = (int(level_colour(i)[k:k + 2], 16) for k in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*(round(255 - (255 - c) * 0.2) for c in (red, green, blue)))


def level_name(survey: Any, node: Node, i: int) -> str:
    """What the data hold for this level (app/export.py, the column of the randomisation)."""
    return plain(flow.child_label(survey, node["children"][i]))


def level_tag(doc: _Doc, node: Node, i: int) -> str:
    """cond1 = A: Gewinn-Framing (Stufe 1 von 3), with the letter in the text: never in colour alone."""
    return doc.say("{code} = {letter}: {name} (Stufe {i} von {n})", "{code} = {letter}: {name} (level {i} of {n})").format(
        code=node.get("code"), letter=level_letter(i), name=level_name(doc.survey, node, i), i=i + 1,
        n=len(node.get("children") or []))


def _look(survey: Any) -> tuple[str, tuple[str, float, float, str] | None]:
    """(accent, logo) of the survey's design (app/theme.py; an organisation design is one): the accent made readable
    on white paper (4.5 : 1), for the headings and the line in the head; the logo as (path, width, height in mm,
    position) or None. Without a design of its own: the blue of the researcher pages and no logo. An SVG logo is left
    out: the standard PDF tools of reportlab draw only raster images. The colours of the notes stay fixed."""
    from app import media, theme

    look = theme.of(survey)
    own = look.get("preset") != "askurious" and look["colors"].get("accent")
    accent = theme.readable(own, "#ffffff") if own else tokens()["--accent"]
    logo = look.get("logo") or {}
    name = logo.get("file") or ""
    path = os.path.join(media.upload_folder(survey.uid), name) if name and not name.endswith(".svg") else ""
    if not path or not storage.isfile(path):
        return accent, None
    height = LOGO_MM.get(logo.get("size"), LOGO_MM["m"])
    width = min(80, height * max(1, logo.get("w", 1)) / max(1, logo.get("h", 1)))
    return accent, (path, width, width * max(1, logo.get("h", 1)) / max(1, logo.get("w", 1)), logo.get("position", "left"))


def _styles(accent: str) -> dict[str, Any]:
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    pdf_fonts.register()
    base, ink, muted = getSampleStyleSheet(), tokens()["--fg"], tokens()["--muted"]
    out = {
        "title": ParagraphStyle("t", parent=base["Title"], fontName=pdf_fonts.BOLD, fontSize=18, leading=22,
                                alignment=TA_LEFT, textColor=ink, spaceAfter=2),
        "subtitle": ParagraphStyle("st", parent=base["BodyText"], fontName=pdf_fonts.REGULAR, fontSize=9.5, leading=12.5,
                                   textColor=muted, spaceBefore=0),
        "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName=pdf_fonts.BOLD, fontSize=14, leading=18,
                             spaceBefore=6, spaceAfter=6, textColor=accent),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName=pdf_fonts.BOLD, fontSize=11.5, leading=15,
                             spaceBefore=8, spaceAfter=3, textColor=accent, keepWithNext=1),
        "body": ParagraphStyle("b", parent=base["BodyText"], fontName=pdf_fonts.REGULAR, fontSize=9.5, leading=12.5,
                               spaceBefore=5, spaceAfter=1, textColor=ink),
        "answer": ParagraphStyle("a", parent=base["BodyText"], fontName=pdf_fonts.REGULAR, fontSize=9.5, leading=12,
                                 spaceBefore=0, spaceAfter=0, leftIndent=10, textColor=ink),
        "small": ParagraphStyle("s", parent=base["BodyText"], fontName=pdf_fonts.REGULAR, fontSize=8, leading=10, textColor=ink),
    }
    for key, colour in colours().items():
        out[key] = ParagraphStyle(key, parent=out["small"], textColor=colour)
    out["box"] = ParagraphStyle("box", parent=out["body"], spaceBefore=0, spaceAfter=0)
    out["cell"] = ParagraphStyle("cell", parent=out["small"], fontSize=8.5, leading=11)
    return out


def page_table(rows: list[list[Any]], **options: Any) -> Any:
    """reportlab's Table whose rows stay whole, unless one is taller than a page (a long prompt or consent text): only
    that may split, since a row split over a page loses its place on the line and leaves half a question behind."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Table

    whole = Table(rows, **options)
    whole.wrap(sum(options["colWidths"]), 100_000)
    return Table(rows, splitInRow=1, **options) if max(whole._rowHeights) > ROW_MM * mm else whole


def _swatch(colour: str) -> Any:
    """A small filled square in a note colour, for the legend (a drawn square: the standard fonts have no glyph for it)."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Flowable

    class Swatch(Flowable):
        def wrap(self, *_: Any) -> tuple[float, float]:
            return 2.8 * mm, 2.8 * mm

        def draw(self) -> None:
            self.canv.setFillColor(colour)
            self.canv.setStrokeColor(colour)
            self.canv.rect(0, 0.3 * mm, 2.8 * mm, 2.8 * mm, stroke=0, fill=1)

    return Swatch()


# --- what an element shows ------------------------------------------------------------------------------------


def _choice_answers(mark: str) -> Any:
    """Options to tick, one line each behind `mark` (a box for several, a circle for one); annotated with the codes."""
    return lambda doc, item, annotated: _options(doc, item, annotated, mark)


def _options(doc: _Doc, item: Any, annotated: bool, mark: str) -> list[str]:
    code = (lambda o: f' <font color="{colours()["variable"]}">[{_safe(o.get("code"))}]</font>') if annotated else (lambda o: "")
    return [f"{mark} {_words(o.get('label'))}{code(o)}" for o in item.kind.options(item, doc.lang)]


def _likert_answers(doc: _Doc, item: Any, annotated: bool) -> list[str]:
    kind, lang = item.kind, doc.lang
    labels = [l for l in kind.labels(item, lang)]
    scale = " | ".join(f"{n}" + (f" = {_words(l)}" if l else "") for n, l in enumerate(labels, start=1))
    return [_safe(doc.say("Skala: ", "Scale: ")) + scale] + [
        f"&bull; {_words(s.get('text'))}" for s in kind.statements(item, lang)]


def _semantic_answers(doc: _Doc, item: Any, annotated: bool) -> list[str]:
    return [f"{_words(p.get('left'))} &nbsp;1 &ndash; {item.config.get('points')}&nbsp; {_words(p.get('right'))}"
            for p in item.kind.pairs(item, doc.lang)]


def _rating_answers(doc: _Doc, item: Any, annotated: bool) -> list[str]:
    lo, hi = item.kind.bounds(item)
    t = item.t(doc.lang)
    return [f"{_words(t.get('left'))} &nbsp;{lo:g} &ndash; {hi:g}&nbsp; {_words(t.get('right'))}".strip()]


def _consent_answers(doc: _Doc, item: Any, annotated: bool) -> list[str]:
    own = item.t(doc.lang).get("body")  # a standard text is not stored: the one participants see (template_body)
    if not own and doc.public:  # it names the people responsible and their address, which stay with the survey
        return ["<i>" + _safe(doc.say("Standardtext der Einwilligung von Askurious, mit den Angaben der "
                                      "Verantwortlichen", "Standard consent text of Askurious, with the details "
                                      "of the people responsible")) + "</i>"]
    return [_rich(legal_flat(own or item.kind.template_body(item, doc.lang)))]  # folded sections written out


# what a type answers with, drawn here; every other type gives its questionnaire_lines (ItemType)
ANSWERS = {"single_choice": _choice_answers("( )"), "multiple_choice": _choice_answers("[ ]"),
           "federal_state": _choice_answers("( )"),
           "likert": _likert_answers, "semantic": _semantic_answers, "rating": _rating_answers,
           "text_input": lambda doc, item, annotated: ["_" * 45], "consent": _consent_answers}


def _answers(doc: _Doc, item: Any, annotated: bool = False) -> list[str]:
    """[markup line] of what a participant answers with, as on the page; annotated (part 2): with the codes the data
    hold."""
    kind, lang = item.kind, doc.lang
    draw = ANSWERS.get(item.type)
    if draw is not None:
        return draw(doc, item, annotated)
    lines = kind.questionnaire_lines(item, lang)
    if lines:
        return [_line(re.sub(r"^\s*-\s*", "", line), annotated) for line in lines if line.strip()]
    if kind.collects_answer:
        return ["<i>" + _safe(doc.say("Interaktives Element ({label}); online beantwortet.",
                                      "Interactive element ({label}); answered online.").format(label=_label(doc, item)))
                + "</i>"]
    return []


def _line(line: str, annotated: bool) -> str:
    """A line of the questionnaire file (Markdown) as markup: the `codes` in it are for those who read the data, so
    part 1 leaves them out and part 2 shows them in the colour of variables."""
    parts = re.split(r"`([^`]*)`", line)
    if not annotated:
        return _words(re.sub(r"\s{2,}", " ", "".join(parts[::2])).strip())
    return "".join(_words(part) if n % 2 == 0 else f'<font color="{colours()["variable"]}">{_safe(part)}</font>'
                   for n, part in enumerate(parts))


def _label(doc: _Doc, item: Any) -> str:
    from app.lang import Both

    label = item.kind.label
    if isinstance(label, Both):
        return label.en if doc.ui == "en" else label.de
    return str(label)


def _element(doc: _Doc, styles: Styles, item: Any, annotated: bool = False,
             picture_mm: float = PICTURE_MM) -> list[Any]:
    """[Paragraph] of one element as participants see it (annotated: with the codes of the answers); an image at most
    picture_mm wide."""

    t = item.t(doc.lang)
    number = doc.numbers.get(item.id)
    head = f"<b>{number}.</b> " if number else ""
    if item.id in doc.withheld:
        return [Paragraph(head + "<i>" + _safe(doc.say("Wortlaut nicht enthalten: keine allgemeine Freigabe zur "
                                                        "Veröffentlichung (siehe Quelle).",
                                                        "Wording not included: no general permission to publish (see "
                                                        "the source).")) + "</i>", styles["body"])]
    source = t.get("question") or t.get("body") if item.type != "consent" else t.get("question")
    question, wording = _words(source), _rich(source)
    if item.answer_mode == "required" and item.kind.collects_answer:
        question, wording = question + " *", wording + " *"
    out = [Paragraph(head + wording, styles["body"])] if (head or question) else []
    if item.type == "image":
        out += picture_flowables(doc, styles, item, picture_mm)
    out += [Paragraph(line, styles["answer"]) for line in _answers(doc, item, annotated)
            if not (item.type not in ANSWERS and line == question)]
    return out


# --- what part 2 adds -----------------------------------------------------------------------------------------


def _notes(doc: _Doc, item: Any) -> list[Note]:
    """[(colour key, text)] beside an element in part 2."""
    from app import constructs, export, item_condition, item_jump
    from app import rows as row_logic

    out: list[Note] = []
    if item.kind.collects_answer:
        columns = [c for c, _ in export._plain_columns(item)]
        shown = ", ".join(columns[:12]) + (" ..." if len(columns) > 12 else "")
        out.append(("variable", doc.say("Variable: ", "Variable: ") + (shown or item.code) + f" ({_label(doc, item)})"))
        mode = MODES.get(item.answer_mode)
        if mode and item.answer_mode != "optional":  # optional is the rule; the legend says so (E5)
            out.append(("check", doc.say("Antwort: ", "Answer: ") + doc.say(*mode)))
    cond = item_condition.text(item, doc.lang, doc.ui)
    if cond:
        out.append(("logic", doc.say("Nur gezeigt, wenn ", "Shown only if ") + plain(cond)))
    skipped = item_jump.skip_text(item, doc.lang, doc.ui)
    if skipped:
        out.append(("logic", doc.say("Übersprungen, wenn ", "Skipped if ") + plain(skipped)))
    out += [("logic", plain(rule)) for rule in item_jump.rule_texts(item, doc.lang, doc.ui)]
    if item.type == "likert":
        for s in item.kind.statements(item, doc.lang):
            if s.get("when"):
                out.append(("logic", f"{s.get('export_code')}: " + doc.say("Nur gezeigt, wenn ", "Shown only if ")
                            + plain(row_logic.text(item, s, doc.lang, doc.ui))))
        reverse = [s.get("export_code") for s in item.kind.statements(item, doc.lang) if s.get("reverse")]
        if reverse:
            out.append(("variable", doc.say("Umgepolt: ", "Reverse coded: ") + ", ".join(reverse)))
    if (item.config or {}).get("randomize"):
        out.append(("random", doc.say(*ROUND_ORDER.get(item.type, ("Reihenfolge zufällig", "Random order")))))
    if item.type == "image":
        out += _picture_notes(doc, item)
    validation = (item.config or {}).get("validation")
    if validation and validation != "none":
        name = CHECKS.get(validation)
        out.append(("check", doc.say("Prüfung der Eingabe: ", "Input check: ") + (doc.say(*name) if name else _cap(validation))))
    if (item.config or {}).get("dont_know"):
        out.append(("check", doc.say("Mit „weiß nicht“ (zählt als fehlend)", "With “don't know” (counts as missing)")))
    key = constructs.toolbox_key(item)
    if key:
        c = constructs.find(key)
        source = getattr(c, "citation", "") if c else ""
        instrument = (getattr(c, "name", "") if c else "") or key
        out.append(("source", doc.say("Instrument: ", "Instrument: ") + _cap(instrument)
                    + (f"; {source}" if source else "")))
    return out


# --- images ----------------------------------------------------------------------------------------------------


def picture_asset(item: Any) -> Any:
    """The approved image of an image element; of a loop, the first: the prompt says what differs per row."""
    approved = [a for a in item.assets if a.status == "approved"]
    return item.kind.asset_for(item) or (approved[0] if approved else None)


def _picture(doc: _Doc, item: Any) -> tuple[Any, ...]:
    """(JPEG bytes, width, height) of an image element, or (None, why it is not shown). Participants see approved images
    only, so nothing else stands here either; the public version shows an image only with the declared rights of the
    public archive (app/asset_rights.py). The same image gives the same bytes: no date or metadata in it."""
    from app import asset_rights, media

    asset = picture_asset(item)
    if asset is None:
        return None, doc.say("Bild noch nicht freigegeben", "Image not approved yet")
    if doc.public and not asset_rights.declared(doc.survey, asset):
        return None, doc.say("Bild nicht enthalten: keine Rechte für die öffentliche Archivierung erklärt.",
                             "Image not included: no rights declared for the public archive.")
    path = asset_rights.path(doc.survey, asset)
    if path in doc.pictures:
        return doc.pictures[path]
    found: tuple[Any, ...] = None, doc.say("Bilddatei fehlt", "Image file missing")
    try:
        with storage.open(path, "rb") as source:
            raw = source.read()
        with media.decoding(), media.open_image(raw, ["PNG", "JPEG", "GIF", "WEBP"]) as img:
            img.thumbnail((PICTURE_PX, PICTURE_PX))
            flat = img.convert("RGBA")
            sheet = media_sheet(flat)
            out = io.BytesIO()
            sheet.save(out, "JPEG", quality=82, optimize=True)
            found = out.getvalue(), sheet.width, sheet.height
    except Exception:  # noqa: BLE001 - a broken file leaves a note, not a failed export
        pass
    doc.pictures[path] = found
    return found


def media_sheet(rgba: Any) -> Any:
    """The image on white paper, without what the file carried besides its pixels."""
    from PIL import Image as PILImage

    sheet = PILImage.new("RGB", rgba.size, "#ffffff")
    sheet.paste(rgba, mask=rgba.getchannel("A"))
    return sheet


def picture_flowables(doc: _Doc, styles: Styles, item: Any, width_mm: float) -> list[Any]:
    """[flowable] of an image element: the picture, or a grey field that says why it is missing."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Spacer, Table, TableStyle

    found = _picture(doc, item)
    if found[0] is None:
        table = Table([[Paragraph(_safe(found[1]), styles["variable"])]], colWidths=[width_mm * mm], rowHeights=[22 * mm], hAlign="LEFT")
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), "#eeeeea"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        return [Spacer(1, 3), table]
    data, width, height = found
    return [Spacer(1, 3), Image(io.BytesIO(data), width=width_mm * mm, height=width_mm * mm * height / max(1, width), hAlign="LEFT")]


def picture_prompt(item: Any) -> str:
    """The prompt that made an AI image (the asset's: what went to the model, style included), or "" for an upload."""
    asset = picture_asset(item)
    if asset is not None and asset.source != "ai":
        return ""
    return (asset.prompt if asset is not None else "") or (item.config or {}).get("prompt", "")


def _picture_origin(doc: _Doc, item: Any) -> str:
    """One line on where an image comes from."""
    asset = picture_asset(item)
    if asset is None:
        return doc.say("Bild noch nicht erzeugt oder nicht freigegeben", "Image not generated or not approved yet")
    if asset.source != "ai":
        return doc.say("Hochgeladenes Bild", "Uploaded image")
    size = (item.config or {}).get("size")
    return doc.say("KI-erzeugtes Bild; Modell: {model}", "AI-generated image; model: {model}").format(
        model=asset.model or "-") + (doc.say("; Größe: {s}", "; size: {s}").format(s=size) if size else "") + (
        doc.say("; Stil: {s}", "; style: {s}").format(s=asset.style) if asset.style else "") + (
        doc.say("; erzeugt am {d}", "; generated on {d}").format(d=asset.created_at.date().isoformat()) if asset.created_at else "")


def _picture_notes(doc: _Doc, item: Any) -> list[Note]:
    """The notes beside an image: what it is, how it was made (in the public version too, Philipp 2026-11-04)."""
    out = [("variable", doc.say("Bild: ", "Image: ") + item.code), ("source", _picture_origin(doc, item))]
    prompt = picture_prompt(item)
    if prompt:
        out.append(("source", doc.say("Prompt: ", "Prompt: ") + prompt))
    alt = plain(item.t(doc.lang).get("alt") or "")
    if alt:
        out.append(("variable", doc.say("Alternativtext: ", "Alternative text: ") + alt))
    return out


def _flow_note(doc: _Doc, node: Node) -> Note | None:
    """(colour key, text) for a node of the flow that is no block, or None."""
    kind = node.get("t")
    if kind == "branch":
        return "logic", doc.say("Wenn ", "If ") + plain(flow.condition_text(doc.survey, node.get("cond") or {}, doc.ui)) + ":"
    if kind == "else":
        return "logic", doc.say("Sonst:", "Otherwise:")
    if kind == "rand":
        return "random", doc.say("Randomisierung „{name}“ ({code}): ", "Randomisation “{name}” ({code}): ").format(
            name=node.get("name") or node.get("code"), code=node.get("code")) + flow_figure.drawing(node, doc.say)
    if kind == "loop":
        return "random", doc.say("Schleife „{name}“: ", "Loop “{name}”: ").format(
            name=node.get("name") or node.get("code")) + flow_figure.loop_meta(node, doc.say)
    if kind == "end":
        return "check", doc.say("Ende ({what})", "End ({what})").format(what=_end_cases(doc, node) or "-")
    if kind == "quota":
        return "check", doc.say("Quotenberechnung", "Quota calculation")
    if kind == "split":
        return "logic", doc.say("Getrennter Abschnitt (eigener Datensatz)", "Separated section (own data set)")
    if kind == "ext":
        return "logic", doc.say("Externer Abschnitt „{name}“", "External section “{name}”").format(
            name=node.get("name") or node.get("code"))
    if kind == "ws":
        return "logic", doc.say("Web Service „{code}“", "Web service “{code}”").format(code=node.get("code"))
    return None


def _end_cases(doc: _Doc, node: Node) -> str:
    """The triggers of an end by their names (app/flow.py), each once and in their order: an end with a link per
    quota cell holds one trigger per cell, which reads as a count ("Teilquote voll (29 Zellen)")."""
    counts: dict[str, int] = {}
    for case in flow.cases(node):
        when = case.get("when") if case.get("when") in flow.END_TRIGGERS else "screenout"
        counts[when] = counts.get(when, 0) + (max(1, len(case.get("cells") or [])) if when == "cellfull" else 1)
    names: list[str] = []
    for when, n in counts.items():
        name = doc.say(flow.END_TRIGGERS[when][0], flow.END_TRIGGERS_EN[when])
        if when == "cellfull" and n > 1:
            name += doc.say(" ({n} Zellen)", " ({n} cells)").format(n=n)
        names.append(name)
    return ", ".join(names)


def _end(doc: _Doc, node: Node) -> tuple[str, bool]:
    """(the triggers of an end, everybody who reaches it leaves there): screen-out, exclusion and a "Quote voll" that
    names no quota hold for everybody (flow.case_holds)."""
    everybody = any(case.get("when") in ("screenout", "excluded") or (case.get("when") == "quotafull" and not case.get("quotas"))
                    for case in flow.cases(node))
    return _end_cases(doc, node), everybody


# --- the document ---------------------------------------------------------------------------------------------


def _ordered_blocks(survey: Any) -> list[tuple[Node, int]]:
    """[(node, depth)] of the flow in its order; blocks of the survey the flow does not name come last."""
    out: list[tuple[Node, int]]
    seen: set[Any]
    out, seen = [], set()
    for node, _, depth in flow.walk(flow.tree(survey)):
        out.append((node, depth))
        if node.get("t") == "block":
            seen.add(node.get("block"))
    out += [({"t": "block", "block": b.id}, 0) for b in survey.blocks if b.id not in seen]
    return out


def _one_path(survey: Any, choice: Choice | None = None) -> list[tuple[Node, int]]:
    """[(node, depth)] of the flow with the first k levels of every randomisation, or those of `choice` ({randomisation id:
    indices of its levels}): one path through the survey. Blocks the flow does not name come last, as in _ordered_blocks."""
    out: list[tuple[Node, int]]
    seen: set[Any]
    out, seen = [], set()

    def rec(node: Node, depth: int) -> None:
        children = node.get("children") or []
        if node.get("t") == "rand":
            picked = (choice or {}).get(node.get("id"), range(max(node.get("k", 1), 1)))
            children = [children[i] for i in picked if i < len(children)]
        for child in children:
            out.append((child, depth))
            if child.get("t") == "block":
                seen.add(child.get("block"))
            elif child.get("t") in flow.GROUPS:
                rec(child, depth + 1)

    rec(flow.tree(survey), 0)
    named = {n.get("block") for n, _, _ in flow.walk(flow.tree(survey)) if n.get("t") == "block"}
    return out + [({"t": "block", "block": b.id}, 0) for b in survey.blocks if b.id not in seen and b.id not in named]


def randomisations(survey: Any) -> list[Node]:
    """The randomisations of the flow in its order, each with at least two levels."""
    return [n for n in flow.walk_nodes(survey, "rand") if len(n.get("children") or []) > 1]


def combinations(node: Node) -> int:
    """How many assignments the randomisations under a node can give together: independent ones multiply, the levels of
    one are alternatives. Behind a condition a randomisation counts as if reached, so this is the number of
    assignments, not of paths a person can take (concept 5.1, settled here). It says as much as `assignments` yields,
    without listing them. k of n with levels that hold randomisations and very many subsets: an upper bound."""
    children = node.get("children") or []
    if node.get("t") != "rand":
        return math.prod(combinations(child) for child in children)
    if not children:
        return 1
    inner = [combinations(child) for child in children]
    k = min(max(node.get("k", 1), 1), len(children))
    if k == 1:
        return sum(inner)
    subsets = math.comb(len(children), k)
    if max(inner) == 1 or subsets > 10_000:
        return subsets * max(inner) ** k
    return sum(math.prod(subset) for subset in itertools.combinations(inner, k))


def assignments(node: Node) -> Iterator[dict[Any, tuple[int, ...]]]:
    """Every {randomisation id: indices of its drawn levels} under a node. Call it only for a survey `variants_of` has
    found small enough. Order within a level set does not count: "shuffle" gives no new variant."""
    children = node.get("children") or []

    def together(nodes: Sequence[Node]) -> Iterator[dict[Any, tuple[int, ...]]]:
        for parts in itertools.product(*[list(assignments(child)) for child in nodes]):
            yield {key: value for part in parts for key, value in part.items()}

    if node.get("t") != "rand":
        yield from together(children)
        return
    k = min(max(node.get("k", 1), 1), len(children))
    for picked in itertools.combinations(range(len(children)), k):
        for rest in together([children[i] for i in picked]):
            yield {node.get("id"): picked, **rest}


def variants_of(survey: Any) -> int:
    """How many variants of the questionnaire its randomisations give."""
    return combinations(flow.tree(survey))


def _number(doc: _Doc, order: Order, blocks: Mapping[Any, Any]) -> None:
    n = 0
    for node, _ in order:
        block = blocks.get(node.get("block")) if node.get("t") == "block" else None
        for item in (block.items if block else []):
            if item.kind.collects_answer and not item.kind.frame and item.id not in doc.numbers:
                n += 1
                doc.numbers[item.id] = n


def _part(doc: _Doc, styles: Styles, order: Order, blocks: Mapping[Any, Any], annotated: bool) -> list[Any]:
    """The flowables of part 1 or part 2. In part 2 what a condition, a randomisation or a loop holds is indented
    under its note (INDENT per level), so a reader sees which blocks it rules."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Indenter

    out: list[Any]
    out, width = [], 174 * mm
    last_block = max((n for n, (node, _) in enumerate(order) if node.get("t") == "block"), default=-1)
    for n, (node, depth) in enumerate(order):
        indent = INDENT * depth * mm if annotated else 0
        shown = _node(doc, styles, node, n > last_block, blocks, annotated, width - indent)
        level = doc.levels.get(node.get("block")) if node.get("t") == "block" else None
        if shown and level:  # the condition in words above the block, in part 1 too: it is not what everyone saw
            tag = Paragraph(f"<b>{_safe(doc.say('Versuchsbedingung ', 'Experimental condition ') + level_tag(doc, *level))}</b>",
                            ParagraphStyle("tag", parent=styles["small"], textColor=level_colour(level[1]), spaceBefore=6))
            tag.keepWithNext = True
            shown = [tag] + shown
        if shown and indent:
            shown = [Indenter(left=indent)] + shown + [Indenter(left=-indent)]
        out += shown
    return out


def _node(doc: _Doc, styles: Styles, node: Node, after_last_block: bool, blocks: Mapping[Any, Any], annotated: bool,
          width: float) -> list[Any]:
    """[flowable] of one node of the flow: a block with its elements, or (part 2) the note of any other node."""
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, KeepTogether, Spacer, TableStyle

    out: list[Any] = []
    if node.get("t") != "block":
        if after_last_block and node.get("t") == "split":
            return out  # a separated section with no block behind it shows nothing
        note = _flow_note(doc, node) if annotated else None
        if note:
            if node.get("t") == "rand":  # what follows is indented, which keepWithNext does not reach
                out.append(CondPageBreak(80 * mm))
            out.append(Paragraph(f"<b>{_safe(note[1])}</b>", styles[note[0]]))
            out[-1].keepWithNext = True  # a note never stands alone at the foot of a page
        return out
    block = blocks.get(node.get("block"))
    if block is None or not any(item.type != "page_break" for item in block.items):
        return out  # an empty block shows nothing, as in the drawing (E9)
    if annotated:  # where the block's box in "Ablauf auf einen Blick" links to
        out.append(flow_figure.Anchor(block.id, plain(block.title(doc.lang)) or doc.say("Block", "Block")))
    title = block.title(doc.lang)
    if title and (annotated or block.show_title):
        out.append(Paragraph(_words(title), styles["h2"]))
    if annotated and block.randomize_items:
        out.append(Paragraph(_safe(doc.say("Elemente je Seite in zufälliger Reihenfolge",
                                           "Elements in random order within each page")), styles["random"]))
    pages = block.pages()
    for p_no, page in enumerate(pages, start=1):
        if annotated and len(pages) > 1:  # a block of one page needs no page number
            out.append(Paragraph(_safe(doc.say("Seite {n}", "Page {n}").format(n=p_no)), styles["variable"]))
        for item in page:
            if item.type == "page_break" or (not annotated and item.type == "calc"):  # computed, never shown
                continue
            # in part 2 an image shares the line with its notes (the bar and the padding of the column take the rest)
            picture_mm = min(PICTURE_MM, (width - 64 * mm) / mm - 6) if annotated else PICTURE_MM
            shown = _element(doc, styles, item, annotated, picture_mm)
            if not shown:
                continue
            if annotated:
                notes = [Paragraph(_safe(text), styles[key]) for key, text in _notes(doc, item)]
                level = doc.levels.get(block.id)
                bar = [("LINEBEFORE", (0, 0), (0, 0), 2.5, level_colour(level[1]))] if level else []
                table = page_table([[shown, notes or ""]], colWidths=[width - 64 * mm, 64 * mm], hAlign="LEFT")
                table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                           *([("LINEBEFORE", (1, 0), (1, 0), 0.5, tokens()["--border-strong"])] if notes else []),
                                           *bar, ("LEFTPADDING", (0, 0), (0, 0), 7 if level else 0), ("LEFTPADDING", (1, 0), (1, 0), 6),
                                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
                out.append(table)
            else:
                out.append(KeepTogether(shown + [Spacer(1, 4)]))
    return out


def _legend(doc: _Doc, styles: Styles) -> Any:
    """The legend of part 2: a drawn square in each note colour and what it marks."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Table, TableStyle

    rows: tuple[tuple[str, str], ...]
    rows = (("logic", doc.say("Anzeigelogik und Bedingungen", "Display logic and conditions")),
            ("random", doc.say("Zufallsreihenfolgen, Randomisierungen, Schleifen", "Random orders, randomisations, loops")),
            ("check", doc.say("Pflicht und „Erinnern, wenn leer“, Prüfungen, Enden; ohne Angabe ist eine Antwort freiwillig",
                              "Required and “Remind if empty”, checks, ends; without a note an answer is optional")),
            ("variable", doc.say("Variablennamen und Seiten", "Variable names and pages")),
            ("source", doc.say("Instrumente und Quellen", "Instruments and sources")))
    if doc.levels:
        rows += (("level", doc.say("Versuchsbedingungen: Buchstabe und Farbe je Stufe einer Randomisierung (A, B, C ...)",
                                   "Experimental conditions: a letter and a colour per level of a randomisation (A, B, C ...)")),)
    table = Table([[_swatch(colours().get(key, level_colour(0))), Paragraph(_safe(text), styles.get(key, styles["small"]))]
                   for key, text in rows],
                  colWidths=[5 * mm, 120 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return table


def build(survey: Any, ui: str | None = None, public: bool = False, compare: str | None = None) -> bytes:
    """The PDF as bytes. ui: the language of the frame ("de"/"en"; None: the page's, German
    outside a request); public: for a deposit, without the wording of instruments that may not be passed on
    (export.withheld); compare: how part 3 shows the differences between conditions (study_conditions.MODES; None: study_conditions.DEFAULT, for
    what nobody chooses a view for)."""
    return _render(survey, ui, public, compare)


def variant_name(survey: Any, choice: Choice, number: int, total: int) -> str:
    """variante-03-von-09_cond1-B_cond2-A.pdf: the file says which conditions it shows."""
    width = len(str(total))
    parts = [f"{node.get('code')}-" + "".join(level_letter(i) for i in choice[node["id"]])
             for node in randomisations(survey) if node.get("id") in choice]
    return f"variante-{number:0{width}d}-von-{total}_" + "_".join(parts) + ".pdf"


def variants_zip(survey: Any, ui: str | None = None, compare: str | None = None) -> bytes:
    """The ZIP of the material: the PDF of `build` and one PDF per variant, which holds what a person in that variant
    saw and nothing else. An image is encoded once for all of them. The same questionnaire gives the same bytes (fixed dates in the ZIP)."""
    main = _render(survey, ui, False, compare)
    found = list(assignments(flow.tree(survey)))
    pictures: dict[str, tuple[Any, ...]] = {}
    out = io.BytesIO()

    def add(z: zipfile.ZipFile, name: str, body: bytes) -> None:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, body)

    with zipfile.ZipFile(out, "w") as z:
        add(z, NAME, main)
        for number, choice in enumerate(found, start=1):
            one = _render(survey, ui, False, None, (choice, number, len(found)), pictures)
            add(z, variant_name(survey, choice, number, len(found)), one)
    return out.getvalue()


def _render(survey: Any, ui: str | None, public: bool, compare: str | None,
            variant: tuple[Choice, int, int] | None = None,
            pictures: dict[str, tuple[Any, ...]] | None = None) -> bytes:
    """variant: (choice, its number, how many), for a PDF of that one variant only; pictures: encoded images to share."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Spacer

    from app import brand
    from app.items.base import reader

    doc = _Doc(survey, reader(ui), public)
    if pictures is not None:
        doc.pictures = pictures
    styles = _styles(doc.accent)
    blocks = {b.id: b for b in survey.blocks}
    order = _one_path(survey, variant[0]) if variant else _ordered_blocks(survey)
    _number(doc, order, blocks)
    rands = randomisations(survey)
    plain_title = plain(survey.title_in(doc.lang) if hasattr(survey, "title_in") else survey.title)
    title = _safe(plain_title)
    version, maker = survey.qversion or 1, brand.name()
    story: list[Any] = []
    if doc.logo:  # the survey's logo, as on its pages: never altered, only scaled
        path, w, h, position = doc.logo
        story += [Image(path, width=w * mm, height=h * mm,
                        hAlign={"center": "CENTER", "right": "RIGHT"}.get(position, "LEFT")), Spacer(1, 5 * mm)]
    story += [Paragraph(title, styles["title"]),
              Paragraph(_safe(doc.say("Befragungsmaterial, Fragebogen-Fassung {v}; Sprache des Fragebogens: {lang}",
                                      "Survey material, questionnaire version {v}; language of the questionnaire: {lang}")
                              .format(v=version, lang=doc.lang)), styles["subtitle"]),
              Spacer(1, 6)]
    if variant:
        story += _variant_story(doc, styles, variant, rands, order, blocks)
    else:
        story += _full_story(doc, styles, survey, rands, order, blocks, compare)
    return _finish(doc, story, plain_title, version, maker)


def _variant_story(doc: _Doc, styles: Styles, variant: tuple[Choice, int, int], rands: Sequence[Node], order: Order,
                   blocks: Mapping[Any, Any]) -> list[Any]:
    """The flowables of a PDF of one variant: which it is, and the questionnaire as that person saw it."""
    from reportlab.platypus import Spacer

    from app import study_conditions

    choice, number, total = variant
    heading = doc.say("Teil 1: Fragebogen ({i}. von {n} Varianten)", "Part 1: Questionnaire (variant {i} of {n})").format(i=number, n=total)
    return ([Paragraph(_safe(heading), styles["h1"])] + study_conditions.variant_note(doc, styles, rands, choice)
            + [_figure(doc, choice), Spacer(1, 6)] + _part(doc, styles, order, blocks, annotated=False))


def _full_story(doc: _Doc, styles: Styles, survey: Any, rands: Sequence[Node], order: Order,
                blocks: Mapping[Any, Any], compare: str | None) -> list[Any]:
    """The flowables of the whole material: the three parts."""
    from reportlab.platypus import PageBreak, Spacer

    from app import study_conditions

    story: list[Any]
    words = doc.say("Teil 1 zeigt den Fragebogen, wie Teilnehmende ihn sehen (Pflichtfragen mit *). "
                    "Teil 2 zeigt ihn mit farbigen Anmerkungen neben jedem Element.",
                    "Part 1 shows the questionnaire as participants see it (required questions with *). "
                    "Part 2 shows it with coloured notes beside each element.")
    if rands:
        words += " " + doc.say("Teil 3 zeigt alle Versuchsbedingungen und wie sie sich unterscheiden.",
                               "Part 3 shows all experimental conditions and how they differ.")
    story = [Paragraph(_safe(words), styles["body"])]
    rules = _quality(doc)
    if rules:
        story += [Spacer(1, 4), Paragraph(_safe(rules), styles["check"])]
    story += _overview(doc, styles, survey, rands)
    variant = doc.say(" (1. von {n} Varianten)", " (1st of {n} variants)").format(n=variants_of(survey)) if rands else ""
    story += [Spacer(1, 8), _part_mark(doc, 1, doc.say("Teil 1: Fragebogen", "Part 1: Questionnaire")),
              Paragraph(_safe(doc.say("Teil 1: Fragebogen", "Part 1: Questionnaire") + variant), styles["h1"])]
    if rands:
        story += study_conditions.path_note(doc, styles, rands)
    story += _part(doc, styles, _one_path(survey) if rands else order, blocks, annotated=False)
    story += [PageBreak(), _part_mark(doc, 2, doc.say("Teil 2: Fragebogen mit Anmerkungen", "Part 2: Questionnaire with notes")),
              Paragraph(_safe(doc.say("Teil 2: Fragebogen mit Anmerkungen",
                                                   "Part 2: Questionnaire with notes")), styles["h1"]),
              Paragraph(_safe(doc.say("Die Farben der Anmerkungen:", "The colours of the notes:")), styles["body"]),
              Spacer(1, 3), _legend(doc, styles), Spacer(1, 8)]  # the legend where its colours are used (E7)
    story += _part(doc, styles, order, blocks, annotated=True)
    if rands:
        third = doc.say("Teil 3: Alle Versuchsbedingungen", "Part 3: All experimental conditions")
        story += [PageBreak(), _part_mark(doc, 3, third), Paragraph(_safe(third), styles["h1"])]
        story += study_conditions.part(doc, styles, rands, blocks, compare)
    return story


def _part_mark(doc: _Doc, number: int, title: str) -> Any:
    """The bookmark of a part in the PDF's side bar (E6)."""
    return flow_figure.Anchor(key=f"part-{number}", title=title, level=0)


def _figure(doc: _Doc, choice: Choice | None = None) -> Any:
    """The flow as a drawing (app/flow_figure.py): with links to part 2 in the whole material, the levels of `choice`
    in colour and the others grey in the PDF of one variant."""
    from reportlab.lib.units import mm

    pdf_fonts.register()
    words = flow_figure.Words(doc.say, doc.numbers, lambda item: any(key == "logic" for key, _ in _notes(doc, item)),
                              lambda block: plain(block.title(doc.lang)),
                              lambda cond: plain(flow.condition_text(doc.survey, cond, doc.ui)),
                              lambda node: _end(doc, node), lambda node, i: level_name(doc.survey, node, i))
    tree = flow_figure.outline(flow.tree(doc.survey), doc.survey.blocks, words)
    palette = {**colours(), "ink": tokens()["--fg"], "muted": tokens()["--muted"]}
    look = flow_figure.Look(palette, LEVEL_COLOURS, doc.say, chosen=choice, links=choice is None)
    return flow_figure.Figure.of(tree, look, 174 * mm - 2 * PAD, FIGURE_MM * mm)


def _overview(doc: _Doc, styles: Styles, survey: Any, rands: Sequence[Node]) -> list[Any]:
    """The section "Ablauf auf einen Blick" before part 1 (E1): what the drawing shows, the drawing, and with two or
    more randomisations the table of their variants (E4)."""
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, Spacer

    words = doc.say("Jeder Kasten ist ein Block mit seinen Seiten, Elementen und den Nummern der Fragen in Teil 1 und 2; "
                    "ein Klick darauf führt zum Block in Teil 2. Sechsecke sind Bedingungen, gestrichelte Rahmen Schleifen, "
                    "runde Marken Enden.",
                    "Each box is a block with its pages, elements and the numbers of the questions in parts 1 and 2; a "
                    "click on it leads to the block in part 2. Hexagons are conditions, dashed frames loops, round marks ends.")
    if rands:
        words += " " + doc.say("Farbige Spalten sind die Stufen einer Randomisierung, mit Buchstaben wie in Teil 3.",
                               "Coloured columns are the levels of a randomisation, with letters as in part 3.")
    head = Paragraph(_safe(doc.say("Ablauf auf einen Blick", "The flow at a glance")), styles["h1"])
    head.keepWithNext = True
    out: list[Any] = [CondPageBreak(60 * mm), Spacer(1, 6), _part_mark(doc, 0, doc.say("Ablauf auf einen Blick", "The flow at a glance")),
                      head, Paragraph(_safe(words), styles["small"]),
                      Spacer(1, 6), _figure(doc)]
    if len(rands) > 1:
        out += _variants_table(doc, styles, survey, rands)
    return out


def _variants_table(doc: _Doc, styles: Styles, survey: Any, rands: Sequence[Node]) -> list[Any]:
    """The variants of two or more randomisations with their shares, numbered as the PDFs of the ZIP: a cross of the
    levels where the two randomisations are independent, else one row per variant (E4)."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Spacer, Table, TableStyle

    total = variants_of(survey)
    head = Paragraph(_safe(doc.say("Varianten der Randomisierungen", "Variants of the randomisations")), styles["h2"])
    if total > VARIANTS_TABLE:
        return [head, Paragraph(_safe(doc.say("Die {n} Randomisierungen ergeben zusammen {v} Varianten.",
                                              "Together the {n} randomisations give {v} variants.").format(n=len(rands), v=total)),
                                styles["small"])]
    found = list(assignments(flow.tree(survey)))

    def cell(text: str, colour: str | None = None, bold: bool = False) -> Any:
        style = styles["cell"] if not colour else _coloured(styles["cell"], colour)
        return Paragraph(("<b>%s</b>" if bold else "%s") % _safe(text), style)

    def levels(node: Node, picked: Iterable[int]) -> str:
        return ", ".join(f"{level_letter(i)} {level_name(survey, node, i)}" for i in picked)

    def one(number: int) -> str:
        return doc.say("Variante {n} · {s}", "Variant {n} · {s}").format(
            n=number, s=_fraction(flow_figure.share(rands, found[number - 1])))

    cross = flow_figure.grid(rands, found)
    if cross:
        first, second = rands
        rows = [[cell(f"{first.get('code')} × {second.get('code')}")]
                + [cell(levels(second, [j]), level_colour(j), True) for j in range(len(cross[0]))]]
        rows += [[cell(levels(first, [i]), level_colour(i), True)] + [cell(one(n)) for n in row]
                 for i, row in enumerate(cross)]
        widths = [44 * mm] + [min(40 * mm, 128 * mm / len(cross[0]))] * len(cross[0])
    else:
        rows = [[cell(doc.say("Variante", "Variant"), bold=True)] + [cell(str(n.get("code")), bold=True) for n in rands]
                + [cell(doc.say("Anteil", "Share"), bold=True)]]
        rows += [[cell(str(number))] + [cell(levels(n, choice[n["id"]]) if n.get("id") in choice else "–") for n in rands]
                 + [cell(_fraction(flow_figure.share(rands, choice)))] for number, choice in enumerate(found, start=1)]
        widths = [22 * mm] + [min(52 * mm, 130 * mm / len(rands))] * len(rands) + [20 * mm]  # E14: "Variante" in one line
    table = Table(rows, colWidths=widths, hAlign="LEFT", repeatRows=1)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, tokens()["--border-strong"]),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    words = doc.say("Die Nummern sind die der PDFs je Variante (ZIP); der Anteil ist der geplante Anteil der Teilnahmen.",
                    "The numbers are those of the PDFs per variant (ZIP); the share is the planned share of participations.")
    return [head, Paragraph(_safe(words), styles["small"]), Spacer(1, 4), table]


def _coloured(parent: Any, colour: str) -> Any:
    """A paragraph style in another colour."""
    from reportlab.lib.styles import ParagraphStyle

    return ParagraphStyle(f"{parent.name}-{colour}", parent=parent, textColor=colour)


def _fraction(share: Any) -> str:
    return f"{share.numerator}/{share.denominator}"


def _finish(doc: _Doc, story: list[Any], plain_title: str, version: Any, maker: Any) -> bytes:
    """The PDF of a story, with the head and foot of every page."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate

    muted = tokens()["--muted"]
    width, height = A4

    def frame(canvas: Any, _doc: Any) -> None:
        """A thin line in the accent at the head of every page; at the foot title and version, the name of the tool
        in the serif of its mark, and the page number."""
        canvas.saveState()
        canvas.setStrokeColor(doc.accent)
        canvas.setLineWidth(0.8)
        left, right = 18 * mm + PAD, width - 18 * mm - PAD  # flush with the text (the frame's padding)
        canvas.line(left, height - 13 * mm, right, height - 13 * mm)
        canvas.setFont(pdf_fonts.REGULAR, 7.5)
        canvas.setFillColor(muted)
        pdf_fonts.draw(canvas, left, 10 * mm, _plain_footer(plain_title, version, doc), 7.5)
        number = str(canvas.getPageNumber())
        canvas.drawRightString(right, 10 * mm, number)
        pdf_fonts.draw(canvas, right - canvas.stringWidth(number, pdf_fonts.REGULAR, 7.5) - 4 * mm, 10 * mm, str(maker),
                       8, "Times-Bold", anchor="end")
        canvas.restoreState()

    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=20 * mm,
                      bottomMargin=18 * mm, title=plain_title, author=maker, invariant=1).build(
        story, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()


def _plain_footer(title: Any, version: Any, doc: _Doc) -> str:
    code = doc.survey.code or doc.survey.id  # the survey's code, as in its address
    return (f"{str(title or '')[:90]} ({code}) | " + doc.say("Fassung {v}", "version {v}").format(v=version)
            + f" | Format {FORMAT}")


def _quality(doc: _Doc) -> str:
    """The speeder rule of the survey in one sentence (app/export.rule_text), as the codebook names it."""
    from app import export

    return doc.say("Schnellantworter (Speeder): ", "Speeders: ") + _cap(export.rule_text(doc.survey, doc.ui))
