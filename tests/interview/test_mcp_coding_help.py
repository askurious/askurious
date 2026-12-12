"""The coding help through MCP (MCP concept E9; app/agent_tools.py, scope agent:data): its own tick, off per
organisation, only once the participants were told (the confirmation of the AI coding help for the recipient "AI
agent"; for transcripts the analysis's "KI-Vorschläge erlauben" and a checked transcript); texts masked, only of real
participations, named by references of the call instead of participation numbers; what comes back is a suggestion
only; the access log names how many texts went out; the participants' texts name the AI agent and the third country."""
import re
from datetime import datetime

from app import api_tokens
from app.extensions import db
from app.models import AccessLog, CodingProject, Response, Survey
from tests.conftest import experiments_on
from tests.interview.test_coding import _add, _survey
from tests.privacy.test_agent_access import _tool


def _data_token(client, understood=True):
    data = {"name": "Kodieren", "scope": ["agent:data"], "days": "90", "understood": "1",
            **({"data_understood": "1"} if understood else {})}
    found = re.search(r'value="(askpt_[\w-]+)"', client.post("/account/api-tokens/new", data=data).get_data(as_text=True))
    return found.group(1) if found else None


def _result(r):
    return r.get_json()["result"]


def test_open_answers_only_once_the_participants_were_told(app, client, survey):
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    with app.app_context():
        db.session.add(Response(survey_id=1, source="real", is_preview=False, status=Response.COMPLETED, pid="pm",
                                qversion=1, answers={"2": "Schreiben Sie mir an anna@example.org"}, layout={},
                                started_at=datetime(2026, 11, 2)))
        db.session.commit()
    _add(client, "Preis")
    assert _data_token(client, understood=False) is None                              # its own tick
    token = _data_token(client)
    api = app.test_client()
    refused = _result(_tool(api, token, "get_open_answers", survey_id=1, key=key))
    assert refused["isError"] and "Kategorisieren" in refused["content"][0]["text"]
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent"})
    got = _result(_tool(api, token, "get_open_answers", survey_id=1, key=key))
    assert got["isError"] is False
    found = got["structuredContent"]
    texts = " ".join(a["text"] for a in found["answers"])
    assert "anna@example.org" not in texts and found["answers"][0]["ref"] == "a1"
    assert "pid" not in str(found) and '"id"' not in str(found)
    with app.app_context():
        assert "Texte übertragen" in db.session.scalar(db.select(AccessLog).order_by(AccessLog.id.desc())).detail
    first = found["answers"][0]
    out = _result(_tool(api, token, "suggest_codings", survey_id=1, key=key, batch=found["batch"],
                        codings=[{"ref": first["ref"], "categories": [1]}, {"ref": "a999", "categories": [1]}]))
    assert out["structuredContent"]["suggested"] == 1
    with app.app_context():
        codings = [r.coding or {} for r in db.session.scalars(db.select(Response))]
        assert any(c.get("2~ai") == [1] for c in codings) and not any(c.get("2") for c in codings)  # suggestion only
        from app.items import consent

        assert "KI-Agenten" in consent.ai_coding_sentence("de", db.session.get(Survey, 1))
        assert "outside the EU" in consent.ai_coding_sentence("en", db.session.get(Survey, 1))
    bad = _result(_tool(api, token, "suggest_codings", survey_id=1, key=key, batch="nicht-unseres", codings=[]))
    assert bad["isError"] is True


def test_no_texts_go_out_before_there_is_a_scheme(app, client, survey):
    """Texts went to the agent while suggest_codings could not take a suggestion yet (probe 2026-12-03)."""
    key = _survey(app, client)
    experiments_on(client, "coding", "agent")
    with app.app_context():
        db.session.add(Response(survey_id=1, source="real", is_preview=False, status=Response.COMPLETED, pid="pm",
                                qversion=1, answers={"2": "Zu teuer"}, layout={}, started_at=datetime(2026, 11, 2)))
        db.session.commit()
    client.post(f"/surveys/1/categorise/{key}/ai/informed", data={"informed": "1", "to": "agent"})
    got = _result(_tool(app.test_client(), _data_token(client), "get_open_answers", survey_id=1, key=key))
    assert got["isError"] and "Kategorienschema" in got["content"][0]["text"] and "Zu teuer" not in str(got)
    with app.app_context():
        assert not db.session.scalar(db.select(db.func.count(AccessLog.id)).where(
            AccessLog.detail.like("%Texte übertragen%")))


