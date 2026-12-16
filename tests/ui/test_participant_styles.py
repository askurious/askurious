"""participant.css (158 KB) reaches a page of the researchers only where the page draws elements of the participants:
a preview, live results, their progress bar. Such a page says so with {% set participant_css = true %} (base.html);
every other page saves the download and the style work (performance of the researchers' pages, 2026-12-16)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "app" / "templates"
SWITCH = "{% set participant_css = true %}"
NAMED = re.compile(r"""\{%-?\s*(?:include|import|from)\s+["']([^"']+)["']""")
CLASSES = re.compile(r"""class\s*=\s*(["'])(.*?)\1""", re.S)


def _own_classes():
    """the classes only participant.css gives a look: those that begin with "p-" """
    css = re.sub(r"/\*.*?\*/", "", (ROOT / "app" / "static" / "participant.css").read_text(encoding="utf-8"), flags=re.S)
    return set(re.findall(r"\.(p-[\w-]+)", css))


def _with_parts(name, texts, seen=None):
    seen = set() if seen is None else seen
    if name in seen or name not in texts:
        return seen
    seen.add(name)
    for part in NAMED.findall(texts[name]):
        _with_parts(part, texts, seen)
    return seen


def _pages(texts):
    return sorted(n for n, t in texts.items() if re.search(r'\{%-? *extends "base.html"', t))


def _texts():
    return {p.relative_to(TEMPLATES).as_posix(): p.read_text(encoding="utf-8") for p in TEMPLATES.rglob("*.html")}


def test_base_loads_the_sheet_only_where_the_page_asks_for_it():
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert "{% if participant_css %}<link rel=\"stylesheet\" href=\"{{ url_for('static', filename='participant.css') }}\">" in base
    assert "request.blueprint in ('editor', 'live', 'surveys', 'interview')" not in base


def test_a_page_with_elements_of_the_participants_asks_for_their_sheet():
    texts, own, missing = _texts(), _own_classes(), []
    for page in _pages(texts):
        if SWITCH in texts[page]:
            continue
        for part in sorted(_with_parts(page, texts) - {"base.html"}):
            used = {c for _, value in CLASSES.findall(texts[part]) for c in re.findall(r"[\w-]+", value)} & own
            if used:
                missing.append(f"{page}: {part} carries {sorted(used)[0]}")
    assert not missing, "These pages need {% set participant_css = true %}:\n" + "\n".join(missing)


def test_the_pages_known_to_draw_such_elements_ask_for_it():
    """the element's own page (its preview and its results), the results with the live charts, the pages with the
    participants' progress bar"""
    texts = _texts()
    for page in ("editor/item.html", "surveys/results.html", "surveys/analysis.html", "surveys/analysis_model.html",
                 "surveys/field.html", "surveys/results_wait.html", "interview/results.html", "live/present.html",
                 "items/images.html"):
        assert SWITCH in texts[page], page


def test_the_questionnaire_page_comes_without_it_and_the_results_with_it(client, survey):
    editor = client.get("/surveys/1/editor/").get_data(as_text=True)
    assert "app.css" in editor and "css/editor.css" in editor and "participant.css" not in editor
    results = client.get("/surveys/1/results", follow_redirects=True).get_data(as_text=True)
    assert "participant.css" in results
    field = client.get("/surveys/1/field").get_data(as_text=True)
    assert "participant.css" in field
