"""What the Word files share (app/docx_kit.py; design pattern review 2026-12-18, E9)."""
import io

from docx import Document
from docx.shared import Pt

from app import docx_kit


def test_a_new_document_is_a4_with_its_font_and_margins():
    doc = docx_kit.new_document("Arial", 10, margins=2)
    section, normal = doc.sections[0], doc.styles["Normal"]
    assert round(section.page_width.cm, 1) == 21 and round(section.page_height.cm, 1) == 29.7
    assert round(section.top_margin.cm, 1) == 2
    assert normal.font.name == "Arial" and normal.font.size == Pt(10)
    back = Document(io.BytesIO(docx_kit.to_bytes(doc)))
    assert back.styles["Normal"].font.name == "Arial"


def test_shading_and_borders_go_into_the_cell():
    doc = docx_kit.new_document(a4=False)
    cell = doc.add_table(rows=1, cols=1).rows[0].cells[0]
    docx_kit.shade(cell, "EEF2F8")
    docx_kit.border(cell, ("top", "bottom"))
    xml = cell._tc.xml
    assert 'w:fill="EEF2F8"' in xml and "<w:top " in xml and "<w:bottom " in xml and "<w:left" not in xml
