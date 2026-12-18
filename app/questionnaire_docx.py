"""The questionnaire for paper as a Word document (.docx), in the survey's default language, as participants see
it. Only what is on the pages: block titles where they are shown, questions, answers to tick, required questions
marked with *; no variable names, sources or notes. A block in a loop is printed once per table row, with the row's
values filled in. The version with codebook was dropped on 2026-11-05: the survey material (app/study_material.py)
documents the questionnaire with variable names, conditions and sources.

Answers to tick: ○ one, ☐ several; Likert statements and semantic differentials as tables. Item types without a
layout of their own list what questionnaire_md would list for them. Built with python-docx; nothing of the
participants' answers is in it.

The questions, answers and what participants read on paper stay in the survey's default language; the red box of
elements not on paper is in the language of the person who downloads (`ui`, app.lang.current(); German outside a request; concept "Mehrsprachige Oberfläche", E8)."""
import io
import re
from collections.abc import Iterable, Mapping
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app import storage
from app.items.base import PLACEHOLDER, dont_know, legal_flat, plain

# Characters XML cannot hold. A manual line break pasted from Word arrives as \x0b, a text from a PDF may bring
# \x0c or others; they are kept in the questionnaire, and python-docx refuses a whole document over one of them
# ("All strings must be XML compatible"). Every text of a document passes CT_R.add_t (docx/oxml/text/run.py,
# python-docx 1.2), whatever it was added with (run, paragraph, heading, table cell): they are dropped there.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _only_xml() -> None:
    from docx.oxml.text.run import CT_R

    add_t = CT_R.add_t
    if getattr(add_t, "only_xml", False):
        return

    def clean_add_t(self: Any, text: str) -> Any:
        return add_t(self, _NOT_XML.sub("", text))

    clean_add_t.only_xml = True  # type: ignore[attr-defined]  # the mark that the patch is in
    CT_R.add_t = clean_add_t  # type: ignore[method-assign]  # every text of a document passes here


_only_xml()

GREY = RGBColor(0x66, 0x66, 0x5F)
VERSIONS = ("print",)
DATE_FORMS = {"year": "____", "month": "__ / ____", "date": "__.__.____", "time": "__:__", "datetime": "__.__.____  __:__"}
WIDTH = 17.0  # cm between the margins


class Ctx:
    picture_bytes: int  # set by _picture once an image is in the document
    picture_paths: set[str]

    def __init__(self, doc: Any, lang: str, version: str, variables: Mapping[str, Any] | None = None,
                 ui: str = "de") -> None:
        self.doc, self.lang, self.version, self.variables = doc, lang, version, variables or {}
        self.ui = ui  # the language of the frame texts: the downloader's (German or English)

    def say(self, de: str, en: str, **values: Any) -> str:
        """A frame text in the downloader's language, with its values filled in."""
        text = en if self.ui == "en" else de
        return text.format(**values) if values else text

    def kind_label(self, kind: Any) -> str:
        """The element type's name in the downloader's language (ItemType.label is a Both, which reads the page
        language; `ui` may be given explicitly)."""
        from app.lang import Both

        for cls in type(kind).__mro__:
            found = cls.__dict__.get("label")
            if isinstance(found, Both):
                return found.en if self.ui == "en" else found.de
            if found is not None:
                return str(found)
        return str(kind.label)

    def fill(self, value: Any) -> str:
        """The text with the loop row's values put in for {{name}}; an answer to an earlier question (piping) is its
        text for an empty answer ({{code|text}}), or a gap."""
        value = str(value or "")

        def sub(m: re.Match[str]) -> str:
            if m.group(1) in self.variables:
                return str(self.variables[m.group(1)])
            return m.group(2).strip() if m.group(2) is not None else "________"

        return PLACEHOLDER.sub(sub, value)

    def text(self, value: Any) -> str:
        return plain(self.fill(value))


# --- layout helpers ---------------------------------------------------------------------------


def _small(paragraph: Any, text: str, mono: bool = False) -> Any:
    run = paragraph.add_run(text)
    run.font.size, run.font.color.rgb = Pt(8.5), GREY
    if mono:
        run.font.name = "Courier New"
    return run


