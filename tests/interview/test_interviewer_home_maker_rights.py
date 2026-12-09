"""The interviewer's list page (/i/<code>/interviews) asks whether the link's maker may still edit the guide (the
offline mode follows the maker, app/interview/offline.py offered). 2026-12-09: on the interviewers' own address that
question read the maker's sign-in row (user_login) and organisation, which the interviewers' role may not read
(app/interviewer_grants.py FORBIDDEN): the page ended in "Hier ist etwas schiefgegangen". The tests' researcher is a
site admin, whose rights need no such read; here the maker is an ordinary account, so tests/conftest.py checks the
statements of that question against the role's list."""
from tests.interview.test_interview import make
from tests.interview.test_interviewer import add, open_link


def _ordinary_maker(app):
    app.config["ADMIN_ORCIDS"] = []  # the researcher who made the link is no site admin from here on


def test_the_list_page_opens_when_the_maker_is_no_site_admin(app, client):
    code, _sid = make(app, client)
    assert client.post(f"/guide/{code}/offline/switch", data={"on": "1"}).status_code == 302
    key = add(client, code, "Anna Becker")
    _ordinary_maker(app)
    c, r = open_link(app, code, key)
    assert r.status_code == 302
    page = c.get(f"/i/{code}/interviews")
    assert page.status_code == 200, page.data[:300]
    assert "Feldmappe" in page.get_data(as_text=True)  # the maker is still editor: the offline mode is offered


def test_a_maker_who_left_the_team_gives_no_offline_mode(app, client):
    from app.extensions import db
    from app.models import SurveyMember

    code, sid = make(app, client)
    assert client.post(f"/guide/{code}/offline/switch", data={"on": "1"}).status_code == 302
    key = add(client, code, "Anna Becker")
    _ordinary_maker(app)
    with app.app_context():
        member = db.session.scalar(db.select(SurveyMember).filter_by(survey_id=sid))
        member.role = "viewer"
        db.session.commit()
    c, _r = open_link(app, code, key)
    page = c.get(f"/i/{code}/interviews")
    assert page.status_code == 200 and "Feldmappe" not in page.get_data(as_text=True)
    assert c.get(f"/guide/{code}/offline").status_code == 404
