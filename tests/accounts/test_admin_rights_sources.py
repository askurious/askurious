"""Where the rights of admins come from (security review 2026-12-06): a site admin is whoever ADMIN_ORCIDS names, never
the column User.is_admin a browser sign-in brings in step; an organisation's admin hands a researcher a one-time link
only by mail, or on the screen only for an account without a password yet; pages that lead on to another address of
a survey say nothing before the sign-in and the role; the agent interface opens no session cookie."""
from app import api_tokens, orgs
from app.extensions import db
from app.models import AccountSupervisor, Organisation, Survey, User
from tests.accounts.test_org_boundary import ADMIN_X, _local, _orgs
from tests.accounts.test_org_reset_requests import MAIL, _person
from tests.accounts.test_organisations import OTHER, _as, _org_with_admin
from tests.conftest import mail_on

ME = "0000-0000-0000-001X"  # the site admin of the test configuration


def _me(app):
    return db.session.scalar(db.select(User).filter_by(orcid=ME))


def test_the_list_decides_not_the_column(app, client, monkeypatch):
    with app.app_context():
        me = _me(app)
        assert me.is_admin and orgs.site_admin(me) and api_tokens.monitors(me)
        monkeypatch.setitem(app.config, "ADMIN_ORCIDS", [])
        assert me.is_admin  # nothing signed in since
        assert not orgs.site_admin(me) and not api_tokens.monitors(me)
        orgs.sync_site_admins()  # at the start of the server
        assert not db.session.get(User, me.id).is_admin
        monkeypatch.setitem(app.config, "ADMIN_ORCIDS", [ME])
        orgs.sync_site_admins()
        assert db.session.get(User, me.id).is_admin


def test_an_organisation_admin_gets_no_link_for_an_account_with_a_password_unasked(app, client, monkeypatch):
    monkeypatch.setattr("app.notify.slack", lambda text, blocks=None: None)
    org_id, _ = _org_with_admin(app, client)
    admin = _as(app, OTHER, "Kollegin")
    uid = _person(app, admin, org_id)  # has a password
    base = f"/org/{org_id}/people/{uid}"
    page = admin.get(base).data.decode()
    # without mail no link for an account with a password: the site admins hand it out (app/org_admin.py, link_way)
    assert 'name="action" value="link"' not in page and "nur über die Admins der Plattform" in page
    r = admin.post(base, data={"action": "link"})
    assert r.status_code == 302 and "/auth/password/" not in admin.get(base).data.decode()
    # with mail: the link goes to the account's address and is never shown
    sent = mail_on(app)
    assert "Einmal-Link per E-Mail schicken" in admin.get(base).data.decode()
    r = admin.post(base, data={"action": "link"}, follow_redirects=True)
    page = r.data.decode()
    assert "/auth/password/" not in page and "per E-Mail an" in page
    assert [m for m in sent if MAIL in str(m) and "/auth/password/" in str(m)]


def test_a_new_account_without_a_password_gets_its_link_once(app, client):
    ids, c = _orgs(app)
    uid = _local(app, "Neu", "neu@example.org", home=ids["x"])
    base = f"/org/{ids['x']}/people/{uid}"
    assert c[ADMIN_X].post(base, data={"action": "link"}).status_code == 302
    assert "/auth/password/" in c[ADMIN_X].get(base).data.decode()
    assert "/auth/password/" not in c[ADMIN_X].get(base).data.decode()  # a reload shows and makes nothing


def test_a_supervision_beyond_the_organisation_is_a_role_outside(app, client):
    ids, _ = _orgs(app)
    student = _local(app, "Studi", "studi@example.org", home=ids["x"])
    with app.app_context():
        x = db.session.get(Organisation, ids["x"])
        assert orgs.outside_roles(db.session.get(User, student), x) == set()
        db.session.add(AccountSupervisor(user_id=student, supervisor_id=ids["admin_y"]))  # at home among the guests
        db.session.commit()
        orgs.forget()
        assert orgs.outside_roles(db.session.get(User, student), x) == {"supervision"}


def test_no_code_of_a_survey_before_the_sign_in_and_the_role(app, client, survey):
    with app.app_context():
        s = db.session.get(Survey, survey)
        s.live = {}
        db.session.commit()
        code = s.code
    stranger = app.test_client()
    r = stranger.get(f"/surveys/{survey}")
    assert "/settings" not in (r.headers.get("Location") or "")  # to the sign-in, no code of the survey
    other = _as(app, OTHER, "Kollegin")
    r = other.get(f"/surveys/{survey}")
    assert r.status_code == 404 and "/settings" not in (r.headers.get("Location") or "")
    r = client.get(f"/surveys/{survey}")  # the own survey still leads on
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/{code}/settings")


def test_a_missing_right_leads_back_only_to_this_site(app, client, survey):
    from app.models import SurveyMember

    viewer = _as(app, OTHER, "Kollegin")
    with app.app_context():
        other = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        db.session.add(SurveyMember(survey_id=survey, user_id=other.id, name="Kollegin", role="viewer"))
        db.session.commit()
    r = viewer.post(f"/surveys/{survey}/publications", headers={"Referer": "https://evil.example/x"})
    assert r.status_code == 302 and "evil.example" not in r.headers["Location"]
    r = viewer.post(f"/surveys/{survey}/publications", headers={"Referer": f"http://localhost/surveys/{survey}/data"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/surveys/{survey}/data")


def test_the_agent_interface_opens_no_session(app, client):
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401 and "Set-Cookie" not in r.headers
