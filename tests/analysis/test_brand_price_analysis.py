"""Brand and price trade-off (app/brand_price_analysis.py): the rounds and the analysis against examples worked out by
hand: first choice, choice per step, price threshold, switching, weighting."""
import pytest

from app import brand_price_analysis as bpa
from app import intervals

LADDERS = [[1, 2, 3], [1, 2, 3]]  # two brands, three steps each


def test_rounds_rise_drop_out_and_end_with_one_brand():
    g = bpa.play(LADDERS, [1, 1, 2, 1])
    assert [r["offers"] for r in g["rounds"]] == [[(1, 0), (2, 0)], [(1, 1), (2, 0)], [(1, 2), (2, 0)],
                                                   [(1, 2), (2, 1)]]
    assert g["end"] == "one" and g["active"] == [2] and g["last"] == [2, 0]   # brand 1 chosen at its top: out
    assert bpa.play(LADDERS, [1, 1, 2, 1, 2])["choices"] == [1, 1, 2, 1]     # nothing after the end


def test_invalid_choices_cut_the_sequence_and_none_ends_it():
    assert bpa.play(LADDERS, [1, 3, 2])["choices"] == [1]                     # no brand 3
    assert bpa.play(LADDERS, [0, 1])["choices"] == []                         # "none" not offered
    g = bpa.play(LADDERS, [2, 0, 1], none_allowed=True)
    assert g["choices"] == [2, 0] and g["end"] == "none"


def test_round_limit():
    assert bpa.default_limit([[1, 2, 3], [1, 2, 3, 4]]) == 7 and bpa.limit_of(LADDERS, 0) == 6
    g = bpa.play(LADDERS, [1, 2, 1, 2], limit=2)
    assert g["choices"] == [1, 2] and g["end"] == "limit"


def test_sequence_text_roundtrip():
    assert bpa.parse_sequence("2,1, 0") == [2, 1, 0] and bpa.parse_sequence("2,x,1") == [2]
    assert bpa.parse_sequence(None) == [] and bpa.sequence_text([2, 1]) == "2,1"


def test_weighted_median():
    assert bpa.weighted_median([(1, 1), (2, 1), (3, 1)]) == 2
    assert bpa.weighted_median([(1, 1), (2, 1)]) == 1.5                       # even count: the two middle values
    assert bpa.weighted_median([(1, 3), (2, 1)]) == 1
    assert bpa.weighted_median([]) is None


def people():
    """Ten persons over LADDERS. Six: 1, 1, 2, 2, 1 (brand 1 at steps 1 and 2, then 2 twice, then 1 at its top).
    Four: 2, 1, 2, 2 (brand 2 at its three steps around one choice of 1; brand 2 leaves, one brand is left)."""
    return [{"choices": [1, 1, 2, 2, 1], "weight": 1.0}] * 6 + [{"choices": [2, 1, 2, 2], "weight": 1.0}] * 4


def test_first_choice_curves_thresholds_switches_by_hand():
    a = bpa.analyse(people(), LADDERS)
    assert a["n"] == 10
    first = {r["code"]: r for r in a["first"]}
    assert first[1]["share"] == pytest.approx(0.6) and first[2]["share"] == pytest.approx(0.4)
    assert first[1]["ci"] == pytest.approx(intervals.wilson(6, 10))
    # choice per step of brand 1: step 1 seen by all 10, chosen by all; step 2 seen by 10 (the four after their
    # choice of 1), chosen by the six; step 3 seen by the six, chosen by the six
    b1 = a["brands"][0]["curve"]
    assert [(r["n"], r["share"]) for r in b1] == [(10, 1.0), (10, pytest.approx(0.6)), (6, 1.0)]
    # brand 2: step 1 seen by all, chosen by all; step 2: the six (after 2 at step 1) and the four; step 3: all
    b2 = a["brands"][1]["curve"]
    assert [(r["n"], r["share"]) for r in b2] == [(10, 1.0), (10, 1.0), (10, pytest.approx(0.4))]
    # threshold of brand 1: the six chose it at its top (above the ladder, value 3); the four chose it at step 1
    # (index 0) and then 2 again: switch at index 1 -> values 1 ×4, 3 ×6 -> median 3 (above the ladder)
    t1 = a["brands"][0]["threshold"]
    assert (t1["n"], t1["above"], t1["beyond"]) == (10, 6, True)
    # brand 2: the six chose it at index 1 last and then 1 at its top in the next round: switch at index 2 (price 3);
    # the four chose it at its top: above -> values 2 ×6, 3 ×4 -> median 2, price 3
    t2 = a["brands"][1]["threshold"]
    assert (t2["n"], t2["above"], t2["step"], t2["price"], t2["beyond"]) == (10, 4, 2, 3, False)
    # switches: the six 1→2 once and 2→1 once; the four 2→1 once and 1→2 once
    rows = {r["from"]: {c["to"]: c["count"] for c in r["cells"]} for r in a["switches"]["rows"]}
    assert rows[1][2] == 10 and rows[2][1] == 10 and rows[1][0] == 0
    assert a["ends"]["one"] == pytest.approx(1.0)


def test_a_sequence_ending_right_after_a_choice_gives_no_threshold():
    g = bpa.play(LADDERS, [1, 2], limit=2)
    assert bpa.switch_step(g, 2, 3) is None                                    # ended after choosing 2: unknown
    assert bpa.switch_step(g, 1, 3) == 1.0                                     # 1 at index 0, then another
    assert bpa.switch_step(bpa.play(LADDERS, [2]), 1, 3) is None               # never chosen


def test_weights_count_in_shares_medians_and_switches():
    found = [{"choices": [1, 1, 2, 2, 1], "weight": 3.0}, {"choices": [2, 1, 2, 2], "weight": 1.0}]
    a = bpa.analyse(found, LADDERS, weighted=True)
    first = {r["code"]: r for r in a["first"]}
    assert first[1]["share"] == pytest.approx(0.75) and first[1]["ci"] is None   # n_eff below 10
    rows = {r["from"]: {c["to"]: c["count"] for c in r["cells"]} for r in a["switches"]["rows"]}
    assert rows[1][2] == pytest.approx(4.0)
    assert a["brands"][1]["threshold"]["step"] == 2                            # weight 3 at index 2, 1 above


def test_cases_from_the_wide_rows():
    table = [{"bp_folge": "1,2"}, {"bp_folge": None}, {"bp_folge": "2"}]
    assert bpa.cases(table, "bp", weights=[1.0, 1.0, 0.0]) == [{"choices": [1, 2], "weight": 1.0}]


def test_curves_chart_geometry():
    ch = bpa.curves_chart([(1, [1.0, 0.5, None]), (2, [0.0, None, None])], 3)
    assert [ln["code"] for ln in ch["lines"]] == [1, 2] and len(ch["x_ticks"]) == 3
    assert ch["lines"][0]["points"].count(",") == 2                           # two points, the empty step left out
