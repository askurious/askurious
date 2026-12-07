"""The index of the function search (app/find.py, app/find_catalog.py; Funktionssuche 2026-12-07, E5): every page of
handbook.PAGE_ANCHORS, every tab of handbook.TAB_ANCHORS, every group of settings_page.GROUPS and every mark
data-find="…" of the templates has a title in German and in English in the catalogue, in the style of
tests/platform/test_handbook.py: a PR that adds a page, a tab, a settings block or a mark names it for the search too."""
import re
from pathlib import Path

from app import find_catalog
from app.handbook import PAGE_ANCHORS, TAB_ANCHORS
from app.settings_page import GROUPS_DE

TEMPLATES = Path(__file__).resolve().parents[2] / "app" / "templates"


def _named(entry):
    return bool(entry.get("de", "").strip()) and bool(entry.get("en", "").strip())


def test_every_page_and_tab_has_a_title_in_both_languages():
    for page in PAGE_ANCHORS:
        assert page in find_catalog.PAGES and _named(find_catalog.PAGES[page]), page
    for kind, tabs in TAB_ANCHORS.items():
        for tab in tabs:
            assert tab in find_catalog.TABS and _named(find_catalog.TABS[tab]), (kind, tab)


def test_every_settings_group_has_a_title_in_both_languages():
    for gid, _heading in GROUPS_DE:
        assert gid in find_catalog.BLOCKS and _named(find_catalog.BLOCKS[gid]), gid
    for blocks in (find_catalog.BLOCKS_LIVE, find_catalog.BLOCKS_INTERVIEW):
        assert all(_named(entry) for entry in blocks.values())


def test_live_and_interview_blocks_are_the_groups_of_their_pages():
    """The anchors of the blocks of a live poll and an interview guide are the ids of their folding groups."""
    for name, blocks in (("live/settings.html", find_catalog.BLOCKS_LIVE),
                         ("interview/settings.html", find_catalog.BLOCKS_INTERVIEW)):
        page = (TEMPLATES / name).read_text(encoding="utf-8")
        ids = set(re.findall(r'<details class="panel settings-group" id="([\w-]+)"', page))
        assert set(blocks) == ids, (name, set(blocks) ^ ids)


def test_every_mark_of_the_templates_is_in_the_catalogue_and_the_other_way_round():
    marks = set()
    for path in TEMPLATES.rglob("*.html"):
        marks |= set(re.findall(r'\bdata-find="([\w-]+)"', path.read_text(encoding="utf-8")))
    assert marks == set(find_catalog.MARKS), marks ^ set(find_catalog.MARKS)
    for key, entry in find_catalog.MARKS.items():
        if "page" in entry:  # a mark outside a survey: on a page of an organisation or a group
            assert _named(entry) and entry["page"] in find_catalog.PAGE_MARK_PLACES, key
            continue
        assert _named(entry) and entry["tab"] in find_catalog.TABS and entry["need"] in ("viewer", "editor", "admin"), key


def test_the_extra_words_reach_their_entries_in_both_languages():
    """MORE adds everyday and English research words to an entry; both halves are filled and end up in its words."""
    for key, (de, en) in find_catalog.MORE.items():
        entry = find_catalog._place(key)
        assert de.strip() and en.strip(), key
        assert entry["syn_de"].endswith(de) and entry["syn_en"].endswith(en), key
    words = find_catalog.TABS["field"]["syn_de"].split() + find_catalog.MARKS["pretest-link"]["syn_de"].split()
    assert "Pretest-Link" in words


def test_every_tab_of_a_survey_is_known_outside_one(app):
    """Outside a survey a tab is offered once, for the kinds that show it (find.tab_kinds); every key the second step
    accepts names a function the search counts."""
    from app import find

    with app.test_request_context():
        kinds = find.tab_kinds()
        assert kinds["interviews"] == ["interview"] and kinds["present"] == ["live"] and kinds["schedule"] == ["diary"]
        assert set(kinds["editor"]) == {"survey", "live", "interview", "diary"}
        for key in ["tab:" + k for k in kinds] + ["mark:" + k for k, e in find_catalog.MARKS.items() if "tab" in e]:
            assert find.spec(key) and find.countable(key), key


def test_the_start_list_names_known_functions(app):
    from app import find

    assert len(find_catalog.START) == 8 and all(find.countable(key) for key in find_catalog.START)
