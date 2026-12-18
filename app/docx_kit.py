"""What the Word files of Askurious share: a new A4 document in a font of its own, cell shading and borders, and the
file as bytes (design pattern review 2026-12-18, E9). The documents themselves (questionnaire, APA tables of the
models, interview guide, privacy concept and others) build their content; the page and the small steps of the Word
XML stand here once."""
import io
from collections.abc import Iterable
from typing import Any

# python-docx is loaded by the functions that need it, so that a module importing this one (methods_text for its
# page) does not load it with every start


def new_document(font: str | None = None, size: float | None = None, margins: float | None = None,
                 a4: bool = True) -> Any:
    """A new document: A4 (unless a4 is False: Word's own page), every margin `margins` cm, the normal text in
    `font` and `size` pt, the font also for East Asian characters (Word takes another for them otherwise)."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    doc = Document()
    section = doc.sections[0]
    if a4:
        section.page_width, section.page_height = Cm(21), Cm(29.7)
    if margins is not None:
        section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(margins)
    normal = doc.styles["Normal"]
    if font is not None:
        normal.font.name = font
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    if size is not None:
        normal.font.size = Pt(size)
    return doc


def to_bytes(doc: Any) -> bytes:
    """The document as the bytes of a .docx file."""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def shade(cell: Any, fill: str) -> None:
    """A cell filled with the colour `fill` (hex without #)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shading)


def border(cell: Any, edges: Iterable[str]) -> None:
    """Single black lines on the given edges of a cell ("top", "bottom", ...; APA tables have no vertical lines)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in edges:
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "6")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tc_pr.append(borders)
