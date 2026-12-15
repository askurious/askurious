"""Cross tables with significance letters ("Kreuztabellen mit Signifikanz (Tabellenband)", decisions E4.1 to E4.10):
the pairwise tests and Holm's correction (app/group_tests.py, app/column_letters.py), the letters in the group tables of
the results page (app/compare.py) and the Excel file (app/results_tables.py, app/crosstab_book.py).

The reference values were computed with SciPy 1.17.1 (scipy.stats.norm, ttest_ind with equal_var=False, mannwhitneyu);
SciPy is no dependency of Askurious, so a run with SciPy installed checks them once more."""
import io
import math
import re
import zipfile

import pytest

from app import column_letters as cl
from app import compare
from app import group_tests as gt
from app.extensions import db
from app.models import Survey
from tests.analysis.test_compare import ROWS, setup


def close(a, b, tol=1e-9):
    return abs(a - b) < tol


X = [4.1, 5.2, 6.3, 5.5, 4.8, 6.1, 5.9, 7.2, 5.0, 6.6]
Y = [3.2, 4.0, 4.4, 3.9, 5.1, 4.7, 3.6, 4.2]
TIED_A, TIED_B = [1, 2, 2, 3, 3, 3, 4, 4, 5] * 3, [2, 3, 3, 4, 4, 4, 5, 5, 5] * 3


def test_z_test_of_two_proportions():
    found = gt.z_two_proportions(30, 50, 18, 60)
    assert close(found["z"], 3.1590882719033693) and close(found["p"], 0.0015826354701832957)
    # the same as the chi-square test of the 2 x 2 table without continuity correction
    assert close(found["p"], gt.chi2_test([[30, 20], [18, 42]])["p"], 1e-12)
    assert gt.z_two_proportions(30, 50, 18, 60)["z"] == -gt.z_two_proportions(18, 60, 30, 50)["z"]
    assert gt.z_two_proportions(0, 10, 0, 12) is None and gt.z_two_proportions(5, 5, 7, 7) is None
    assert gt.z_two_proportions(3, 0, 2, 5) is None


def test_welch_and_mann_whitney_as_scipy():
    t = gt.welch_t(X, Y)
    assert close(t["t"], 4.219261491372842, 1e-9) and close(t["df"], 15.477437771273964, 1e-9)
    assert close(t["p"], 0.0006971959626325639, 1e-12)
    exact = gt.mann_whitney([1, 3, 5, 7, 9, 11, 13], [2, 4, 6, 8, 10, 12, 14, 15, 16])
    assert exact["exact"] and exact["u"] == 21 and close(exact["p"], 0.29912587412587416)
    tied = gt.mann_whitney(TIED_A, TIED_B)  # ties, 54 cases: normal approximation with continuity correction
    assert not tied["exact"] and tied["u"] == 211.5 and close(tied["p"], 0.006553632209407893, 1e-12)


def test_against_scipy_when_installed():
    stats = pytest.importorskip("scipy.stats")
    z = gt.z_two_proportions(30, 50, 18, 60)
    assert close(z["p"], 2 * stats.norm.sf(abs(z["z"])), 1e-12)
    r = stats.ttest_ind(X, Y, equal_var=False)
    assert close(gt.welch_t(X, Y)["p"], r.pvalue, 1e-10)
    assert close(gt.mann_whitney(TIED_A, TIED_B)["p"],
                 stats.mannwhitneyu(TIED_A, TIED_B, alternative="two-sided", method="asymptotic").pvalue, 1e-10)


def test_holm():
    # sorted 0.01, 0.03, 0.04 times 3, 2, 1: 0.03, 0.06, 0.04 -> never smaller than the one before: 0.06
    assert cl.holm([0.01, 0.04, None, 0.03]) == [0.03, 0.06, None, 0.06]
    assert cl.holm([0.5, 0.6]) == [1.0, 1.0] and cl.holm([]) == [] and cl.holm([None]) == [None]
    assert close(cl.holm([0.02])[0], 0.02)


def test_letters_of_a_row():
    names = cl.names_of(["m", "f", "d"])
    assert names == {"m": "A", "f": "B", "d": "C"} and cl.letter(25) == "Z" and cl.letter(26) == "AA"
    pairs = gt.pairs_of_shares(["m", "f", "d"], [30, 18, 10], [50, 60, 20])
    # three tests in the family: m against f p = .0016 * 3 still below .05; m and d, f and d not
    assert cl.letters(pairs, names, 95) == {"m": "B"}
    assert cl.letters(pairs, names, 99) == {"m": "B"}
    by_hand = cl.holm([gt.z_two_proportions(30, 50, 18, 60)["p"], gt.z_two_proportions(30, 50, 10, 20)["p"],
                       gt.z_two_proportions(18, 60, 10, 20)["p"]])
    assert [p for _, _, p, _ in pairs] == by_hand
    # the letter goes to the higher group whatever the order of the pair
    assert cl.letters([["a", "b", 0.001, -1]], {"a": "A", "b": "B"}, 95) == {"b": "A"}
    assert cl.letters([["a", "b", 0.07, 1]], {"a": "A", "b": "B"}, 95) == {}
    assert cl.letters([["a", "b", 0.07, 1]], {"a": "A", "b": "B"}, 90) == {"a": "B"}
    assert cl.level("99") == 99 and cl.level("80") == 95 and cl.level(None) == 95 and cl.level("90 %") == 90
    means = gt.pairs_of_means(["x", "y"], [X, Y])
    assert cl.letters(means, {"x": "A", "y": "B"}, 95) == {"x": "B"}
    ranks = gt.pairs_of_ranks(["a", "b"], [TIED_A, TIED_B])
    assert cl.letters(ranks, {"a": "A", "b": "B"}, 95) == {"b": "A"}


