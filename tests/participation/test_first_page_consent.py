"""The first page with the consent, sent without agreeing (security check 2026-12-13): nothing is stored, neither the
participation nor its URL parameters or paradata; the page comes again with its note. Agreeing then stores it."""
from app.extensions import db
from app.models import Response
from tests.participation.test_participate import build, consent_form, uid


def _count(app):
    with app.app_context():
        return db.session.scalar(db.select(db.func.count(Response.id)))


def test_next_without_the_consent_stores_nothing(app, client, survey):
    build(client)
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    code = uid(app)
    p = app.test_client()
    p.get(f"/s/{code}?ref=abc")
    r = p.post(f"/s/{code}", data={"nav": "next"})
    assert r.status_code == 200 and "Bitte wählen Sie eine der beiden Möglichkeiten" in r.get_data(as_text=True)
    assert _count(app) == 0
    p.post(f"/s/{code}", data=consent_form())
    assert _count(app) == 1
