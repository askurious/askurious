"""An entry the diary app sent offline ends like one sent online: a complete one at once, one left for review once it
is accepted (runtime.settle_end; design pattern review 2026-12-18, E8). Before, only the flow fired the webhook
"response.completed" and closed a survey with a full sample; offline entries set the status and nothing else."""
import pytest

from app import lifecycle, webhooks
from app.extensions import db
from app.models import Response, Survey
from tests.diary.test_diary_integrity import _kept_page, _offline, _rating_field
from tests.diary.test_offline_review_cases import _latest, _ms, _receipt_at, _review_case, _setup


@pytest.fixture()
def ended(monkeypatch):
    seen = {"fired": [], "closed": []}
    monkeypatch.setattr(webhooks, "fire", lambda survey, event: seen["fired"].append((survey.id, event)))
    monkeypatch.setattr(lifecycle, "close_if_sample_complete", lambda survey: seen["closed"].append(survey.id))
    return seen


def test_a_complete_offline_entry_ends_like_one_sent_online(app, client, ended):
    phone, secret, due = _setup(app, client)
    version, field = _kept_page(app, phone, secret, fetched_hours_ago=0), _rating_field(app)
    started = _ms(_receipt_at(app))
    ended["fired"].clear(), ended["closed"].clear()  # the setup's own entries in the flow
    sent = _offline(phone, secret, version, field, due, started)
    assert sent.status_code == 200 and sent.json["status"] == "stored", sent.json
    assert ended == {"fired": [(1, "response.completed")], "closed": [1]}


def test_a_review_case_ends_only_when_it_is_accepted(app, client, ended):
    phone, secret, due = _setup(app, client, minutes_ago=90, expires=60)
    version, field = _kept_page(app, phone, secret, fetched_hours_ago=2), _rating_field(app)
    ended["fired"].clear(), ended["closed"].clear()  # the setup's own entries in the flow
    sent = _offline(phone, secret, version, field, due, due + 60_000, form={field: ["999"]})
    assert sent.status_code == 200 and sent.json["status"] == "review", sent.json
    assert ended == {"fired": [], "closed": []}
    with app.app_context():
        rid = _latest().id
    client.post("/diary/1/offline-reviews", data={"response": rid, field: "4", "clarification": "Typo, meant 4."})
    with app.app_context():
        assert db.session.get(Response, rid).status == Response.COMPLETED
    assert ended == {"fired": [(1, "response.completed")], "closed": [1]}


def test_an_accepted_entry_closes_a_full_sample(app, client):
    """Without the stand-ins: the accepted entry fills the sample of a survey that takes one answer."""
    _phone, _secret, _due, field = _review_case(app, client)
    with app.app_context():
        survey = db.session.get(Survey, 1)
        survey.max_responses = 1
        db.session.commit()
        rid = _latest().id
    client.post("/diary/1/offline-reviews", data={"response": rid, field: "4", "clarification": "Typo, meant 4."})
    with app.app_context():
        assert db.session.get(Response, rid).status == Response.COMPLETED
        assert db.session.get(Survey, 1).status != Survey.RUNNING
