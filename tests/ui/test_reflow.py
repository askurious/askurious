"""No page of the researchers scrolls sideways on a phone 320 pixels wide: what is wider than the screen (a table)
scrolls in a box of its own (WCAG 2.2, 1.4.10 Reflow; Ralf's rule "no horizontal scroll bar"). UI/UX audit
2026-12-17, W02: the selects "Themenblock nur, wenn ..." of the interview guide, the quota tables and the editor of
the sub-quotas, the table of URL parameters and the field "Datenpool" of the data page widened the page.

A Chromium-based browser draws each page (as the participant bridge test does, tests/diary/test_diary_app_bridge.py)
with the style sheets of the code; a script at the end of the page measures it and writes the result into the page,
which --dump-dom hands back. The page stands in a frame 320 pixels wide, because a browser window is at least 500 pixels wide. Without such a browser the test is skipped."""
import json
import re
from pathlib import Path

import pytest

from tests.diary.test_diary_app_bridge import BROWSER, _browser_runs, needs_browser
from tests.helpers.bounded_run import run
from tests.interview.test_interview import make
from tests.quotas.test_quotas import build

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"
WIDTH = 320

# measures after the layout: the width of the document and the widest elements that stick out, leaving out what
# lies inside a box that scrolls or clips by itself and the closed menus of the header
MEASURE = """<script>
window.addEventListener("load", function () {
  var cw = document.documentElement.clientWidth, sw = document.documentElement.scrollWidth, wide = [];
  if (sw > cw + 1) {
    document.querySelectorAll("body *").forEach(function (e) {
      var r = e.getBoundingClientRect();
      if (!r.width || r.right <= cw + 1 || e.closest(".nav-menu-panel")) return;
      for (var a = e.parentElement; a; a = a.parentElement) {
        if (getComputedStyle(a).overflowX !== "visible") return;
      }
      var at = e.parentElement.closest("[class]");
      wide.push(e.tagName.toLowerCase() + "." + String(e.className).trim().replace(/ +/g, ".") + " " + Math.round(r.right)
                + (at ? " in " + at.tagName.toLowerCase() + "." + String(at.className).trim().replace(/ +/g, ".") : ""));
    });
  }
  var out = parent.document.createElement("pre");
  out.id = "reflow";
  out.textContent = JSON.stringify({cw: cw, sw: sw, wide: wide.slice(0, 5)});
  parent.document.body.appendChild(out);
});
</script>"""


def _as_file(html, tmp_path, name):
    """the page with the style sheets of the code read from disk and without its scripts (they need the server)"""
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S | re.I)
    html = re.sub(r'(href|src)="/static/([^"?]+)(\?[^"]*)?"', lambda m: f'{m[1]}="{(STATIC / m[2]).as_uri()}"', html)
    html = html.replace("</body>", MEASURE + "</body>")
    page = tmp_path / f"{name}.html"
    page.write_text(html, encoding="utf-8")
    # a browser window is at least 500 pixels wide; a frame of 320 is the phone
    frame = tmp_path / f"{name}-frame.html"
    frame.write_text(f'<html><body><iframe src="{page.as_uri()}" width="{WIDTH}" height="900"></iframe></body></html>',
                     encoding="utf-8")
    return frame


def _measure(tmp_path, page):
    done = run([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                           f"--user-data-dir={tmp_path / 'profile'}", "--allow-file-access-from-files",
                           "--hide-scrollbars", "--dump-dom", page.as_uri()],
                   text=True, encoding="utf-8", timeout=90)
    m = re.search(r'<pre id="reflow">(.*?)</pre>', done.stdout, re.S)
    assert m, done.stderr[-500:]
    return json.loads(m[1].replace("&quot;", '"').replace("&amp;", "&"))


def _guide(app, client):
    """a guide of the template with its topic blocks: each has the select "Themenblock nur, wenn ..." over the
    long guiding questions before it"""
    code, _sid = make(app, client)
    return f"/guide/{code}"


@needs_browser
def test_pages_keep_to_320_pixels(app, client, survey, tmp_path):
    ok, why = _browser_runs(tmp_path)
    if not ok:
        pytest.skip(f"the browser does not run scripts on a page: {why}")
    build(app, client)                                    # a quota: its table of the state and the editor of its cells
    client.post("/surveys/1/panel", data={"param_name": "eine_sehr_lange_kennung_des_panels", "param_mode": "once",
                                          "param_required": "1", "param_allowed": "a, b, c"})
    pages = {"quotas": "/surveys/1/flow/quotas/", "field": "/surveys/1/field", "data": "/surveys/1/data",
             "guide": _guide(app, client)}
    wide = {}
    for name, url in pages.items():
        r = client.get(url, follow_redirects=True)
        assert r.status_code == 200, (name, r.status_code)
        got = _measure(tmp_path, _as_file(r.get_data(as_text=True), tmp_path, name))
        if got["sw"] > got["cw"] + 1:
            wide[name] = got
    assert not wide, wide