def _note(doc: Any, text: str) -> Any:
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.italic, run.font.color.rgb, run.font.size = True, GREY, Pt(9)
    return p


def _grid(table: Any) -> None:
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER


def _matrix(table: Any) -> list[Any]:
    """The cells of a table as rows of cells, read once: python-docx's table.cell(r, c) builds the list of all cells
    on every call, which made a large grid quadratic (performance audit 2026-10-09b, P3). The tables here have no
    merged cells, so tc[r][c] is the same cell as table.cell(r, c)."""
    return [row.cells for row in table.rows]


def _widths(table: Any, widths: Iterable[float]) -> None:
    """Fixed column widths in cm (Word and LibreOffice ignore cell widths alone)."""
    table.autofit = False  # writes <w:tblLayout w:type="fixed"/> in its proper place
    total = table._tbl.tblPr.find(qn("w:tblW"))
    total.set(qn("w:type"), "dxa")
    total.set(qn("w:w"), str(int(Cm(sum(widths)) / 635)))
    for col, width in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths, strict=True):
        col.set(qn("w:w"), str(int(Cm(width) / 635)))
    for row in table.rows:
        for cell, width in zip(row.cells, widths, strict=True):
            cell.width = Cm(width)


def _shade(cell: Any, fill: str = "EEF2F8") -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shading)


def _center(cell: Any, text: str, size: float = 10) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(text).font.size = Pt(size)


def _runs(paragraph: Any, text: str) -> None:
    """One line of text with its **bold** parts bold; other formatting marks dropped."""
    for n, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            paragraph.add_run(plain(part)).bold = n % 2 == 1


def _paragraphs(ctx: Ctx, text: Any) -> None:
    """A longer text (consent, info) paragraph by paragraph, with list items ("- ") as bullets."""
    text = ctx.fill(text)
    for para in (text or "").replace("\r\n", "\n").split("\n\n"):
        lines = [line.strip() for line in para.split("\n") if line.strip()]
        if not lines:
            continue
        p = ctx.doc.add_paragraph()
        for n, line in enumerate(lines):
            if n:
                p.add_run().add_break()
            _runs(p, "• " + line[2:] if line.startswith("- ") else line)


# --- items ------------------------------------------------------------------------------------


def _question(ctx: Ctx, item: Any) -> dict[str, Any]:
    t = item.t(ctx.lang)
    p = ctx.doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(10), True
    text = ctx.text((t.get("question") or "").strip())
    if text:
        p.add_run(text).bold = True
    if item.answer_mode == "required":
        p.add_run(" *").bold = True
    return t


def _dk_label(lang: str) -> str:
    """The words of the "weiß nicht" answer as participants see them (templates/items/_dont_know.html)."""
    return "weiß nicht" if lang in ("de", "de-du") else "don't know"


def _choice(ctx: Ctx, item: Any) -> None:
    kind = item.kind
    mark = "☐" if item.type == "multiple_choice" else "○"
    for o in kind.options(item, ctx.lang):
        p = ctx.doc.add_paragraph()
        p.paragraph_format.left_indent, p.paragraph_format.space_after = Cm(0.6), Pt(0)
        p.add_run(f"{mark}  {ctx.text(o['label'])}")
        if o.get("text"):
            p.add_run("  ____________________")


