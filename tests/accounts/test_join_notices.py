"""The notice on the next page when someone else added a person to a group or a survey (app/join_notices.py,
app/join_notices_web.py; concept "Hinweis bei Aufnahme", E1 and E4-E6, Ralf 2026-12-02)."""
from datetime import timedelta

from app import invites, join_notices
from app.extensions import db
from app.models import MemberInvite, User, WorkGroup, WorkGroupMember, utcnow

ME = "0000-0000-0000-001X"       # Philipp, the client of tests/conftest.py
OTHER = "0000-0002-1825-0097"
NOTE = 'class="flash flash-info"'


def _as(app, orcid, name):
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={orcid}&name={name}")
    c.post("/terms/", data={"accept": "1"})
    return c


def _group(client, name="Lehrstuhl"):
    client.post("/groups/new", data={"name": name, "description": ""})
    with client.application.app_context():
        return db.session.scalar(db.select(WorkGroup.id).filter_by(name=name))


def _add(client, gid, orcid=OTHER, name="Kollegin", role="member"):
    client.post(f"/groups/{gid}/members", data={"orcid": orcid, "name": name, "role": role})


def _user(app, orcid=OTHER):
    with app.app_context():
        return db.session.scalar(db.select(User.id).filter_by(orcid=orcid))


def _display(app, orcid=OTHER):
    with app.app_context():
        return dict(db.session.scalar(db.select(User).filter_by(orcid=orcid)).display or {})


def _forget_key(app, orcid=OTHER):
    """An account from before the notice: no joins_seen in its display."""
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
        user.display = {k: v for k, v in (user.display or {}).items() if k != join_notices.SEEN}
        db.session.commit()


def test_added_to_a_group_before_the_first_sign_in_shows_once(app, client):
    gid = _group(client)
    _add(client, gid)                      # a pending account for the iD (people_keys, B2)
    other = _as(app, OTHER, "Kollegin")    # its first sign-in
    page = other.get("/groups/").data.decode()
    assert page.count(NOTE) == 1
    assert "Philipp hat Sie in die Gruppe „" in page and "Lehrstuhl</a>“ aufgenommen (Rolle „Mitglied“)." in page
    assert f'href="/groups/{gid}"' in page
    assert NOTE not in other.get("/groups/").data.decode()  # once
    assert _display(app)[join_notices.SEEN]


def test_added_to_a_survey_shows_with_its_role(app, client, survey):
    other = _as(app, OTHER, "Kollegin")
    assert NOTE not in other.get("/dashboard/").data.decode()
    client.post("/surveys/1/members", data={"orcid": OTHER, "name": "Kollegin", "role": "viewer"})
    page = other.get("/dashboard/").data.decode()
    assert page.count(NOTE) == 1
    assert "Philipp hat Sie an der Befragung „" in page and "Test</a>“ beteiligt (Rolle „Ansehen“)." in page
    assert 'href="/surveys/1"' in page
    assert NOTE not in other.get("/dashboard/").data.decode()


def test_the_notice_in_english(app, client):
    gid = _group(client)
    other = _as(app, OTHER, "Kollegin")
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        user.display = dict(user.display, lang="en")
        db.session.commit()
    _add(client, gid)
    page = other.get("/groups/").data.decode()
    assert "Philipp has added you to the group “" in page and "Lehrstuhl</a>” (role “Member”)." in page


def test_coming_in_by_oneself_shows_nothing(app, client):
    """A join link (via "link"/"leadlink") and accepting an invitation are the person's own doing (E5)."""
    gid = _group(client)
    other = _as(app, OTHER, "Kollegin")
    other.get("/groups/")
    me, uid = _user(app, ME), _user(app)
    with app.app_context():
        db.session.add(WorkGroupMember(group_id=gid, user_id=uid, name="Kollegin", invited_by_id=me, via="link"))
        db.session.commit()
    assert NOTE not in other.get("/groups/").data.decode()
    second = _group(client, "Zweite")
    with app.app_context():
        invite = MemberInvite(group_id=second, email="k@example.org", role="member", created_by_id=me,
                              token_hash="e" * 64, expires_at=utcnow() + timedelta(days=1))
        db.session.add(invite)
        db.session.commit()
        with app.test_request_context():
            goal, said = invites.join(invite, user=db.session.get(User, uid))
        assert said is None and db.session.scalar(db.select(WorkGroupMember).filter_by(group_id=second, user_id=uid))
    assert NOTE not in other.get("/groups/").data.decode()
    assert join_notices.OWN not in _display(app)  # used up with the look


def test_a_list_added_by_the_lead_counts(app, client):
    gid = _group(client)
    other = _as(app, OTHER, "Kollegin")
    other.get("/groups/")
    me, uid = _user(app, ME), _user(app)
    with app.app_context():
        db.session.add(WorkGroupMember(group_id=gid, user_id=uid, name="Kollegin", invited_by_id=me, via="list"))
        db.session.commit()
    assert other.get("/groups/").data.decode().count(NOTE) == 1


def test_an_account_from_before_sees_nothing_then_what_comes(app, client):
    gid = _group(client)
    other = _as(app, OTHER, "Kollegin")
    _forget_key(app)
    _add(client, gid)                      # before the deploy, as it were
    assert NOTE not in other.get("/groups/").data.decode()
    assert _display(app)[join_notices.SEEN]  # set now
    second = _group(client, "Zweite")
    _add(client, second)
    page = other.get("/groups/").data.decode()
    assert page.count(NOTE) == 1 and "Zweite</a>“ aufgenommen" in page and "Lehrstuhl</a>“ aufgenommen" not in page


def test_a_pending_account_from_before_hears_of_it_at_its_first_sign_in(app, client):
    gid = _group(client)
    _add(client, gid)
    _forget_key(app)                       # kept pending since before the notice existed
    other = _as(app, OTHER, "Kollegin")
    assert other.get("/groups/").data.decode().count(NOTE) == 1


def test_several_in_one_message(app, client, survey):
    other = _as(app, OTHER, "Kollegin")
    other.get("/groups/")
    for name in ("A-Gruppe", "B-Gruppe", "C-Gruppe"):
        _add(client, _group(client, name))
    client.post("/surveys/1/members", data={"orcid": OTHER, "name": "Kollegin", "role": "editor"})
    page = other.get("/groups/").data.decode()
    assert page.count(NOTE) == 1
    assert "A-Gruppe</a>" in page and "B-Gruppe</a>" in page and "C-Gruppe</a>" in page
    assert "Außerdem 1 weitere." in page and "Test</a>" not in page


def test_not_for_what_a_script_fetches_nor_for_my_own_additions(app, client):
    gid = _group(client)                   # Philipp is lead by his own doing: nothing for him
    assert NOTE not in client.get("/groups/").data.decode()
    other = _as(app, OTHER, "Kollegin")
    other.get("/groups/")
    _add(client, gid)
    other.get("/groups/", headers={"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"})
    other.get("/groups/?embed=1")
    assert other.get("/groups/").data.decode().count(NOTE) == 1


def test_the_marks_are_no_look_of_the_page(app):
    """display.attributes: an account with only the marks keeps the brand's look (no data-mode)."""
    from app import display

    class Person:
        is_authenticated = True
        display = {"lang": "en", join_notices.SEEN: "2026-12-02T10:00:00", join_notices.OWN: ["g1"], "mail_notices": False}

    with app.test_request_context():
        assert "data-mode" not in display.attributes(Person())
        assert display.kept(Person(), {"mode": "dark"}) == dict(Person.display, mode="dark")
