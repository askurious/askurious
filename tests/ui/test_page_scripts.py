"""Scripts of one page (architecture review 2026-11-29, E9): what only one page needs is a file of its own, loaded
by that page after app.js, whose helpers it uses. Each part is started by an attribute of its page; a template that
carries the attribute loads the script, once, or is included (or imported, also through other parts) only by templates
that do."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "app"
TEMPLATES = ROOT / "templates"

# script: the attribute that starts it
PAGE_SCRIPTS = {
    "flow.js": "data-flow-page",
    "design.js": "data-design",
    "translation.js": "data-tr-page",
    "board_designer.js": "data-board-designer",
    "quality.js": "data-speed",
    "landing.js": "data-carousel",
    "coding.js": "data-coding-row",
    "live_manage.js": "data-live-editor",
    "field_live.js": "data-live-strip",
    "item_editor.js": "data-ai-fields",
    "questionnaire.js": "data-editor",
    "study_plan.js": "data-plan-finder",
    "results.js": "data-psm-chart",
    "field.js": "data-label-form",
    "settings.js": "data-style-form",
    "admin.js": "data-admin-dash",
    "turf.js": "data-turf-item",
    "glossary.js": "data-learn-search",
    "constructs.js": "data-insert-form",
    "dashboard_export.js": "data-check-all",
    "transcript_coding.js": "data-check-all-box",
    "interviews.js": "data-iv-interview",
    "texts_upload.js": "data-tx-upload",
    "account_delete.js": "data-match-name",
    "dashboard.js": "data-dash-examples",
    "comment_images.js": "data-comment-shot",
    "data.js": "data-seal-check",
    "dataset.js": "data-dataset",
    "transcript_upload.js": "data-upload-pending",
    "transcript_coding_passages.js": "data-tc-recode-dialog",
    "sign_in.js": "data-remember-all",
    "find.js": "data-find-dialog",  # every signed-in page (base.html), the function search
}


# loaded by app.js after the page stands (base.html, <meta name="later-scripts">): no page needs them while it is drawn
LATER = {"find.js"}


def _templates():
    return {path.relative_to(TEMPLATES).as_posix(): path.read_text(encoding="utf-8") for path in TEMPLATES.rglob("*.html")}


def _tag(script):
    return "<script src=\"{{ url_for('static', filename='" + script + "') }}\" defer></script>"


@pytest.mark.parametrize("script", sorted(PAGE_SCRIPTS))
def test_a_page_that_needs_a_script_loads_it_once(script):
    attribute = re.compile(re.escape(PAGE_SCRIPTS[script]) + r"(?![\w-])")
    templates = _templates()
    loaders = {name for name, text in templates.items() if f"filename='{script}'" in text}
    assert loaders, script
    for name in loaders:
        if script in LATER:  # named once in base.html for app.js, which loads it when the page stands
            assert templates[name].count(f"filename='{script}'") == 1 and 'name="later-scripts"' in templates[name], name
            continue
        assert templates[name].count(_tag(script)) == 1, name  # deferred: it runs after app.js, in the order of the page
        assert templates[name].count(f"filename='{script}'") == 1, name
    carriers = {name for name, text in templates.items() if attribute.search(text)}
    assert carriers, script
    def pages(name, seen=()):  # the templates a part ends up in, through every include on the way
        including = {other for other, text in templates.items() if f'include "{name}"' in text or f'from "{name}" import' in text}
        if name in loaders or not including:
            return {name}
        return set().union(*(pages(other, seen + (name,)) for other in including - set(seen)))
    for name in carriers - loaders:
        assert pages(name) <= loaders, f"{name} carries {PAGE_SCRIPTS[script]} and does not load {script}"


@pytest.mark.parametrize("script", sorted(PAGE_SCRIPTS))
def test_the_part_lives_in_its_file_and_not_in_the_script_of_every_page(script):
    attribute = re.compile(r"\[" + re.escape(PAGE_SCRIPTS[script]) + r"\]")
    assert attribute.search((ROOT / "static" / script).read_text(encoding="utf-8"))
    assert not attribute.search((ROOT / "static" / "app.js").read_text(encoding="utf-8"))


def test_the_scripts_for_later_are_loaded_by_app_js_from_the_list_of_the_page():
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    later = re.search(r'<meta name="later-scripts" content="([^"]*)">', base).group(1)
    assert re.findall(r"filename='([\w.]+)'", later) == ["feedback_shot.js", "find.js"]
    # comment_shot.js stays in the head: the scripts of the pages with comments use it when they start
    assert _tag("comment_shot.js") in base and base.index("comment_shot.js") < base.index("later-scripts")
    app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert 'meta[name="later-scripts"]' in app_js and "script.async = false" in app_js
