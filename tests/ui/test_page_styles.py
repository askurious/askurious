"""The style sheets of single page groups (architecture review 2026-11-29, follow-up to E9): app.css keeps what every
page of the researchers needs; a rule that only the pages of one template folder use lives in
app/static/css/<folder>.css, and every page of that folder loads it after app.css (block page_css of base.html)."""
import re
from pathlib import Path

from tests.helpers.styles import page_sheets

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "app" / "templates"
APP_CSS = "{{ url_for('static', filename='app.css') }}"


def _link(folder):
    return "{{ url_for('static', filename='css/%s.css') }}" % folder


def test_each_page_sheet_belongs_to_a_template_folder():
    for sheet in page_sheets():
        assert (TEMPLATES / sheet.stem).is_dir(), f"{sheet.name}: no template folder app/templates/{sheet.stem}"


def test_base_loads_the_page_sheet_after_app_css():
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert "{% block page_css %}{% endblock %}" in base
    assert base.index(APP_CSS) < base.index("{% block page_css %}")


def test_every_page_of_a_folder_loads_its_sheet():
    missing = []
    for sheet in page_sheets():
        for path in sorted((TEMPLATES / sheet.stem).rglob("*.html")):
            text = path.read_text(encoding="utf-8")
            page = re.search(r'\{%-? *extends "base.html"', text) or APP_CSS in text
            if page and _link(sheet.stem) not in text:
                missing.append(path.relative_to(TEMPLATES).as_posix())
    assert not missing, "These pages do not load the sheet of their folder:\n" + "\n".join(missing)


def test_a_page_loads_no_sheet_of_another_folder():
    wrong = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        for folder in re.findall(r"filename='css/([\w-]+)\.css'", text):
            if path.relative_to(TEMPLATES).parts[0] != folder:
                wrong.append(f"{path.relative_to(TEMPLATES).as_posix()}: css/{folder}.css")
    assert not wrong, "\n".join(wrong)


def test_the_page_sheet_follows_app_css_on_pages_of_their_own():
    """pages that do not extend base.html (interview, print) load the page sheet right after app.css"""
    for sheet in page_sheets():
        for path in sorted((TEMPLATES / sheet.stem).rglob("*.html")):
            text = path.read_text(encoding="utf-8")
            if APP_CSS in text and _link(sheet.stem) in text:
                assert text.index(APP_CSS) < text.index(_link(sheet.stem)), path.name
