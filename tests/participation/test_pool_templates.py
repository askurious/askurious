"""Templates for participant pools (app/panel/pools.py; 2026-12-11, E1): the dialog "Vorlage übernehmen …" of the panel
connection gets them as JSON; field.js fills the form, which then saves like any other change."""
import html
import json
import re

from app.panel import entry as panel
from app.panel import pools


def test_templates_are_data_in_both_languages(app):
    with app.test_request_context():
        found = {t["key"]: t for t in pools.templates()}
        assert list(found) == ["prolific", "surveycircle", "surveyswap", "clickworker"]
        prolific = found["prolific"]
        assert [(p["name"], p["mode"], p["required"]) for p in prolific["params"]] == [
            ("PROLIFIC_PID", "once", True), ("STUDY_ID", "store", False), ("SESSION_ID", "store", False)]
        assert prolific["links"] == {"completed": "https://app.prolific.com/submissions/complete?cc=",
                                     "screenout": "https://app.prolific.com/submissions/complete?cc="}
        assert not prolific["code"] and all(found[k]["code"] for k in ("surveycircle", "surveyswap", "clickworker"))
        assert found["surveyswap"]["link"] and not found["clickworker"]["link"]
        # the parameters keep to what the panel form accepts, and the link with a code is a link it stores
        for p in prolific["params"]:
            assert panel.NAME_RE.match(p["name"]) and not panel.reserved(p["name"])
        names = {p["name"] for p in prolific["params"]} | {"pid"}
        assert panel.link_error(prolific["links"]["completed"] + "C1ABCDEF", names) is None
        data = pools.page_data()
        assert set(data["texts"]) >= {"replace", "replace_note", "ok", "code", "link", "param", "done"}
        assert "Abschlusscode" in data["templates"][1]["note"]


def test_field_page_offers_the_dialog_to_admins(app, client, survey):
    page = client.get("/surveys/1/field").data.decode()
    assert 'data-dialog-open="pool-template"' in page and 'id="pool-template"' in page
    found = re.search(r'<script type="application/json" data-pool-templates>(.*?)</script>', page, re.S)
    data = json.loads(html.unescape(found.group(1)))
    assert [t["name"] for t in data["templates"]] == ["Prolific", "SurveyCircle", "SurveySwap", "Clickworker"]
    assert "field.js" in page
