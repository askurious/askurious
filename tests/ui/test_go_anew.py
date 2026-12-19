"""A page break dragged into a block, or added with "+", showed only after a reload by hand (Ralf, 2026-12-19): the
server sends the questionnaire back to its own address plus "#item-...", and a browser only jumps there without
loading. goAnew (app/static/app.js) loads the page in that case too, once in every case.
tests/go_anew_cases.js runs it with a stand-in location."""
import json
import shutil
from pathlib import Path

import pytest

from tests.helpers.bounded_run import run

NODE = shutil.which("node")


def test_the_page_break_comes_back_to_the_questionnaire_with_its_anchor(client, survey):
    answer = client.post("/surveys/1/editor/blocks/2/items?lang=de", data={"type": "page_break"}, headers={"X-Navigate": "1"})
    page, _, anchor = answer.get_json()["location"].partition("#")
    assert anchor.startswith("item-")
    assert f'id="{anchor}"' in client.get(page).get_data(as_text=True)


@pytest.mark.skipif(NODE is None, reason="needs Node to run the helper of app/static/app.js")
def test_the_page_loads_once_also_when_only_the_anchor_differs():
    root = Path(__file__).parents[2]
    out = run([NODE, str(root / "tests" / "go_anew_cases.js")], timeout=60, cwd=root)
    assert out.returncode == 0, out.stderr
    cases = json.loads(out.stdout)
    assert {name: case["loads"] for name, case in cases.items()} == dict.fromkeys(cases, 1)
    assert cases["first"]["href"].endswith("/editor/?lang=de#item-5")
    assert cases["next"]["href"].endswith("#item-6") and cases["plain"]["href"].endswith("?lang=de")
