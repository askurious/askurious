"""Repeating a writing call safely (app/api_tokens.py, Idempotency-Key / idempotency_key; API concept E4): the same key
from the same token within a day gives the first answer again without changing anything twice, another call under the
same key is refused, and what is stored holds no key shown once and goes after a day."""
from datetime import timedelta

from app import api_tokens
from app.extensions import db
from app.models import Block, IdempotencyKey, utcnow
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token
from tests.privacy.test_webhooks_oauth import URL


def _blocks(app):
    with app.app_context():
        return db.session.scalar(db.select(db.func.count(Block.id)))


def _post(api, token, body, key):
    return api.post("/api/v1/surveys/1/blocks", json=body,
                    headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key})


def test_the_same_key_gives_the_first_answer_again(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    before = _blocks(app)
    first = _post(api, token, {"title": "Einmal"}, "k-1")
    again = _post(api, token, {"title": "Einmal"}, "k-1")
    assert first.status_code == 201 and again.status_code == 201
    assert again.get_json() == {**first.get_json(), "replayed": True} and "replayed" not in first.get_json()
    assert _blocks(app) == before + 1                                       # made once
    other = _post(api, token, {"title": "Anders"}, "k-1")
    assert other.status_code == 422 and "anderen Aufruf" in other.get_json()["detail"]
    assert _post(api, token, {"title": "Einmal"}, "k-2").status_code == 201  # a new key: a new change
    second = _token(client, ["surveys:read", "surveys:write"])
    assert "replayed" not in _post(api, second, {"title": "Einmal"}, "k-1").get_json()   # keys are per token
    assert _blocks(app) == before + 3
    assert _post(api, token, {"title": "x"}, "y" * 300).status_code == 422


def test_through_mcp_and_without_a_key_shown_once(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    one = _result(_tool(api, token, "add_webhook", survey_id=1, url=URL, events=["quota.full"] if False else
                        ["response.completed"], idempotency_key="hook"))["structuredContent"]
    two = _result(_tool(api, token, "add_webhook", survey_id=1, url=URL, events=["response.completed"],
                        idempotency_key="hook"))["structuredContent"]
    assert one["secret"].startswith("whsec_") and two["replayed"] is True and two["secret"] == ""
    assert two["webhook_id"] == one["webhook_id"]
    with app.app_context():
        stored = db.session.scalar(db.select(IdempotencyKey))
        assert "whsec_" not in stored.answer and stored.token.startswith("p") and "hook" not in stored.key_hash


def test_a_dry_run_and_a_refusal_store_nothing(app, client, survey):
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    tried = _result(_tool(api, token, "add_block", survey_id=1, title="Probe", dry_run=True, idempotency_key="d"))
    assert tried["structuredContent"]["dry_run"] is True
    refused = _result(_tool(api, token, "add_item", survey_id=1, block_id=2, type="consent", idempotency_key="r"))
    assert refused["isError"]
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(IdempotencyKey.id))) == 0


def test_the_answers_go_after_a_day(app, survey):
    with app.app_context():
        db.session.add(IdempotencyKey(token="p1", key_hash="a" * 64, request_hash="b" * 64, answer="{}",
                                      created_at=utcnow() - timedelta(hours=25)))
        db.session.add(IdempotencyKey(token="p1", key_hash="c" * 64, request_hash="b" * 64, answer="{}"))
        db.session.commit()
        assert api_tokens.sweep_answers() == 1
        assert db.session.scalar(db.select(db.func.count(IdempotencyKey.id))) == 1


def test_the_header_is_described(app, client, survey):
    spec = app.test_client().get("/api/v1/openapi.json").get_json()
    params = spec["paths"]["/surveys/{survey_id}/blocks"]["post"]["parameters"]
    assert any(p["name"] == "Idempotency-Key" and p["in"] == "header" for p in params)


def test_a_key_another_request_holds_changes_nothing(app, client, survey):
    """Security check 2026-12-13: the key is taken before the call runs. A second request with the same key while the
    first still runs changes nothing and is told so; a key left by a call that broke off is free after a while."""
    api = app.test_client()
    token = _token(client, ["surveys:read", "surveys:write"])
    with app.app_context():
        row = db.session.scalar(db.select(api_tokens.ApiToken).order_by(api_tokens.ApiToken.id.desc()))
        name = f"p{row.id}"
        digest = api_tokens.call_digest("add_block", {"survey_id": 1, "title": "Gleich"})
        assert api_tokens.claim(name, "same", digest) and not api_tokens.claim(name, "same", digest)
        db.session.commit()
    before = _blocks(app)
    got = _result(_tool(api, token, "add_block", survey_id=1, title="Gleich", idempotency_key="same"))
    assert got["isError"] and "läuft noch" in got["content"][0]["text"] and _blocks(app) == before
    with app.app_context():
        db.session.execute(db.update(IdempotencyKey).values(created_at=utcnow() - timedelta(minutes=11)))
        db.session.commit()
    got = _result(_tool(api, token, "add_block", survey_id=1, title="Gleich", idempotency_key="same"))
    assert not got["isError"] and _blocks(app) == before + 1
