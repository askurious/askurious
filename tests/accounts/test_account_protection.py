"""What protects the own account and the rights of admins beyond the sign-in (security check 2026-12-13): a site admin
named in ADMIN_ORCIDS does not delete the own account, sets no forgotten password and removes no password without the
second factor; an organisation's admin signed in with a password alone acts as a member outside /org/ as well; an
invitation to join an organisation holds once."""
import re

import pytest

from app import accounts, orgs, passwords, twofactor
from app.extensions import db
from app.models import Organisation, OrganisationMember, User

ADMIN = "0000-0000-0000-001X"   # site admin (tests/conftest.py)
OTHER = "0000-0002-1825-0097"


@pytest.fixture
def strict(app):
    twofactor._tries.clear()
    app.config["ADMIN_CODE_AFTER_ORCID"] = True
    yield app
    app.config["ADMIN_CODE_AFTER_ORCID"] = False


def _as(app, orcid, name):
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={orcid}&name={name}")
    c.post("/terms/", data={"accept": "1"})
    return c


def test_a_site_admin_named_in_the_configuration_does_not_delete_the_own_account(app, client):
    with app.app_context():
        me = db.session.scalar(db.select(User).filter_by(orcid=ADMIN))
        with pytest.raises(accounts.DeleteError):
            accounts.delete(me, "self", {"confirm_data": "1"})
    page = client.post("/account/delete", data={"name": "Philipp", "confirm_data": "1"},
                       follow_redirects=True).data.decode()
    assert "Serverkonfiguration" in page
    with app.app_context():
        assert db.session.scalar(db.select(User).filter_by(orcid=ADMIN)) is not None


def test_a_forgotten_password_of_a_site_admin_needs_the_second_factor(strict, client):
    with strict.app_context():
        me = db.session.scalar(db.select(User).filter_by(orcid=ADMIN))
        passwords.login_row(me, create=True).email = "philipp@example.org"
        passwords.set_password(me, "A long unrelated sentence 7!")
        db.session.commit()
    client.get("/auth/dev-login?orcid=0000-0000-0000-001X&name=Philipp")     # fresh, with ORCID, no code given
    new = {"forgot": "1", "password": "Another quite long sentence 9?", "repeat": "Another quite long sentence 9?"}
    r = client.post("/account/password", data=new)
    assert r.status_code == 302 and "/account/second-factor/" in r.headers["Location"]
    r = client.post("/account/password/remove", data={"current": "A long unrelated sentence 7!"})
    assert r.status_code == 302 and "/account/second-factor/" in r.headers["Location"]
    with strict.app_context():
        me = db.session.scalar(db.select(User).filter_by(orcid=ADMIN))
        assert passwords.matches(me, "A long unrelated sentence 7!")       # nothing changed


def test_an_organisation_admin_signed_in_with_a_password_alone_acts_as_a_member(app, client):
    with app.app_context():
        org = Organisation(name="Institut Q")
        db.session.add(org)
        db.session.flush()
        other = User(orcid=OTHER, name="Kollegin")
        db.session.add(other)
        db.session.flush()
        orgs.add(org, other, role="admin")
        db.session.commit()
        orgs.forget()
        org_id, other_id = org.id, other.id
    from flask_login import login_user

    for via, holds in (("password", False), ("password+code", True), ("orcid", True)):
        with app.test_request_context("/"):
            from flask import session

            login_user(db.session.get(User, other_id))
            session[twofactor.SIGNED_IN_VIA] = via
            assert orgs.acts_as_org_admin(db.session.get(User, other_id), org_id) is holds, via
    with app.app_context():                     # someone else's rights (a link's maker, a job): the membership
        assert orgs.acts_as_org_admin(db.session.get(User, other_id), org_id)


def test_an_invitation_to_join_holds_once(app, client):
    from app import org_admin

    with app.app_context():
        org = Organisation(name="Institut R")
        guest = User(orcid=OTHER, name="Kollegin")
        db.session.add_all([org, guest])
        db.session.commit()
        org_id, guest_id = org.id, guest.id
    with app.test_request_context("/"):
        admin = db.session.scalar(db.select(User).filter_by(orcid=ADMIN))
        token = org_admin.join_token(db.session.get(Organisation, org_id), db.session.get(User, guest_id), admin)
    guest = _as(app, OTHER, "Kollegin")
    assert "Institut R" in guest.get(f"/org/join/{token}").data.decode()
    guest.post(f"/org/join/{token}", data={"answer": "join"})
    with app.app_context():
        orgs.forget()
        assert orgs.is_member(db.session.get(User, guest_id), org_id)
        db.session.execute(db.delete(OrganisationMember).where(OrganisationMember.org_id == org_id,
                                                               OrganisationMember.user_id == guest_id))  # removed
        db.session.commit()
        orgs.forget()
        assert not orgs.is_member(db.session.get(User, guest_id), org_id)
    page = guest.post(f"/org/join/{token}", data={"answer": "join"}, follow_redirects=True).data.decode()
    assert re.search(r"gilt nicht \(mehr\)", page)
    with app.app_context():
        orgs.forget()
        assert not orgs.is_member(db.session.get(User, guest_id), org_id)