def _page_figures(app):
    from app import results

    with app.app_context():
        s = db.session.get(Survey, 1)
        table = compare.table_of(s, {"sources": ["real"], "all": False, "drop": True, "speeder": 50})
        data = results.compute(s, drop_speeders=True)
        return compare.compute(s, compare.chosen(s, "2"), data, table)


def test_pairs_and_letters_of_the_comparison(app, client, survey):
    setup(app, client, ROWS)
    cmp = _page_figures(app)
    assert cmp["pairwise"] == compare.PAIRWISE
    s1 = next(b for b in cmp["items"][3] if b["code"] == "TA_1")
    (pair,) = s1["pairs"]
    assert pair[:2] == ["1", "2"] and pair[3] == -1 and close(pair[2], gt.welch_t(*[
        [1, 2, 2, 1, 3, 2], [4, 5, 4, 3, 5, 4]])["p"])          # one pair: Holm leaves its p as it is
    shown = compare.with_letters(cmp, 95)
    s1 = next(b for b in shown["items"][3] if b["code"] == "TA_1")
    assert shown["letter_of"] == {"1": "A", "2": "B", "3": "C"} and s1["letters"] == {"2": "A"}   # West above Ost
    assert "letters" not in next(b for b in cmp["items"][3] if b["code"] == "TA_1")             # a copy
    # kept before the pairs: made anew
    assert compare.current(({"items": {}}, None)) is None and compare.current((cmp, None)) is not None


def test_letters_on_the_results_page(app, client, survey):
    setup(app, client, ROWS)
    html = client.get("/surveys/1/results?gruppen=2").data.decode()
    assert 'class="sig-letter">(A)' in html and 'class="sig-letter">(B)' in html
    assert re.search(r'<sup class="sig-letters"[^>]*>A</sup>', html)
    assert "nach Holm korrigiert, Niveau 95 %" in html and 'name="niveau"' in html
    assert "Holm, S. (1979)" in html and "Fleiss, J. L., Levin, B., &amp; Paik" in html
    assert "Kreuztabellen herunterladen (Excel)" in html
    assert "Niveau 90 %" in client.get("/surveys/1/results?gruppen=2&niveau=90").data.decode()


def _sheets(body):
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        book = z.read("xl/workbook.xml").decode()
        names = re.findall(r'<sheet name="([^"]+)"', book)
        return names, [z.read(f"xl/worksheets/sheet{i}.xml").decode() for i in range(1, len(names) + 1)]


def test_the_excel_file(app, client, survey):
    setup(app, client, ROWS)
    r = client.get("/surveys/1/export/kreuztabellen.xlsx?gruppen=2&niveau=95")
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("application/vnd.openxmlformats")
    assert "kreuztabellen" in r.headers["Content-Disposition"] and r.headers["Content-Disposition"].endswith('.xlsx"')
    names, sheets = _sheets(r.data)
    assert names == ["Inhalt", "grp"]                         # one group variable: no sheet of all side by side
    contents, table = sheets
    assert "Holm (1979)" in contents and "Niveau 95 %" in contents and "Gesamt" in contents
    assert 'location="&#x27;grp&#x27;!A1"' in contents or "location=\"'grp'!A1\"" in contents
    for text in ("Gesamt", "Ost", "West", "Nord (n = 2)", "(A)", "(B)", "(C)", "signifikant höher als", "Basis (n)",
                 "M", "SD"):
        assert f">{text}<" in table, text
    assert ">TA_1 A<" in table and ">TA: A<" not in table
    r = client.get("/surveys/1/export/kreuztabellen.xlsx?gruppen=2&gruppen=2&gruppen=99")
    assert _sheets(r.data)[0] == ["Inhalt", "grp"]           # each once, unknown ones left out


def test_the_model_of_the_tables(app, client, survey):
    from app import results_tables

    setup(app, client, ROWS)
    with app.app_context():
        s = db.session.get(Survey, 1)
        f = {"sources": ["real"], "all": False, "drop": True, "speeder": 50, "speed_real": True, "weighted": False}
        found = results_tables.crosstabs(s, f, ["2"], 95)
    model = found["model"]
    assert [c["label"] for c in model["columns"]] == ["Gesamt", "Ost", "West", "Nord"]
    assert [c["letter"] for c in model["columns"]] == ["", "A", "B", "C"] and model["columns"][3]["few"]
    table = next(t for t in model["tables"] if t["code"] == "TA")
    block = next(b for b in table["blocks"] if b["code"] == "TA_1")
    rows = {r["kind"]: r for r in block["rows"]}
    assert rows["n"]["cells"] == [14, 6, 6, 2]
    assert close(rows["mean"]["cells"][1], round(11 / 6, 2)) and rows["mean"]["cells"][3] is None   # small: no M
    assert rows["letters"]["cells"] == ["", "", "A", ""]
    grp = next(t for t in model["tables"] if t["code"] == "grp")      # the grouping question: only in "Gesamt"
    counts = [r for b in grp["blocks"] for r in b["rows"] if r["kind"] == "count"]
    assert all(r["cells"][1:] == [None, None, None] for r in counts) and sum(r["cells"][0] for r in counts) == 14
    shares = [r for b in grp["blocks"] for r in b["rows"] if r["kind"] == "share"]
    assert math.isclose(sum(r["cells"][0] for r in shares), 100, abs_tol=0.2)


def test_the_export_page_offers_the_cross_tables(app, client, survey):
    setup(app, client, ROWS)
    html = client.get("/surveys/1/data").data.decode()
    assert "Kreuztabellen" in html and 'id="dlg-crosstabs"' in html and "/export/kreuztabellen.xlsx" in html
