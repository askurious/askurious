"""Requests "Passwort vergessen?" without e-mail reach the admins of the person's organisation too (Ralf 2026-12-04):
Verwaltung > Personen lists those of the accounts the admin manages, with the number on the tab, a one-time link and
"Erledigt"; other organisations and accounts the admin does not manage stay with the site admins."""
import re
from datetime import datetime, timedelta

from app import passwords
from app.extensions import db
from app.models import Organisation, OrganisationMember, User, UserLogin
from tests.accounts.test_organisations import OTHER, THIRD, _as, _org_with_admin
from tests.conftest import allow

MAIL = "vergessen@example.org"


def _person(app, admin, org_id):
    r = admin.post(f"/org/{org_id}/people/new", data={"name": "Vergessliche Person", "email": MAIL,
                                                      "valid_mode": "type"})
    assert r.status_code == 302
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(name="Vergessliche Person"))
        passwords.set_password(user, "ein ganz langer guter Satz")
        db.session.commit()
        return user.id


def _requested(app):
    with app.app_context():
        return db.session.scalar(db.select(UserLogin.reset_requested_at).filter_by(email=MAIL))


def test_the_organisation_admin_sees_and_answers_a_request(app, client, monkeypatch):
    monkeypatch.setattr("app.notify.slack", lambda text, blocks=None: None)
    org_id, _ = _org_with_admin(app, client)
    admin = _as(app, OTHER, "Kollegin")
    uid = _person(app, admin, org_id)
    page = admin.get(f"/org/{org_id}/people").data.decode()
    assert 'id="passwort-anfragen"' not in page
    answer = app.test_client().post("/auth/forgot-password", data={"email": MAIL}, follow_redirects=True).data.decode()
    assert "Admins Ihrer Organisation und der Plattform" in answer
    assert _requested(app) is not None
    page = admin.get(f"/org/{org_id}/people").data.decode()
    box = page.split('id="passwort-anfragen"')[1].split("</section>")[0]
    # the account has a password and no mail goes out: a link only for this open request of the person
    assert "Vergessliche Person" in box and MAIL in box and "Einmal-Link erzeugen" in box
    assert 'title="Anfragen „Passwort vergessen?“">1</span>' in page                   # the number on the tab
    assert 'href="#passwort-anfragen"' in page.split('id="personen"')[1]                  # the mark in the list
    assert "angefragt am" in admin.get(f"/org/{org_id}/people/{uid}").data.decode()
    # the site admins still see it
    assert 'id="passwort-anfragen"' in client.get("/admin/people").data.decode()
    # "Erledigt" closes it without a link and leads back to the list
    r = admin.post(f"/org/{org_id}/people/{uid}", data={"action": "request_done", "back": "list"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/org/{org_id}/people")
    assert _requested(app) is None
    assert 'id="passwort-anfragen"' not in admin.get(f"/org/{org_id}/people").data.decode()
    # no open request: no link for an account with a password
    page = admin.post(f"/org/{org_id}/people/{uid}", data={"action": "link"}, follow_redirects=True).data.decode()
    assert "/auth/password/" not in page and "solange die Person" in page
    # asked again: the link appears once, answers the request, is logged and the person is told (Ralf 2026-12-06)
    app.test_client().post("/auth/forgot-password", data={"email": MAIL})
    assert _requested(app) is not None
    page = admin.post(f"/org/{org_id}/people/{uid}", data={"action": "link"}, follow_redirects=True).data.decode()
    assert "/auth/password/" in page and _requested(app) is None
    # whoever uses the link sees the notice and cannot take it away: the next sign-in of the person shows it again
    token = re.search(r"/auth/password/([A-Za-z0-9_.\-]+)", page).group(1)
    used = app.test_client()
    new = {"password": "noch ein ganz langer guter Satz", "repeat": "noch ein ganz langer guter Satz"}
    used.post(f"/auth/password/{token}", data=new)
    used.post("/terms/", data={"accept": "1"})                                           # a new account: the terms first
    assert "einen Einmal-Link" in used.get("/dashboard/", follow_redirects=True).data.decode()
    assert "einen Einmal-Link" not in used.get("/dashboard/", follow_redirects=True).data.decode()  # once a sign-in
    person = app.test_client()
    person.post("/auth/sign-in", data={"email": MAIL, "password": new["password"]})
    assert "einen Einmal-Link" in person.get("/dashboard/", follow_redirects=True).data.decode()
    from app import join_notices

    with app.app_context():
        person = db.session.get(User, uid)
        text, mark = join_notices.reset_notice(person)
        assert "Kollegin" in text and "einen Einmal-Link für dein Passwort erzeugt" in text
        assert join_notices.reset_notice(person, shown=mark) == (None, mark)           # once per sign-in
        assert join_notices.reset_notice(person)[0] == text                            # the next sign-in sees it again
        later = datetime.utcnow() + timedelta(days=join_notices.RESET_DAYS + 1)
        assert join_notices.reset_notice(person, now=later) == (None, None)             # after its days it goes
        assert join_notices.RESET not in person.display


def test_no_request_of_an_account_the_admin_does_not_manage(app, client, monkeypatch):
    monkeypatch.setattr("app.notify.slack", lambda text, blocks=None: None)
    org_id, _ = _org_with_admin(app, client)
    admin = _as(app, OTHER, "Kollegin")
    _person(app, admin, org_id)
    app.test_client().post("/auth/forgot-password", data={"email": MAIL})
    assert _requested(app) is not None
    # an admin of another organisation sees nothing of it
    allow(app, THIRD, keep=True)
    stranger = _as(app, THIRD, "Fremde")
    with app.app_context():
        org = Organisation(name="Fremde Org")
        db.session.add(org)
        db.session.flush()
        user_id = db.session.scalar(db.select(User.id).filter_by(orcid=THIRD))
        db.session.add(OrganisationMember(org_id=org.id, user_id=user_id, role="admin"))
        db.session.commit()
        other_org = org.id
    r = stranger.get(f"/org/{other_org}/people")
    page = r.data.decode()
    assert r.status_code == 200 and 'id="personen"' in page
    assert 'id="passwort-anfragen"' not in page and "Vergessliche Person" not in page
    with app.app_context():
        uid = db.session.scalar(db.select(User.id).filter_by(name="Vergessliche Person"))
    assert stranger.post(f"/org/{other_org}/people/{uid}", data={"action": "request_done"}).status_code == 404
    assert _requested(app) is not None
