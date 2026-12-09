"""The brake on wrong interviewer keys (limits.allow_interviewer_try, app/interviewer_page.py start).

2026-12-09: on the interviewers' own address every attempt, also with a valid link, ended in "Zu viele Versuche"
for days. The containers there run under a role of their own (app/interviewer_grants.py) that had no right on
rate_hit; the counter was asked before the key and refuses when the database cannot count. The tests here open the
link from an address that is counted (the test client's 127.0.0.1 is not), so tests/conftest.py checks the
statements of the counter against the role's list as well."""
from app import limits
from tests.interview.test_interview import make
from tests.interview.test_interviewer import HINTS, add

OUTSIDE = {"REMOTE_ADDR": "203.0.113.7"}  # a documentation address: counted, unlike the loopback


def _post(app, code, key):
    return app.test_client().post(f"/i/{code}", data={"key": key, "hints": HINTS}, environ_base=OUTSIDE)


def test_wrong_keys_are_braked_but_a_valid_link_still_opens(app, client):
    code, _sid = make(app, client)
    key = add(client, code, "Anna Becker")
    app.config["TOKEN_TRY_LIMIT"] = 3
    for _ in range(3):
        assert _post(app, code, "falsch").status_code == 404
    braked = _post(app, code, "falsch")
    assert braked.status_code == 429 and "Zu viele Versuche" in braked.data.decode()
    opened = _post(app, code, key)  # same address, limit used up: the right key goes through
    assert opened.status_code == 302 and f"/i/{code}" in opened.headers["Location"]


def test_a_counter_that_cannot_count_does_not_lock_out_a_valid_link(app, client, monkeypatch):
    code, _sid = make(app, client)
    key = add(client, code, "Anna Becker")
    monkeypatch.setattr(limits, "_take_shared", lambda *a, **k: False)  # as with a role without rights on rate_hit
    assert _post(app, code, key).status_code == 302
    assert _post(app, code, "falsch").status_code == 429


def test_the_interviewers_role_may_count_wrong_keys():
    from app import interviewer_grants

    assert set(interviewer_grants.allowed("rate_hit")) == {"SELECT", "INSERT"}
