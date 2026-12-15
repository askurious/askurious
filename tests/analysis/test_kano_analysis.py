"""The Kano analysis (app/kano_analysis.py) against the evaluation table of Berger et al. (1993) and an example
computed by hand: categories, Fong's test, Better and Worse without R and Q, the figures."""
import math

import pytest

from app import kano_analysis as ka

# one pair per category: (functional, dysfunctional)
PAIR = {"A": (1, 3), "O": (1, 5), "M": (2, 5), "I": (3, 3), "R": (5, 1), "Q": (1, 1)}


def rows(counts, stem="x"):
    return [{f"{stem}_f": PAIR[c][0], f"{stem}_d": PAIR[c][1]} for c, n in counts.items() for _ in range(n)]


def test_evaluation_table():
    table = {(f, d): ka.category(f, d) for f in range(1, 6) for d in range(1, 6)}
    assert table[(1, 1)] == "Q" and table[(5, 5)] == "Q"                   # like both, dislike both
    assert [table[(1, d)] for d in (2, 3, 4)] == ["A"] * 3 and table[(1, 5)] == "O"
    assert [table[(f, 5)] for f in (2, 3, 4)] == ["M"] * 3
    assert all(table[(f, d)] == "I" for f in (2, 3, 4) for d in (2, 3, 4))
    assert all(table[(f, 1)] == "R" for f in (2, 3, 4, 5)) and all(table[(5, d)] == "R" for d in (2, 3, 4))
    assert sorted(table.values()).count("R") == 7 and sorted(table.values()).count("I") == 9
    # missing or out of the scale: no category; "2" and 2.0 count as 2
    assert ka.category(None, 3) is None and ka.category(6, 1) is None and ka.category("x", 1) is None
    assert ka.category("2", 5.0) == "M" and ka.category(True, 1) is None and ka.category(1.5, 3) is None


def test_hand_example_mixed_by_fong():
    found = ka.analyse(rows({"A": 10, "O": 5, "M": 3, "I": 2, "R": 1, "Q": 1}), [("x", "Offline")])
    a = found["attributes"][0]
    assert a["n"] == 22 and a["counts"] == {"A": 10, "O": 5, "M": 3, "I": 2, "R": 1, "Q": 1}
    assert a["shares"]["A"] == pytest.approx(10 / 22) and sum(a["shares"].values()) == pytest.approx(1)
    # Better = (10 + 5) / 20, Worse = -(5 + 3) / 20: R and Q are not in the denominator
    assert a["better"] == pytest.approx(0.75) and a["worse"] == pytest.approx(-0.4)
    # Fong: |10 - 5| = 5 < 1.65 * sqrt(15 * 29 / 44) = 5.188: not clearly ahead, so mixed
    assert a["mode"] == "A" and a["second"] == "O" and a["critical"] == pytest.approx(1.65 * math.sqrt(15 * 29 / 44))
    assert a["category"] == ka.MIXED and found["persons"] == 22


def test_hand_example_clear_category():
    a = ka.analyse(rows({"A": 12, "O": 4, "M": 2, "I": 2, "Q": 2}), [("x", "Offline")])["attributes"][0]
    # |12 - 4| = 8 >= 1.65 * sqrt(16 * 28 / 44) = 5.265
    assert a["category"] == "A" and a["diff"] == 8 and a["critical"] == pytest.approx(1.65 * math.sqrt(16 * 28 / 44))
    assert a["better"] == pytest.approx(16 / 20) and a["worse"] == pytest.approx(-6 / 20)


def test_ties_and_empty():
    tally = dict.fromkeys(ka.CATEGORIES, 0) | {"M": 4, "O": 4}
    found = ka.classify(tally)
    assert found["mode"] == "M" and found["mode_tied"] and found["category"] == ka.MIXED   # M before O (Berger p. 11)
    assert ka.classify(dict.fromkeys(ka.CATEGORIES, 0))["category"] is None
    only_q = ka.analyse(rows({"Q": 6, "R": 1}), [("x", "X")])["attributes"][0]
    assert only_q["better"] is None and only_q["worse"] is None and only_q["category"] == "Q"
    assert ka.analyse([], [("x", "X")])["chart"] is None
    assert ka.fong(3, 1, 0) == (0.0, 0.0)


def test_importance_and_several_attributes():
    table = [{"a_f": 1, "a_d": 3, "a_w": 9, "b_f": 2, "b_d": 5, "b_w": "7"},
             {"a_f": 1, "a_d": 5, "a_w": 5, "b_f": None, "b_d": 5, "b_w": 12},
             {"a_f": None, "a_d": None, "b_f": None, "b_d": None}]
    found = ka.analyse(table, [("a", "Alpha"), ("b", "Beta")], importance=True)
    a, b = found["attributes"]
    assert found["persons"] == 2 and a["n"] == 2 and b["n"] == 1
    assert a["importance"] == 7 and a["importance_n"] == 2 and b["importance"] == 7 and b["importance_n"] == 1
    assert [p["cat"] for p in found["bars"][0]] == ["A", "O"] and found["bars"][0][1]["x"] == 50
    assert [r["number"] for r in found["attributes"]] == [1, 2] and a["label"] == "Alpha"


def test_chart_geometry():
    found = ka.analyse(rows({"A": 3, "O": 1}), [("x", "X")])
    ch = found["chart"]
    (p,) = ch["points"]
    # Better 1.0 at the top, |Worse| 0.25 a quarter to the right
    assert p["y"] == ch["y1"] and p["x"] == pytest.approx(ch["x0"] + 0.25 * (ch["x1"] - ch["x0"]), abs=0.1)
    assert ch["mid_x"] == pytest.approx((ch["x0"] + ch["x1"]) / 2, abs=0.1)
    assert [q[0] for q in ch["quadrants"]] == ["A", "O", "I", "M"]
