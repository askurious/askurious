"""Own links through both doors (app/agent_tools_links.py; concept "Teilnahmelinks und Gruppen über MCP", Ralf
2026-12-17): a scope of its own and the role admin, links with names and groups, their dashboards, targets and the
maximum per link through the views of the page, small counts as "< 5", no removing."""
from datetime import timedelta

from app import api_tokens
from app.extensions import db
from app.models import Response, Survey, SurveyMember, utcnow
from app.panel import entry as panel
from app.panel import link_groups
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token

PEOPLE = [{"name": "Lena", "group": "Team Mensa"}, {"name": "Jonas", "group": "Team Mensa"}, {"name": "Ana"}]


def _survey():
    return db.session.get(Survey, 1)


def _complete(app, value, n=1):
    with app.app_context():
        now = utcnow()
        for _ in range(n):
            db.session.add(Response(survey_id=1, source="real", is_preview=False, status=Response.COMPLETED,
                                    params={"w": value}, started_at=now - timedelta(minutes=5), completed_at=now))
        db.session.commit()


def test_links_need_a_scope_of_their_own(app, client, survey):
    api = app.test_client()
    plain = _token(client, ["surveys:read", "surveys:write"])
    assert _rest(api, plain, "GET", "/surveys/1/participant-links").status_code == 403
    assert _rest(api, plain, "POST", "/surveys/1/participant-links", {"count": 2}).status_code == 403
    tools = {t["name"] for t in _result_list(api, plain)}
    assert "add_participant_links" not in tools and "list_participant_links" not in tools
    assert api_tokens.SCOPES["links:write"] == "admin"
    assert "links:write" in client.get("/account/connections").get_data(as_text=True)


def _result_list(api, token):
    from tests.privacy.test_agent_access import _rpc

    return _rpc(api, token, "tools/list", {}).get_json()["result"]["tools"]


def test_links_groups_and_dashboards_through_both_doors(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "links:write"])
    made = _rest(api, token, "POST", "/surveys/1/participant-links", {"people": PEOPLE, "dashboards": True})
    assert made.status_code in (200, 201), made.get_json()
    body = made.get_json()
    lena, jonas, ana = body["added"]
    param = body["parameters"][0]
    assert param["name"] == "w"
    by_value = {link["value"]: link for link in param["links"]}
    assert [by_value[v]["name"] for v in (lena, jonas, ana)] == ["Lena", "Jonas", "Ana"]
    assert f"w={lena}" in by_value[lena]["url"] and by_value[lena]["dashboard_url"]
    mensa = param["groups"][0]
    assert mensa["name"] == "Team Mensa" and mensa["members"] == [lena, jonas] and by_value[ana]["group"] is None
    assert mensa["dashboard_url"] and mensa["dashboard_url"] != by_value[lena]["dashboard_url"]          # E8

    _complete(app, lena, 2)
    listed = _result(_tool(api, token, "list_participant_links", survey_id=1))["structuredContent"]
    links = {link["value"]: link for link in listed["parameters"][0]["links"]}
    assert links[lena]["completed"] == "< 5" and links[jonas]["completed"] == 0           # small cells
    assert listed["parameters"][0]["groups"][0]["completed"] == "< 5"

    renamed = _result(_tool(api, token, "rename_participant_links", survey_id=1, param="w", names={ana: "Ana B."}))
    assert renamed["isError"] is False, renamed
    with app.app_context():
        assert panel.value_labels(_survey())["w"][ana] == "Ana B."

    group = _rest(api, token, "POST", "/surveys/1/participant-links/groups",
                  {"param": "w", "name": "Team Bib", "members": [ana], "target": 5}).get_json()
    bib = next(g for g in group["parameters"][0]["groups"] if g["name"] == "Team Bib")
    assert bib["members"] == [ana] and bib["own_target"] == 5

    target = _result(_tool(api, token, "set_link_target", survey_id=1, param="w", per_person=2, stop_full_groups=True))
    assert target["isError"] is False, target
    with app.app_context():
        assert link_groups.per_person(_survey(), "w") == 2 and link_groups.stop_on(_survey(), "w")
    kept = _result(_tool(api, token, "set_link_target", survey_id=1, param="w", per_person=3))   # stop left out: stays
    assert kept["structuredContent"]["parameters"][0]["stop_full_groups"] is True

    limit = _rest(api, token, "PATCH", "/surveys/1/participant-links/limit", {"param": "w", "limit": 4})
    assert limit.status_code == 200 and limit.get_json()["parameters"][0]["limit"] == 4

    gone = _rest(api, token, "DELETE", f"/surveys/1/participant-links/w/groups/{bib['code']}")
    assert gone.status_code == 200
    with app.app_context():
        assert [g["name"] for g in link_groups.groups_of(_survey(), "w")] == ["Team Mensa"]
        assert ana in link_groups.allowed_of(_survey(), "w")                                    # the link stays


def test_a_dry_run_makes_no_links(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "links:write"])
    tried = _result(_tool(api, token, "add_participant_links", survey_id=1, count=3, dry_run=True))
    assert tried["isError"] is False and len(tried["structuredContent"]["added"]) == 3
    with app.app_context():
        assert link_groups.allowed_of(_survey(), "w") == []


def test_editors_cannot_manage_links(app, client, survey):
    token = _token(client, ["surveys:read", "links:write"])
    with app.app_context():
        member = db.session.scalar(db.select(SurveyMember).filter_by(survey_id=1))
        member.role = "editor"
        db.session.commit()
    api = app.test_client()
    assert _rest(api, token, "POST", "/surveys/1/participant-links", {"count": 2}).status_code == 403
    refused = _result(_tool(api, token, "list_participant_links", survey_id=1))
    assert refused["isError"]