def _likert(ctx: Ctx, item: Any) -> None:
    kind = item.kind
    labels = [ctx.text(l) for l in kind.labels(item, ctx.lang)]
    statements = kind.statements(item, ctx.lang)
    dk = dont_know(item)  # "weiß nicht": one more column after the scale, not shaded like it (V41)
    table = ctx.doc.add_table(rows=1 + len(statements), cols=1 + len(labels) + dk)
    _grid(table)
    tc = _matrix(table)
    first = 7.0 if len(labels) + dk <= 7 else 5.5
    _widths(table, [first] + [(WIDTH - first) / max(1, len(labels) + dk)] * (len(labels) + dk))
    for n, label in enumerate(labels, start=1):
        _center(tc[0][n], label, size=8)  # empty in the middle of a scale labelled at the ends only
        _shade(tc[0][n])
    if dk:
        _center(tc[0][len(labels) + 1], _dk_label(ctx.lang), size=8)
    _shade(tc[0][0])
    for r, s in enumerate(statements, start=1):
        cell = tc[r][0]
        cell.text = ""
        cell.paragraphs[0].add_run(ctx.text(s["text"]))
        if s.get("when"):
            from app import rows

            _small(cell.paragraphs[0], ("  nur wenn " if ctx.lang in ("de", "de-du") else "  only if ") + rows.text(item, s, ctx.lang, "de" if ctx.lang in ("de", "de-du") else "en"))
        for n in range(1, len(labels) + 1 + dk):
            _center(tc[r][n], "○")


def _side_by_side(ctx: Ctx, item: Any) -> None:
    """A table: the rows down the side, one column per question; its answers named in the head (concept side-by-side)."""
    kind = item.kind
    cols, statements = kind.columns(item), kind.statements(item, ctx.lang)
    table = ctx.doc.add_table(rows=1 + len(statements), cols=1 + len(cols))
    _grid(table)
    tc = _matrix(table)
    first = 4.5
    _widths(table, [first] + [(WIDTH - first) / max(1, len(cols))] * len(cols))
    _shade(tc[0][0])
    for n, col in enumerate(cols, start=1):
        head = tc[0][n]
        head.text = ""
        head.paragraphs[0].add_run(ctx.text(kind.title(item, col, ctx.lang))).bold = True
        if col["kind"] in ("single", "multi", "dropdown"):
            labels = [ctx.text(l) or str(k) for k, l in enumerate(kind.labels(item, col, ctx.lang), start=1)]
            if col.get("dont_know"):
                labels.append(_dk_label(ctx.lang))
            head.add_paragraph()
            _small(head.paragraphs[-1], " / ".join(labels))
        _shade(head)
    for r, s in enumerate(statements, start=1):
        cell = tc[r][0]
        cell.text = ""
        cell.paragraphs[0].add_run(ctx.text(s["text"]))
        for n, col in enumerate(cols, start=1):
            points = (col.get("points") or 2) + (1 if col.get("dont_know") else 0)
            mark = {"single": "○ " * points, "multi": "☐ " * points, "dropdown": "▾ ________",
                    "number": "______ " + (kind.unit(item, col, ctx.lang) or ""), "text": "____________"}[col["kind"]]
            _center(tc[r][n], mark.strip())


def _semantic(ctx: Ctx, item: Any) -> None:
    kind = item.kind
    points, pairs = item.config["points"], kind.pairs(item, ctx.lang)
    table = ctx.doc.add_table(rows=len(pairs), cols=points + 2)
    _grid(table)
    tc = _matrix(table)
    _widths(table, [4.0] + [(WIDTH - 9.0) / points] * points + [5.0])
    for r, pair in enumerate(pairs):
        left = tc[r][0]
        left.text = ""
        left.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        left.paragraphs[0].add_run(ctx.text(pair["left"]))
        for n in range(points):
            _center(tc[r][n + 1], "○")
        right = tc[r][points + 1]
        right.text = ""
        right.paragraphs[0].add_run(ctx.text(pair["right"]))
        if pair.get("when"):
            from app import rows

            _small(right.paragraphs[0], ("  nur wenn " if ctx.lang in ("de", "de-du") else "  only if ") + rows.text(item, pair, ctx.lang, "de" if ctx.lang in ("de", "de-du") else "en"))


