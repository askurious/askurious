"""Which pages the role "Ansehen" opens (app/surveys/base.py, required_role; security check 2026-12-16, E2).

A GET request on a survey needs "Bearbeiten" unless its page is listed in app/surveys/viewer_pages.py; pages with
answers of participants stand in DATA_GET_ENDPOINTS, contact data in ADMIN_GET_ENDPOINTS. A new page that is in none
of them is refused here, so that whoever adds it decides: no answers, then viewer_pages.py; answers, then
DATA_GET_ENDPOINTS. Never put a page that shows answers, files, transcripts or exports of them into the list."""
import json
import os

from werkzeug.routing import Rule

from app.surveys import base

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _get_endpoints():
    with open(os.path.join(ROOT, "app", "factory", "researcher_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)  # every path of the researchers, kept up to date by tests/platform/test_participant_side.py
    return {row[1] for rows in rules.values() for row in rows if "GET" in row[2]}


def test_every_page_is_placed_once():
    pages = _get_endpoints()
    view, data, admin = base.VIEW_GET_ENDPOINTS, base.DATA_GET_ENDPOINTS, base.ADMIN_GET_ENDPOINTS
    unplaced = sorted(pages - view - data - admin)
    assert not unplaced, ("Neue Seiten ohne Einordnung: ohne Antworten von Teilnehmenden in app/surveys/viewer_pages.py "
                          "eintragen, mit Antworten in DATA_GET_ENDPOINTS (app/surveys/base.py): " + ", ".join(unplaced))
    assert not (view & data) and not (view & admin), "Eine Seite steht in viewer_pages.py und bei den Daten"
    gone = sorted(view - pages)
    assert not gone, "Seiten in app/surveys/viewer_pages.py, die es nicht mehr gibt: " + ", ".join(gone)


def test_the_list_is_sorted_without_repeats():
    import re

    with open(os.path.join(ROOT, "app", "surveys", "viewer_pages.py"), encoding="utf-8") as f:
        listed = re.findall(r'^    "([\w.]+)",$', f.read(), re.M)
    assert listed == sorted(set(listed)) and len(listed) == len(base.VIEW_GET_ENDPOINTS)


def _role(app, endpoint, method="GET"):
    with app.test_request_context("/", method=method):
        from flask import request

        request.url_rule = Rule("/probe", endpoint=endpoint)
        request.view_args = {}
        return base.required_role()


def test_a_page_not_in_the_list_needs_editor(app):
    assert _role(app, "surveys.detail") == "viewer"
    assert _role(app, "surveys.results") == "viewer"
    assert _role(app, "surveys.export_spss") == "editor"          # answers
    assert _role(app, "surveys.export_contacts") == "admin"       # contact data
    assert _role(app, "surveys.new_page_nobody_placed") == "editor"
    assert _role(app, "surveys.new_page_nobody_placed", "HEAD") == "editor"
    assert _role(app, "editor.preview_comment", "POST") == "viewer"
