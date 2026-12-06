"""Requests "Passwort vergessen?" without e-mail reach the admins of the person's organisation too (Ralf 2026-12-04):
Verwaltung > Personen lists those of the accounts the admin manages, with the number on the tab, a one-time link and
"Erledigt"; other organisations and accounts the admin does not manage stay with the site admins."""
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
    # the account has a password and no mail goes out: the platform admins reset it, never a link on this screen
    assert "Vergessliche Person" in box and MAIL in box and "Einmal-Link erzeugen" not in box
    assert "setzen die Admins der Plattform zurück" in box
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
    # asked again: an organisation's admin gets no link that signs in as the person (they see no survey content)
    app.test_client().post("/auth/forgot-password", data={"email": MAIL})
    assert _requested(app) is not None
    page = admin.post(f"/org/{org_id}/people/{uid}", data={"action": "link"}, follow_redirects=True).data.decode()
    assert "/auth/password/" not in page and "setzen es die Admins der Plattform zurück" in page
    assert _requested(app) is not None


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
