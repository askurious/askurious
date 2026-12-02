"""Admins of an organisation appoint admins among its people and take the role back (Ralf 2026-12-02; until then only
platform admins did, Administration > Organisationen): only in their own organisation, never for themselves, never for
a platform admin's account, and the last admin stays (orgs.admin_change_refusal)."""
from app import orgs
from app.extensions import db
from app.models import Organisation, OrganisationMember, User
from tests.accounts.test_organisations import FIFTH, FOURTH, ME, OTHER, THIRD, _as, _org_with_admin
from tests.conftest import allow


def _setup(app, client):
    """An organisation (its only admin OTHER) with THIRD at home there, and FOURTH in no organisation of it."""
    org_id, _ = _org_with_admin(app, client)
    allow(app, THIRD, FOURTH, keep=True)
    _as(app, THIRD, "Dritte")
    _as(app, FOURTH, "Vierte")
    with app.app_context():
        orgs.add(db.session.get(Organisation, org_id), THIRD, home=True)
        me = db.session.scalar(db.select(User.id).filter_by(orcid=ME))  # led the group too: OTHER stays the one admin
        orgs.row_of(org_id, me).role = "member"
        db.session.commit()
        ids = {o: db.session.scalar(db.select(User.id).filter_by(orcid=o)) for o in (OTHER, THIRD, FOURTH)}
    return org_id, ids


def _role(app, org_id, user_id):
    with app.app_context():
        row = orgs.row_of(org_id, user_id)
        return row.role if row is not None else None


def test_an_admin_makes_a_member_admin_and_takes_it_back(app, client):
    org_id, ids = _setup(app, client)
    other = _as(app, OTHER, "Kollegin")
    page = other.get(f"/org/{org_id}/people").data.decode()
    assert f'action="/org/{org_id}/people/admin"' in page and 'title="Zum Admin machen"' in page
    assert "zum Admin der Organisation machen?" in page                                   # asked in a dialog first
    r = other.post(f"/org/{org_id}/people/admin", data={"action": "admin", "user_id": ids[THIRD]})
    assert r.status_code == 302 and r.headers["Location"].endswith("#personen")
    assert _role(app, org_id, ids[THIRD]) == "admin"
    third = _as(app, THIRD, "Dritte")
    assert third.get(f"/org/{org_id}/people").status_code == 200                           # reaches Verwaltung now
    # the new admin takes the first one's role back; the person stays a member
    page = third.get(f"/org/{org_id}/people").data.decode()
    assert 'title="Adminrechte entziehen"' in page
    third.post(f"/org/{org_id}/people/admin", data={"action": "member", "user_id": ids[OTHER]})
    assert _role(app, org_id, ids[OTHER]) == "member"
    assert other.get(f"/org/{org_id}/people").status_code == 404


def test_not_oneself_not_outside_and_not_the_last_admin(app, client):
    org_id, ids = _setup(app, client)
    other = _as(app, OTHER, "Kollegin")
    page = other.post(f"/org/{org_id}/people/admin", data={"action": "member", "user_id": ids[OTHER]},
                      follow_redirects=True).data.decode()
    assert "Die eigenen Adminrechte entzieht ein anderer Admin" in page
    assert _role(app, org_id, ids[OTHER]) == "admin"
    # someone outside the organisation is not made its admin
    other.post(f"/org/{org_id}/people/admin", data={"action": "admin", "user_id": ids[FOURTH]})
    assert _role(app, org_id, ids[FOURTH]) is None
    # a member does not appoint anyone (no Verwaltung at all)
    third = _as(app, THIRD, "Dritte")
    assert third.post(f"/org/{org_id}/people/admin", data={"action": "admin", "user_id": ids[THIRD]}).status_code == 404
    assert _role(app, org_id, ids[THIRD]) == "member"
    with app.app_context():
        org = db.session.get(Organisation, org_id)
        me = db.session.scalar(db.select(User).filter_by(orcid=ME))
        target = db.session.get(User, ids[OTHER])
        assert "letzte Admin" in orgs.admin_change_refusal(me, target, org, False)   # even for a platform admin here
        # not the role of a platform admin's account
        orgs.add(org, me, role="admin")
        db.session.commit()
        assert "Admin der Plattform" in orgs.admin_change_refusal(target, me, org, False)


def test_another_organisations_admin_cannot_appoint_here(app, client):
    org_id, ids = _setup(app, client)
    allow(app, FIFTH, keep=True)
    fifth = _as(app, FIFTH, "Fünfte")
    with app.app_context():
        elsewhere = Organisation(name="Anderswo")
        db.session.add(elsewhere)
        db.session.flush()
        orgs.add(elsewhere, FIFTH, role="admin", home=True)
        db.session.commit()
    r = fifth.post(f"/org/{org_id}/people/admin", data={"action": "admin", "user_id": ids[THIRD]})
    assert r.status_code == 404
    assert _role(app, org_id, ids[THIRD]) == "member"
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(OrganisationMember.id)).filter_by(
            org_id=org_id, role="admin")) == 1
