"""Short references written into a text ("nach Witzel (2000): …") are linked to their entry in the page's reference
list (app/static/app.js). The link takes the closing bracket of a narrative reference with it, "Witzel (2000)", and
the cards of the interview guide templates keep it in the line: their rule for stacking name and description holds
only for the outer span, so the link inside the description no longer became a line of its own ("nach" / "Witzel
(2000" / "): Einstieg …", Ralf 2026-12-16). tests/cite_links_cases.js runs the linking in a stand-in DOM."""
import json
import re
import shutil
from pathlib import Path

import pytest

from tests.helpers.bounded_run import run

NODE = shutil.which("node")
ROOT = Path(__file__).parents[2]


@pytest.mark.skipif(NODE is None, reason="needs node")
def test_a_narrative_reference_is_linked_with_its_closing_bracket():
    out = run([NODE, str(ROOT / "tests" / "cite_links_cases.js")], timeout=60, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    witzel, glaser, kish, orme = json.loads(out.stdout)
    assert witzel == ["nach ", {"link": "Witzel (2000)", "href": "#ref-witzel2000-das"}, ": Einstieg, zwei Themenblöcke"]
    assert glaser[1]["link"] == "Gläser & Laudel (2010)" and glaser[2] == ": Rolle der Person"
    assert kish[1]["link"] == "Kish, 1965" and kish[2] == ", Abschnitt 2"            # a bracket was never opened
    assert orme[1]["link"] == "Orme (2010" and orme[2].startswith(", S. 4)")        # the bracket closes later
    assert "Unbekannt" in orme[2]                                                      # not in the list: no link


def test_the_template_cards_stack_only_their_outer_span():
    css = (ROOT / "app" / "static" / "css" / "interview.css").read_text(encoding="utf-8")
    rules = re.findall(r"^([^{}\n]*\.interview-template[^{}\n]*)\{([^}]*)\}", css, re.M)
    stacking = [sel.strip() for sel, body in rules if re.search(r"display:\s*(flex|grid)", body) and "span" in sel]
    assert stacking == [".interview-template > span"]