def _picture(ctx: Ctx, item: Any, variables: Mapping[str, Any] | None = None) -> bool:
    """The approved image of an image item (for a loop row: the one for its values) at most 14 cm wide; Word takes
    PNG, JPEG and GIF, anything else (WebP) is converted. Returns False if there is none."""

    from app import image_rights, media, transfer

    asset = item.kind.asset_for(item, variables)
    path = storage.media(item.block.survey.uid, asset.filename) if asset else ""
    if not asset or not storage.isfile(path):
        return False
    try:
        seen: set[str] = getattr(ctx, "picture_paths", set())
        remaining = transfer.export_limit() - (0 if path in seen else getattr(ctx, "picture_bytes", 0))
        if remaining <= 0:
            raise transfer.ExportTooLarge(ctx.say("Die Bilder sind für den Word-Export zu groß. Bitte den Fragebogen als ZIP exportieren.",
                                                 "The images are too large for Word export. Please export the questionnaire as ZIP."))
        with storage.open(path, "rb") as source:
            raw = source.read(remaining + 1)
        if len(raw) > remaining:
            raise transfer.ExportTooLarge(ctx.say("Die Bilder sind für den Word-Export zu groß. Bitte den Fragebogen als ZIP exportieren.",
                                                 "The images are too large for Word export. Please export the questionnaire as ZIP."))
        with media.decoding(), media.open_image(raw, ["PNG", "JPEG", "GIF", "WEBP"]) as img:
            width_px = img.width
            data = io.BytesIO()
            if img.format in ("PNG", "JPEG", "GIF"):
                data.write(raw)
            else:
                rights = image_rights.read(img)
                img.thumbnail((1600, 1600))  # Word displays at most 14 cm; keep raster conversion bounded
                converted = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
                converted.info.clear()
                converted.save(data, "PNG", **image_rights.save_options(rights, "PNG"))
        if data.tell() > remaining:
            raise transfer.ExportTooLarge(ctx.say("Die Bilder sind für den Word-Export zu groß. Bitte den Fragebogen als ZIP exportieren.",
                                                 "The images are too large for Word export. Please export the questionnaire as ZIP."))
        size = data.tell()
        data.seek(0)
        p = ctx.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(data, width=Cm(min(14.0, max(4.0, width_px / 96 * 2.54))))
        if path not in seen:
            ctx.picture_bytes = getattr(ctx, "picture_bytes", 0) + size
            ctx.picture_paths = seen | {path}  # python-docx reuses identical pictures across loop rows
        return True
    except transfer.ExportTooLarge:
        raise
    except Exception:  # noqa: BLE001 - a broken file leaves a note, not a failed export
        return False


def _image(ctx: Ctx, item: Any) -> None:
    """Image and image-to-mark items: the picture; outside a loop row, for a loop with one image per row, the
    first."""
    from app import loops

    dynamic = item.kind.is_dynamic(item)
    variables = ctx.variables
    if dynamic and not variables and loops.active(item.block):
        rows = loops.all_variables(item.block, ctx.lang)
        variables = rows[0] if rows else {}
    _picture(ctx, item, variables)


def _warning(ctx: Ctx, item: Any) -> None:
    """A red box: this element is not in the paper version."""
    table = ctx.doc.add_table(rows=1, cols=1)
    _grid(table)
    tc = _matrix(table)
    cell = tc[0][0]
    _shade(cell, "F8D7D5")
    cell.text = ""
    run = cell.paragraphs[0].add_run(ctx.say("„{label}“ lässt sich auf Papier nicht sinnvoll darstellen und fehlt "
                                             "hier; es wird nur online beantwortet.",
                                             "“{label}” cannot be shown sensibly on paper and is left out here; it is "
                                             "answered online only.", label=ctx.kind_label(item.kind)))
    run.font.size, run.font.color.rgb = Pt(9), RGBColor(0x8A, 0x1C, 0x14)


def _slider(ctx: Ctx, item: Any) -> None:
    kind, t = item.kind, item.t(ctx.lang)
    c = item.config
    lo, hi = kind.show(item, c.get("min", 0), ctx.lang), kind.show(item, c.get("max", 100), ctx.lang)
    left, right = ctx.text(t.get("left")), ctx.text(t.get("right"))
    rows = kind.rows(item, ctx.lang) or [{"text": "", "export_code": item.code}]
    table = ctx.doc.add_table(rows=len(rows), cols=3)
    _grid(table)
    tc = _matrix(table)
    _widths(table, [5.5, 7.0, 4.5])
    for r, row in enumerate(rows):
        cell = tc[r][0]
        cell.text = ""
        cell.paragraphs[0].add_run(ctx.text(row["text"]))
        line = tc[r][1]
        line.text = ""
        p = line.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(f"{lo} ├────────────────┤ {hi}").font.size = Pt(9)
        if left or right:
            p.add_run().add_break()
            _small(p, f"{left}{' … ' if left and right else ''}{right}")
        _center(tc[r][2], "Wert: ________" if ctx.lang in ("de", "de-du") else "Value: ________", size=9)


