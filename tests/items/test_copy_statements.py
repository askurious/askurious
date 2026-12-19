"""The button "Aussagen kopieren" below the statements of a Likert matrix and a slider (user feedback 2026-12-19):
one statement per line, reversed ones with "(R)", a format "Aussagen einfügen" reads again (app/item_paste.py)."""
import json
import re
import shutil
from pathlib import Path

import pytest

from app import item_paste
from app.extensions import db
from app.models import Survey
from tests.conftest import add
from tests.helpers.bounded_run import run

APP = Path(__file__).resolve().parents[2] / "app"
NODE = shutil.which("node")

# the listener of the button with a list of two filled rows, an empty one and a row without the box "umgepolt"
HARNESS = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8");
const start = src.indexOf('document.addEventListener("click"', src.indexOf('// "Aussagen kopieren" beside the list'));
const code = src.slice(start, src.indexOf("\n});", start) + 4);
async function press(rows, works) {
  let listener, copied = null;
  const said = [], word = { textContent: "Aussagen kopieren" };
  const trs = rows.map(([text, reverse]) => ({ querySelector: s => s.includes("stmt_text") ? { value: text }
    : reverse === null ? null : { checked: reverse } }));
  const button = { dataset: {}, querySelector: () => word, parentNode: { querySelectorAll: () => trs } };
  const copy = text => { copied = text; return works ? Promise.resolve() : Promise.reject(new Error("refused")); };
  new Function("document", "copyText", "say", "de_en", "setTimeout", "clearTimeout", code)(
    { addEventListener: (type, f) => { listener = f; } }, copy, t => said.push(t), de => de, () => 1, () => {});
  listener({ target: { closest: () => button } });
  await new Promise(r => setImmediate(r));
  return { copied, said, word: word.textContent };
}
(async () => {
  const rows = [["  Ich plane gern.", false], ["Ich verschiebe vieles.", true], ["", false], ["Ich frage nach.", null]];
  console.log(JSON.stringify({ all: await press(rows, true), one: await press(rows.slice(0, 1), true),
                               none: await press([["", false]], true), refused: await press(rows, false) }));
})();
"""


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_copied_lines_are_read_again_by_the_paste_box():
    res = run([NODE, "-e", HARNESS, str(APP / "static" / "item_editor.js")], timeout=60, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out["all"]["copied"] == "Ich plane gern.\nIch verschiebe vieles. (R)\nIch frage nach."
    assert out["all"]["word"] == "3 Aussagen kopiert ✓" and out["all"]["said"] == ["3 Aussagen kopiert ✓"]
    assert item_paste.parse(out["all"]["copied"]) == [
        ("", "Ich plane gern.", False), ("", "Ich verschiebe vieles.", True), ("", "Ich frage nach.", False)]
    assert out["one"]["word"] == "1 Aussage kopiert ✓"
    assert out["none"]["copied"] is None and out["none"]["word"] == "Noch keine Aussage"
    assert out["refused"]["word"] == "Kopieren nicht möglich"


@pytest.mark.parametrize("kind", ["likert", "slider"])
def test_the_button_is_there_in_the_draft_and_while_the_survey_runs(app, client, survey, kind):
    add(client, kind)
    assert client.get("/surveys/1/editor/items/2").data.decode().count("data-stmt-copy ") == 1
    with app.app_context():
        db.session.get(Survey, 1).status = "active"
        db.session.commit()
    assert client.get("/surveys/1/editor/items/2").data.decode().count("data-stmt-copy ") == 1


def test_the_example_in_the_paste_box_breaks_its_line(app, client, survey):
    """The placeholder showed "&#10;" itself: an entity inside {{ }} is escaped once more."""
    add(client, "likert")
    page = client.get("/surveys/1/editor/items/2").data.decode()
    assert "&amp;#" not in page
    assert re.search(r'placeholder="01 [^"&]+\n02 [^"&]+"', page)


def test_no_text_of_de_en_carries_a_numeric_entity():
    found = [f"{path.name}: {m.group(0)[:80]}" for path in (APP / "templates").rglob("*.html")
             for m in re.finditer(r"\{\{(?:(?!\}\}).)*de_en\((?:(?!\}\}).)*&#\d+;(?:(?!\}\}).)*\}\}", path.read_text(encoding="utf-8"))
             if "|safe" not in m.group(0) and "html=True" not in m.group(0)]
    assert not found, found
