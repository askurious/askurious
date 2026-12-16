"""An organisation asks every account at home there for a second factor (Organisation.factor_required,
orgs.factor_required; Ralf 2026-12-16, off by default; security check 2026-12-16, E3): a password alone no longer
signs in, a browser signed in without a code sets one up first, the factor cannot be switched off, and an ORCID
sign-in stays enough."""
import re
import time

import pytest

from app import limits, orgs, passwords, twofactor
from app.extensions import db
from app.models import Organisation, User
from tests.accounts.test_passwords import GOOD
from tests.conftest import allow

ANNA = "0000-0002-1825-0097"       # member with a password
ORG_ADMIN = "0000-0000-0000-0239"  # admin of the organisation
MAIL = "anna@example.org"


@pytest.fixture(autouse=True)
def _clean():
    limits._fallback.clear()
    twofactor._tries.clear()
    yield
    twofactor._tries.clear()


def _user(orcid):
    return db.session.scalar(db.select(User).filter_by(orcid=orcid))


def _main():
    return db.session.scalar(db.select(Organisation).filter_by(key=orgs.MAIN))


def _member_with_password(app):
    allow(app, ANNA, ORG_ADMIN, keep=True)
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={ANNA}&name=Anna")
    c.post("/terms/", data={"accept": "1"})
    with app.app_context():
        anna = _user(ANNA)
        passwords.login_row(anna, create=True).email = MAIL
        passwords.set_password(anna, GOOD)
        db.session.commit()


def _required(app, on=True):
    with app.app_context():
        _main().factor_required = on
        db.session.commit()
        orgs.forget()


def _password_client(app):
    c = app.test_client()
    r = c.post("/auth/sign-in", data={"email": MAIL, "password": GOOD})
    return c, r


def _setup(client):
    page = client.get("/account/second-factor/set-up").data.decode()
    secret = re.search(r"Schlüssel: <code>([A-Z2-7]+)</code>", page).group(1)
    client.post("/account/second-factor/set-up", data={"code": twofactor.code_at(secret, int(time.time() // 30)),
                                                       "next": "/dashboard/"})
    return secret


def test_off_by_default_a_password_signs_in(app, client):
    _member_with_password(app)
    with app.app_context():
        assert _main().factor_required is False
    c, r = _password_client(app)
    assert r.status_code == 302 and "/auth/sign-in/code" not in r.headers["Location"]
    assert c.get("/dashboard/").status_code == 200


def test_a_password_alone_no_longer_signs_in(app, client):
    _member_with_password(app)
    _required(app)
    c, r = _password_client(app)
    assert r.status_code == 401 and "Ihre Organisation verlangt" in r.data.decode()
    assert c.get("/dashboard/").status_code in (302, 401)


def test_a_browser_signed_in_before_sets_the_factor_up_first(app, client):
    _member_with_password(app)
    c, _ = _password_client(app)
    _required(app)
    r = c.get("/dashboard/")
    assert r.status_code == 302 and "/account/second-factor/set-up" in r.headers["Location"]
    assert c.get("/account/second-factor/set-up").status_code == 200       # the way out stays open
    _setup(c)
    assert c.get("/dashboard/").status_code == 200                         # the code given, on as before
    # with the factor set up, the password asks for the code as for every account with one
    other, r = _password_client(app)
    assert r.status_code == 302 and r.headers["Location"].endswith("/auth/sign-in/code")


def test_an_orcid_sign_in_is_enough(app, client):
    _member_with_password(app)
    _required(app)
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={ANNA}&name=Anna")
    assert c.get("/dashboard/").status_code == 200


def test_the_factor_cannot_be_switched_off(app, client):
    _member_with_password(app)
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={ANNA}&name=Anna")
    secret = _setup(c)
    _required(app)
    assert "lässt sich deshalb nicht ausschalten" in c.get("/account/").data.decode()
    c.post("/account/second-factor/off", data={"code": twofactor.code_at(secret, int(time.time() // 30) + 1)})
    with app.app_context():
        assert twofactor.enabled(_user(ANNA))


def test_the_organisation_admins_switch_it(app, client):
    from tests.accounts.test_organisations import _org_with_admin

    _member_with_password(app)
    with app.app_context():
        assert orgs.factor_missing(_main()) == 1                    # Anna: password, no factor
    org_id, _ = _org_with_admin(app, client, admin_orcid=ORG_ADMIN, name="Olga")
    admin = app.test_client()
    admin.get(f"/auth/dev-login?orcid={ORG_ADMIN}&name=Olga")
    page = admin.get(f"/org/{org_id}/people").data.decode()
    assert 'id="zweiter-faktor"' in page and 'name="required"' in page
    admin.post(f"/org/{org_id}/people/second-factor", data={"required": "1"})
    with app.app_context():
        assert db.session.get(Organisation, org_id).factor_required is True
        assert _main().factor_required is False                              # only this organisation
    admin.post(f"/org/{org_id}/people/second-factor", data={})
    with app.app_context():
        assert db.session.get(Organisation, org_id).factor_required is False
    member = app.test_client()
    member.get(f"/auth/dev-login?orcid={ANNA}&name=Anna")
    assert member.post(f"/org/{org_id}/people/second-factor", data={"required": "1"}).status_code == 404
    with app.app_context():
        assert db.session.get(Organisation, org_id).factor_required is False
