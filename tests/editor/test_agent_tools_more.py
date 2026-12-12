"""The tools of app/agent_tools_more.py through both doors (Ralf 2026-12-12, "wie empfohlen"): comments of test runs,
duplicating a survey, the quotas of a draft; each a request of /api/v1 with the same function and checks."""
from app.extensions import db
from app.models import PreviewComment, Quota, Survey
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token
from tests.quotas.test_quotas import questionnaire


def _rest(api, token, method, path, body=None):
    return api.open("/api/v1" + path, method=method, json=body, headers={"Authorization": f"Bearer {token}"})


def _comment(app, text="Frage 2 ist unklar", status=PreviewComment.OPEN):
    with app.app_context():
        row = PreviewComment(survey_id=1, block_id=2, item_id=None, target="Block · ganze Seite", text=text,
                             author="Tina Testerin", via="phone", status=status)
        db.session.add(row)
        db.session.commit()
        return row.id


def test_comments_are_read_and_handled_without_the_testers_names(app, client, survey):
    first, _second = _comment(app), _comment(app, "Erledigt", PreviewComment.RESOLVED)
    read, write = _token(client, ["surveys:read"]), _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    got = _result(_tool(api, read, "list_comments", survey_id=1))["structuredContent"]
    assert got["open"] == 1 and [c["comment_id"] for c in got["comments"]] == [first]
    assert "Tina" not in str(got)
    everything = _rest(api, read, "GET", "/surveys/1/comments?status=all").get_json()
    assert len(everything["comments"]) == 2
    assert _rest(api, read, "PATCH", f"/surveys/1/comments/{first}", {"status": "resolved"}).status_code == 403
    r = _rest(api, write, "PATCH", f"/surveys/1/comments/{first}", {"status": "resolved", "note": "umformuliert"})
    assert r.status_code == 200 and r.get_json()["status"] == "resolved"
    with app.app_context():
        row = db.session.get(PreviewComment, first)
        assert row.status == "resolved" and row.note == "umformuliert" and row.handled_at is not None
    again = _result(_tool(api, write, "handle_comment", survey_id=1, comment_id=first, status="open"))
    assert again["structuredContent"]["status"] == "open"
    assert _result(_tool(api, write, "handle_comment", survey_id=1, comment_id=999, status="open"))["isError"]


def test_a_survey_is_duplicated_as_by_the_button(app, client, survey):
    token = _token(client, ["surveys:read", "surveys:create"])
    api = app.test_client()
    same = _rest(api, token, "POST", "/surveys/1/duplicate", {"title": "Test"})
    assert same.status_code == 422                                            # the title must differ
    r = _rest(api, token, "POST", "/surveys/1/duplicate", {})
    assert r.status_code == 200, r.get_json()
    new = r.get_json()["survey_id"]
    with app.app_context():
        copy = db.session.get(Survey, new)
        assert copy.title == "Test (Kopie)" and copy.status == Survey.DRAFT and len(copy.blocks) == 2
    other = _result(_tool(api, token, "duplicate_survey", survey_id=1, title="Zweite Fassung"))["structuredContent"]
    assert other["duplicate_of"] == 1 and other["title"] == "Zweite Fassung"
    plain = _token(client, ["surveys:read", "surveys:write"])
    assert _rest(api, plain, "POST", "/surveys/1/duplicate", {}).status_code == 403   # needs surveys:create


def test_quotas_are_read_added_changed_and_deleted_in_a_draft(app, client, survey):
    questionnaire(client)
    read, write = _token(client, ["surveys:read"]), _token(client, ["surveys:read", "surveys:write"])
    api = app.test_client()
    empty = _rest(api, read, "GET", "/surveys/1/quotas").get_json()
    assert empty["quotas"] == [] and any(t["ref"] == "2" and t["kind"] == "choice" for t in empty["condition_targets"])
    assert _rest(api, read, "POST", "/surveys/1/quotas", {}).status_code == 403
    made = _rest(api, write, "POST", "/surveys/1/quotas", {
        "name": "Geschlecht", "cells": [{"name": "männlich", "target": 50, "conditions": [{"item": "2", "codes": ["1"]}]},
                                        {"name": "weiblich", "target": 60, "conditions": [{"item": "2", "codes": ["2"]}]}]})
    assert made.status_code == 201, made.get_json()
    quota_id = made.get_json()["quota_id"]
    got = _result(_tool(api, read, "get_quotas", survey_id=1))["structuredContent"]["quotas"][0]
    assert got["name"] == "Geschlecht" and got["in_flow"] and [c["target"] for c in got["cells"]] == [50, 60]
    assert got["cells"][0]["conditions"] == [{"item": 2, "op": "eq", "value": "1"}]
    first = got["cells"][0]["cell_id"]
    changed = _result(_tool(api, write, "update_quota", survey_id=1, quota_id=quota_id, mode="soft",
                            cells=[{"cell_id": first, "target": 70}]))
    assert changed["isError"] is False, changed
    with app.app_context():
        quota = db.session.get(Quota, quota_id)
        assert quota.mode == "soft" and [(c.id, c.target, c.conds) for c in quota.cells] == [
            (first, 70, [{"item": 2, "op": "eq", "value": "1"}])]           # the conditions kept, the other cell gone
    bad = _rest(api, write, "PATCH", f"/surveys/1/quotas/{quota_id}", {"code": "1 falsch"})
    assert bad.status_code == 422
    gone = _rest(api, write, "DELETE", f"/surveys/1/quotas/{quota_id}")
    assert gone.status_code == 200 and gone.get_json()["deleted"] is True
    assert _result(_tool(api, write, "undo", survey_id=1))["isError"] is False   # undo brings it back
    with app.app_context():
        assert db.session.get(Quota, quota_id) is not None
