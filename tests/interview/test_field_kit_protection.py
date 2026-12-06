"""How the offline field kit and the interview pages protect what a device keeps (security review 2026-12-06): the key
of an unlocked tab lies on the disk only wrapped with a key of that tab, a new PIN takes at least 10 characters of
any kind, signing out tells the browser to forget its pages, and the service worker drops a kept page the server no
longer gives."""
import re
from pathlib import Path

from tests.interview.test_interview import make
from tests.interview.test_interview_offline_mode import _on
from tests.interview.test_interviewer import add, links, open_link  # noqa: F401  (links: fixture)

STATIC = Path(__file__).parents[2] / "app" / "static"


def test_the_tab_key_is_wrapped_and_the_pin_is_long():
    js = (STATIC / "interview-offline.js").read_text(encoding="utf-8")
    assert "wrapKey" in js and "unwrapKey" in js and "MIN_PIN = 10" in js
    assert "Math.random" not in js and "key: key" not in js  # no tab id by chance, no bare key in the store


def test_the_field_kit_asks_for_a_long_pin(app, client):
    code, _ = _on(app, client)
    page = client.get(f"/guide/{code}/offline").get_data(as_text=True)
    pins = re.findall(r"<input[^>]*data-kit-pin[^>]*>", page)
    assert len(pins) == 2 and not [p for p in pins if "inputmode" in p] and "mindestens 10 Zeichen" in page


def test_signing_out_clears_the_pages_of_the_browser(app, client):
    r = client.post("/auth/logout")
    assert r.status_code == 302 and r.headers.get("Clear-Site-Data") == '"cache"'


def test_the_interviewer_sign_out_clears_the_pages_too(links, client):  # noqa: F811
    code, _ = make(links, client)
    key = add(client, code, "Anna")
    c, _ = open_link(links, code, key)
    r = c.post(f"/i/{code}/logout")
    assert r.status_code == 200 and r.headers.get("Clear-Site-Data") == '"cache"'


def test_the_worker_drops_a_page_the_server_no_longer_gives(client):
    sw = client.get("/guide/interview-sw.js").get_data(as_text=True)
    assert "[401, 403, 404, 410]" in sw and "keep.origin === self.location.origin" in sw