def test_the_organisation_switches_it_off(app, client, survey, monkeypatch):
    _survey(app, client)
    experiments_on(client, "coding", "agent")
    token = _data_token(client)
    monkeypatch.setattr(api_tokens, "org_data_off", lambda user: True)
    r = _result(_tool(app.test_client(), token, "list_coding_columns", survey_id=1))
    assert r["isError"] and "Organisation" in r["content"][0]["text"]


def test_oauth_gives_agent_data_only_when_asked(app, monkeypatch):
    from app import oauth

    class Found:
        scopes = list(api_tokens.SCOPES)
        redirect_uris = ["http://127.0.0.1:1/cb"]
        metadata_url = None

    monkeypatch.setattr(oauth, "client", lambda cid: Found())
    with app.test_request_context():
        base = "http://localhost"
        args = {"client_id": "x", "redirect_uri": "http://127.0.0.1:1/cb", "response_type": "code",
                "code_challenge": "c" * 43, "code_challenge_method": "S256"}
        assert "texts:ai" not in oauth.check_request(args, base)[2]
        assert "texts:ai" in oauth.check_request({**args, "scope": "texts:ai"}, base)[2]
        assert oauth.check_request({**args, "scope": "agent:data"}, base)[2] == ["texts:ai"]   # the name of before


def test_transcripts_only_where_the_analysis_allows_ai(app, client):
    from tests.interview.test_transcript_coding_ai import _setup

    code, pid, rid, base, main, bea = _setup(app, client)
    experiments_on(client, "agent")
    with app.app_context():
        sid = db.session.get(Response, rid).survey_id
    token = _data_token(client)
    api = app.test_client()
    assert _result(_tool(api, token, "list_transcripts", survey_id=sid))["structuredContent"]["analyses"] == []
    client.post(f"{base}/ai", data={"ai_allowed": "1"})
    listed = _result(_tool(api, token, "list_transcripts", survey_id=sid))["structuredContent"]["analyses"]
    ref = listed[0]["transcripts"][0]["ref"]
    assert str(rid) not in ref or len(ref) > 40
    section = _result(_tool(api, token, "get_transcript_section", survey_id=sid, project_id=pid, transcript=ref,
                            section=0))["structuredContent"]
    assert section["text"] and section["categories"]
    cat = section["categories"][0]["id"]
    quote = section["text"].split(".")[0].strip()[-20:]
    out = _result(_tool(api, token, "suggest_passages", survey_id=sid, project_id=pid, transcript=ref, section=0,
                        passages=[{"quote": quote, "category": cat, "reason": "passt"},
                                  {"quote": "gibt es nicht im Text", "category": cat}]))
    assert out["isError"] is False and out["structuredContent"]["suggested"] == 1
    with app.app_context():
        assert db.session.get(CodingProject, pid).ai_allowed


def test_the_coding_help_stays_experimental(app, client, survey):
    """MCP concept E14: the interface is open to everyone, texts:ai (agent:data before) only with the feature "agent"."""
    _survey(app, client)
    experiments_on(client, "coding", "agent")
    token = _data_token(client)
    experiments_on(client, "coding")                                                   # "agent" switched off
    r = _result(_tool(app.test_client(), token, "list_coding_columns", survey_id=1))
    assert r["isError"] and "nicht freigeschaltet" in r["content"][0]["text"]
    from app.models import User

    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid="0000-0000-0000-001X"))
        assert "texts:ai" not in api_tokens.offered(user)
