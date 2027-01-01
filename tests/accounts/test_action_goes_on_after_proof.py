"""A token was to be made, the app asked for the code, and afterwards the person stood on another page with no token
(2027-01-01). A form stopped for a fresh sign-in or a code is now sent again once the proof is given
(accounts_web.hold, accounts.resume)."""
import html
import json
import re
import time

from app import accounts
from app.extensions import db
from app.models import User


def _stale(client):
    with client.session_transaction() as s:
        s["signed_in_at"] = time.time() - accounts.FRESH_SECONDS - 5


def _fresh_again(client):
    with client.session_transaction() as s:
        s["signed_in_at"] = time.time()


def _onward(response):
    found = re.search(r"next=([^&]*continue[^&]*)", response.headers["Location"])
    assert found, response.headers["Location"]
    return found.group(1).replace("%2F", "/")


def _send_again(client, address):
    page = client.get(address).data.decode()
    form = re.search(r'<form method="post" action="([^"]*)" class="stack"( data-resume)?>(.*?)</form>', page, re.S)
    fields = [(html.unescape(k), html.unescape(v)) for k, v in
              re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', form.group(3))]
    data = {}
    for name, value in fields:
        data.setdefault(name, []).append(value)
    return form, data


def _people(app, name):
    with app.app_context():
        return db.session.scalar(db.select(db.func.count()).select_from(User).filter_by(name=name))


def test_the_action_is_carried_out_after_the_fresh_sign_in(app, client):
    _stale(client)
    r = client.post("/admin/accounts/new", data={"name": "Gast Person", "email": "gast@example.org"})
    onward = _onward(r)
    assert _people(app, "Gast Person") == 0
    with client.session_transaction() as s:
        assert "gast@example.org" not in s[accounts.RESUME_KEY]       # encrypted in the cookie
        assert accounts.REFILL_KEY not in s
    _fresh_again(client)
    form, data = _send_again(client, onward)
    assert form.group(2) and form.group(1) == "/admin/accounts/new"   # sent by itself
    client.post(form.group(1), data=data)
    assert _people(app, "Gast Person") == 1
    assert client.get(onward).status_code == 302                      # only once


def test_without_the_fresh_sign_in_nothing_is_sent_by_itself(app, client):
    _stale(client)
    onward = _onward(client.post("/admin/accounts/new", data={"name": "Gast", "email": "gast@example.org"}))
    form, _ = _send_again(client, onward)
    assert form.group(2) is None


def test_another_address_or_a_late_return_sends_nothing(app, client):
    from app import secrets_box

    _stale(client)
    onward = _onward(client.post("/admin/accounts/new", data={"name": "Gast", "email": "gast@example.org"}))
    assert client.get("/account/continue/other").status_code == 302
    with app.test_request_context(), client.session_transaction() as s:
        entry = json.loads(secrets_box.decrypt(s[accounts.RESUME_KEY]))
        entry["at"] = time.time() - accounts.FRESH_SECONDS - 5
        s[accounts.RESUME_KEY] = secrets_box.encrypt(json.dumps(entry))
    assert client.get(onward).status_code == 302


def test_a_form_with_a_password_is_not_kept_for_sending_again(app, client):
    _stale(client)
    r = client.post("/admin/accounts/new",
                    data={"name": "Gast", "email": "gast@example.org", "password": "geheim-geheim"})
    assert "continue" not in r.headers["Location"]
    with client.session_transaction() as s:
        assert accounts.RESUME_KEY not in s and accounts.REFILL_KEY in s


def test_a_token_is_made_after_the_code(app, client):
    """The case as reported: the token asks for a code of the second factor, and then it is there."""
    from app import secrets_box, twofactor
    from app.models import ApiToken

    secret = twofactor.new_secret()
    with app.app_context():
        user = db.session.get(User, 1)
        twofactor._row(user, create=True).totp_box = secrets_box.encrypt(secret)
        db.session.commit()
    app.config["ADMIN_CODE_AFTER_ORCID"] = True
    with client.session_transaction() as s:
        s.pop("totp_ok", None)
    sent = {"name": "Mein Agent", "scope": ["monitoring:read"], "understood": "1", "days": "30"}
    r = client.post("/account/api-tokens/new", data=sent)
    assert "/account/second-factor/code" in r.headers["Location"]
    onward = _onward(r)
    assert "Danach wird die Aktion ausgeführt." in client.get(r.headers["Location"]).data.decode()
    r = client.post("/account/second-factor/code", data={"code": twofactor.code_at(secret, int(time.time() // 30)), "next": onward})
    assert r.headers["Location"] == onward
    form, data = _send_again(client, onward)
    assert form.group(2)
    assert client.post(form.group(1), data=data).status_code == 200
    with app.app_context():
        assert [t.name for t in db.session.scalars(db.select(ApiToken))] == ["Mein Agent"]