def _write_in(ctx: Ctx, item: Any, total: Any = None) -> None:
    """Ranking and constant sum: a field before every option (a rank, or an amount and the total)."""
    for o in item.kind.options(item, ctx.lang):
        p = ctx.doc.add_paragraph()
        p.paragraph_format.left_indent, p.paragraph_format.space_after = Cm(0.6), Pt(2)
        p.add_run("______  " + ctx.text(o["label"]))
    if total is not None:
        p = ctx.doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.6)
        p.add_run(("Summe" if ctx.lang in ("de", "de-du") else "Total") + f": {total}").bold = True


def _lines(ctx: Ctx, lines: Iterable[Any]) -> None:
    for line in lines:
        text = ctx.text(line).strip().lstrip("-").strip()
        text = re.sub(r"`[^`]*`\s*", "", text).strip()  # variable names
        if text:
            p = ctx.doc.add_paragraph(text)
            p.paragraph_format.left_indent, p.paragraph_format.space_after = Cm(0.6), Pt(0)


def _ranking(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    _note(ctx.doc, "Bitte nummerieren Sie: 1 = an erster Stelle." if ctx.lang == "de"
          else "Bitte nummeriere: 1 = an erster Stelle." if ctx.lang == "de-du" else "Please number them: 1 = first.")
    _write_in(ctx, item)


def _constant_sum(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    from app import units

    c = item.config
    if item.kind.personal(item):
        source = item.kind._source(item)[0]
        name = f"„{source.code}“" if source is not None else "?"
        total = (f"die Antwort auf {name}" if ctx.lang in ("de", "de-du") else f"the answer to {name}")
    else:
        total = units.fmt(c.get("total", 100), c.get("format"), c.get("currency"), item.text("unit", ctx.lang) or "", ctx.lang)
    _write_in(ctx, item, total=total)


def _date_time(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    ctx.doc.add_paragraph(DATE_FORMS.get(item.kind.asked(item), "__________")
                          + (f"     ○  {_dk_label(ctx.lang)}" if dont_know(item) else ""))


def _psm(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    kind = item.kind
    if t.get("product"):
        _paragraphs(ctx, t["product"])
    unit = kind.unit_label(item, ctx.lang) or ""
    for k in kind.sequence(item):
        p = ctx.doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.6)
        p.add_run(ctx.text(t.get("q_" + k, "")) + f"   ________ {unit}")


def _consent(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    _paragraphs(ctx, legal_flat(t.get("body") or ""))  # folded sections written out (items/base.py, _LEGAL)
    if item.kind.pool_notice(item, ctx.lang):
        _paragraphs(ctx, item.kind.pool_notice(item, ctx.lang))
    choices = [ctx.text(item.kind.ui_text(item, ctx.lang, k)) for k in ("agree", "disagree")]
    ctx.doc.add_paragraph("     ".join(f"○  {c}" for c in choices if c))


def _rating(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    lo, hi = item.kind.bounds(item)
    ctx.doc.add_paragraph(("   ".join(f"○ {v:g}" for v in range(int(lo), int(hi) + 1)) if hi - lo <= 10
                           else f"{lo:g} ______________________________ {hi:g}")
                          + (f"      ○ {_dk_label(ctx.lang)}" if dont_know(item) else ""))


def _image_mark(ctx: Ctx, item: Any, t: dict[str, Any]) -> None:
    _image(ctx, item)
    _lines(ctx, item.kind.questionnaire_lines(item, ctx.lang))


def _plain(draw: Any) -> Any:
    """A drawing step that needs neither the question's texts nor more than the element."""
    return lambda ctx, item, t: draw(ctx, item)


# what each type puts below its question; a type without an entry gives its questionnaire_lines (ItemType)
DRAW: dict[str, Any] = {
    "single_choice": _plain(_choice), "multiple_choice": _plain(_choice), "federal_state": _plain(_choice),
    "slider": _plain(_slider), "ranking": _ranking, "constant_sum": _constant_sum,
    "postal_code": lambda ctx, item, t: ctx.doc.add_paragraph("☐☐☐☐☐"), "date_time": _date_time, "psm": _psm,
    "likert": _plain(_likert), "semantic": _plain(_semantic), "side_by_side": _plain(_side_by_side),
    "consent": _consent, "text_input": lambda ctx, item, t: ctx.doc.add_paragraph("_" * 60), "rating": _rating,
    "image_mark": _image_mark,
}


def _item(ctx: Ctx, item: Any) -> None:
    form = item.kind.on_paper(item)  # how the element goes on paper, the type says (ItemType.paper)
    if form == "live" or (form == "shown" and not item.kind.collects_answer and item.kind.frame):
        return  # feedback on the answers of others, a page break: nothing to print
    if item.type == "info":
        t = item.t(ctx.lang)
        _paragraphs(ctx, t.get("question") or t.get("body") or "")
        return
    t = _question(ctx, item)
    if form in ("online", "task"):
        _warning(ctx, item)
        return
    if item.type == "image":
        _image(ctx, item)
        return
    draw = DRAW.get(item.type)
    if draw is not None:
        draw(ctx, item, t)
    elif item.kind.questionnaire_lines(item, ctx.lang):
        _lines(ctx, item.kind.questionnaire_lines(item, ctx.lang))
    _jumps(ctx, item)


def _jumps(ctx: Ctx, item: Any) -> None:
    """Where a filter question goes on (app/item_jump.py), with the wording of the target."""
    from app import item_jump

    def name(target: Any) -> str:
        words = ctx.text(target.t(ctx.lang).get("question") or "").strip()[:80]
        return f"„{words}“" if words else target.code

    for rule in item_jump.rule_texts(item, ctx.lang, "de" if ctx.lang in ("de", "de-du") else "en", name=name):
        _note(ctx.doc, rule)


# --- blocks and the document ------------------------------------------------------------------


def _pages(ctx: Ctx, block: Any) -> None:
    pages = block.pages()
    for p_no, page in enumerate(pages, start=1):
        if p_no > 1:
            ctx.doc.add_paragraph().paragraph_format.space_after = Pt(6)
        for item in page:
            _item(ctx, item)


def _print_block(ctx: Ctx, block: Any) -> None:
    """As participants see it: the title only where it is shown; a block in a loop once per table row."""
    from app import loops

    rows = [r["id"] for r in loops.config(block)["rows"]] if loops.active(block) else [None]
    for row in rows:
        ctx.variables = loops.variables(block, row, ctx.lang) if row else {}
        title = block.title(ctx.lang)
        if block.show_title and title:
            ctx.doc.add_heading(ctx.text(title), level=1)
        _pages(ctx, block)
    ctx.variables = {}


def build(survey: Any, version: str = "print", ui: str | None = None) -> bytes:
    """The questionnaire for paper as .docx bytes; `version` only "print" (kept for the callers); `ui` the language of
    the frame texts ("de" or "en"; None: the downloader's, app.lang.current())."""
    from app import lang as ui_lang
    from app.ui_i18n import tr

    ui = ui if ui in ui_lang.LANGUAGES else ui_lang.current()
    lang = survey.default_language
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(10)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    ctx = Ctx(doc, lang, "print", ui=ui)

    doc.add_heading(plain(survey.title_in(lang)), level=0)
    _note(doc, tr(lang, "Fragen mit * sind Pflichtangaben. ○ eine Antwort, ☐ mehrere Antworten möglich.",
                  "Questions marked * are required. ○ one answer, ☐ several answers possible."))
    for block in survey.blocks:
        _print_block(ctx, block)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
