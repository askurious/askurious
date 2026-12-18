"""Reach (TURF): the computing core (app/turf.py), the view and its scenarios (app/turf_view.py), the section on the
page of a MaxDiff analysis, the dialog of a multiple choice question and the files (CSV, Word, results tables)."""
import itertools
import re
from types import SimpleNamespace

import numpy as np
import pytest

from app import estimate_store, simulator, turf, turf_view
from app.extensions import db
from app.models import Item, Response, Survey
from tests.analysis.test_conjoint_hb import HB_FAST
from tests.analysis.test_simulator import _maxdiff


def _brute(X, size, weights=None):
    """(reach, selection) of every selection of `size` by hand: the mean over persons of the mean over draws of
    1 - prod(1 - p)."""
    w = np.ones(X.shape[1]) if weights is None else np.asarray(weights, dtype=float)
    out = []
    for s in itertools.combinations(range(X.shape[2]), size):
        per = (1 - np.prod(1 - X[:, :, list(s)], axis=2)).mean(axis=0)
        out.append((float(w @ per / w.sum()), s))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def _utilities(seed=3, draws=20, persons=60, n=8):
    rng = np.random.default_rng(seed)
    U = rng.normal(size=(1, persons, n)) + rng.normal(scale=0.4, size=(draws, persons, n)) + np.linspace(1, -1, n)
    return U - U.mean(axis=2, keepdims=True), rng.normal(0.3, 0.3, size=(draws, persons))


def test_reached_by_mode():
    U = np.array([[[2.0, 1.0, -1.0, -2.0]]])
    thr = np.array([[0.5]])
    assert turf.reached(U, "top", 1).tolist() == [[[1, 0, 0, 0]]]
    assert turf.reached(U, "top", 2).tolist() == [[[1, 1, 0, 0]]]
    assert turf.reached(U, "anchor", threshold=thr).tolist() == [[[1, 1, 0, 0]]]
    assert turf.reached(U, "anchor").tolist() == turf.reached(U, "top", 2).tolist()  # no anchor question: top k
    p = turf.reached(U, "prob", threshold=thr)
    assert np.allclose(p, 1 / (1 + np.exp(-(U - 0.5))))
    assert np.allclose(turf.reached(U, "prob"), 1 / (1 + np.exp(-U)))  # against a statement of mean utility


def test_reach_and_frequency_by_hand():
    # two persons, one draw: person 1 reached by statements 0 and 1, person 2 by none
    X = np.array([[[1.0, 1.0, 0.0], [0.0, 0.0, 0.0]]])
    found = turf.summary(X, [0, 1], draws=0)
    assert found["reach"] == 0.5 and found["freq"] == 1.0 and found["freq_reached"] == 2.0
    found = turf.summary(X, [0, 1], weights=[3, 1], draws=0)
    assert found["reach"] == 0.75 and found["freq"] == 1.5
    # probabilities: 1 - (1 - 0.5)(1 - 0.5) = 0.75 per draw
    P = np.array([[[0.5, 0.5]], [[0.0, 0.0]]])
    reach, freq = turf.per_person(P, [0, 1])
    assert np.allclose(reach, [0.375]) and np.allclose(freq, [0.5])


@pytest.mark.parametrize("mode", ["top", "anchor", "prob"])
def test_best_selection_is_the_best_of_all(mode):
    U, thr = _utilities()
    X = turf.reached(U, mode, 2, thr)
    cols = turf.Columns(X)
    for size in (1, 2, 3):
        found = turf.best(cols, size)
        assert found["method"] == "all" and found["combos"] == turf.combinations(8, size)
        brute = _brute(X, size)
        assert found["found"][0][1] == brute[0][1]
        assert abs(found["found"][0][0] - brute[0][0]) < 1e-9


def test_held_and_excluded_statements():
    U, thr = _utilities()
    X = turf.reached(U, "top", 2)
    cols = turf.Columns(X)
    found = turf.best(cols, 3, fixed=[7], excluded=[0])
    best = found["found"][0][1]
    assert 7 in best and 0 not in best
    allowed = [(v, s) for v, s in _brute(X, 3) if 7 in s and 0 not in s]
    assert best == allowed[0][1]
    assert turf.best(cols, 1, fixed=[1, 2]) is None  # more held than the size
    assert turf.best(cols, 8, excluded=[0]) is None   # not enough statements left


def test_steps_with_exchange_above_the_limit(monkeypatch):
    U, thr = _utilities(n=10)
    X = turf.reached(U, "anchor", 2, thr)
    cols = turf.Columns(X)
    exact = turf.best(cols, 4)
    monkeypatch.setattr(turf, "MAX_COMBOS", 10)
    found = turf.best(cols, 4)
    assert found["method"] == "steps" and found["combos"] == turf.combinations(10, 4)
    assert found["found"][0][0] >= exact["found"][0][0] - 0.02  # the heuristic comes close to the best
    # the neighbours: one statement exchanged each
    for _, s in found["found"][1:]:
        assert len(set(s) ^ set(found["found"][0][1])) == 2


def test_ladder_grows_and_near_selections():
    U, thr = _utilities(n=12)
    X = turf.reached(U, "top", 1)
    cols = turf.Columns(X)
    ladder = turf.ladder(cols)
    assert [step["size"] for step in ladder] == list(range(1, 11))
    reach = [turf.summary(X, step["selection"], draws=0)["reach"] for step in ladder]
    assert all(b >= a - 1e-12 for a, b in itertools.pairwise(reach))
    found = turf.best(cols, 3)
    top = found["found"][0][0]
    assert all(v >= top - turf.TOLERANCE for v, s in found["found"][1:] if s in turf.near(found["found"]))


def test_columns_merge_equal_rows_and_drop_zero_weights():
    X = np.array([[[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]])
    cols = turf.Columns(X, [1.0, 1.0, 0.0])
    assert cols.M.tolist() == [[1.0, 0.0]] and cols.w.tolist() == [1.0]
    assert np.allclose(turf.Columns(X).reach(np.array([[0], [1]])), [2 / 3, 1 / 3])
    assert np.allclose(turf.Columns(X).reach(np.array([[0, 1]])), [1.0])


def test_ticks_of_multiple_choice():
    X, kept = turf.ticks([[1, 0, None], [None, None, None], [0, 1, 1]])
    assert kept == [0, 2] and X.tolist() == [[[1.0, 0.0, 0.0], [0.0, 1.0, 1.0]]]


def _item(n=4, config=None):
    return SimpleNamespace(config={"statements": [{"id": f"s{i}"} for i in range(n)], **(config or {})})


def test_state_save_undo_and_clean():
    st = turf_view.state({"turf_mode": "anchor", "turf_k": "9", "turf_m": "2", "turf_s": "1",
                          "turf_fix": "2", "turf_ex": "2"}, 4, anchored=False)
    # no anchor question: top k; an impossible k the default; held and excluded at once: excluded
    assert st == {"mode": "top", "k": 2, "m": 2, "statements": [1], "fixed": [], "excluded": [2]}
    assert turf_view.state({"turf_take": "3,0,9"}, 4, True)["statements"] == [0, 3]
    item = _item()
    k, problem = turf_view.save(item, {"turf_name": "A", "turf_mode": "prob", "turf_s": "1", "turf_m": "3"})
    assert (k, problem) == (0, None)
    assert turf_view.saved(item) == [{"name": "A", "mode": "prob", "k": 2, "m": 3, "statements": ["s1"],
                                      "fixed": [], "excluded": []}]
    loaded = turf_view.state({}, 4, True, turf_view.saved(item)[0], ["s0", "s1", "s2", "s3"])
    assert loaded["statements"] == [1] and loaded["mode"] == "prob"
    turf_view.save(item, {"turf_name": "B"})
    assert turf_view.delete(item, 0) == "A" and [s["name"] for s in turf_view.saved(item)] == ["B"]
    assert turf_view.undo_last(item) and [s["name"] for s in turf_view.saved(item)] == ["A", "B"]
    cleaned = turf_view.clean({"scenarios": [{"name": " X ", "mode": "evil", "k": 7, "statements": ["s1", 3]},
                                             {"name": ""}, "junk"]})
    assert cleaned == {"scenarios": [{"name": "X", "statements": ["s1"], "fixed": [], "excluded": [], "mode": "top",
                                      "k": 2, "m": 3}], "prev": None}
    assert turf_view.clean("junk") == {"scenarios": [], "prev": None}


def test_scenarios_leave_the_results_key_alone():
    from app import simulator

    assert simulator.without_sim({"a": 1, "turf": {"scenarios": []}}) == {"a": 1}


def _number(text):
    return float(text.replace(".", "").replace(",", "."))


def test_maxdiff_section_save_csv_and_word(app, client, survey):
    _maxdiff(app, client)
    html = client.get("/surveys/1/results/analysis/2").data.decode()
    assert "Reichweite (TURF)" in html and "individuellen Nutzen schätzen" in html  # needs HB first
    app.config.update(HB_FAST)
    client.post("/surveys/1/results/hb/2", data={"source": "real", "speeder": "50"})
    html = client.get("/surveys/1/results/analysis/2").data.decode()
    assert 'data-turf-item="2"' in html and "Leiter" not in html  # nothing computed until asked
    r = client.get("/surveys/1/results/analysis/2?turf=2&turf_mode=top&turf_k=1&turf_m=2&turf_s=0&turf_s=1"
                   "&turf_part=2", headers={"X-Requested-With": "fetch"})
    assert r.status_code == 200
    part = r.data.decode()
    assert part.strip().startswith('<section class="turf-fold') or 'class="turf-fold' in part
    assert "Beste Auswahl mit 2 Aussagen" in part and "Alle 28 Kombinationen durchgerechnet" in part
    assert "Leiter: beste Auswahl je Größe" in part and 'class="turf-bar"' in part
    with app.app_context():
        from app import maxdiff_hb

        res = estimate_store.load(db.session.get(Item, 2))
        U = maxdiff_hb.draw_utilities(res)
        col = {i: c for c, i in enumerate(res["est"])}
        X = turf.reached(U, "top", 1)
        expect = turf.summary(X, [col[0], col[1]], draws=0)["reach"]
    own = re.search(r"Eigene Auswahl.*?<strong>([\d,]+)\s*%</strong>", part, re.S).group(1)
    assert abs(_number(own) - 100 * expect) < 0.051
    r = client.post("/surveys/1/results/turf/2/save", data={"turf": "2", "turf_mode": "top", "turf_k": "1",
                                                            "turf_m": "2", "turf_s": ["0", "1"], "turf_name": "Zwei",
                                                            "back": "gewichtet=1&evil=x"})
    assert r.status_code == 302 and "turf_load=0" in r.location and "evil" not in r.location
    with app.app_context():
        item = db.session.get(Item, 2)
        ids = [x["id"] for x in item.config["statements"]]
        assert turf_view.saved(item) == [{"name": "Zwei", "mode": "top", "k": 1, "m": 2, "statements": ids[:2],
                                          "fixed": [], "excluded": []}]
    csv = client.get("/surveys/1/results/turf/2/reach.csv?turf=2&turf_mode=top&turf_k=1&turf_m=2&turf_s=0&turf_s=1")
    assert csv.status_code == 200
    lines = csv.data.decode("utf-8-sig").splitlines()
    assert lines[0] == ",".join(turf_view.CSV_HEAD)
    assert lines[1].startswith("eigene_auswahl,2,") and any(x.startswith("leiter,1,") for x in lines)
    assert abs(float(lines[1].split(",")[4]) - expect) < 1e-6
    with app.app_context():
        from app import manuscript_tables, results, results_tables

        data = results.compute(db.session.get(Survey, 1))
        found = simulator.turf_scenarios(data)
        assert [name for _, name, _, _ in found] == ["Zwei"]
        doc = manuscript_tables.build(db.session.get(Survey, 1), data, "de")
        tables = results_tables.core(data)
        assert tables.rows["reichweite.csv"][0]["szenario"] == "Zwei"
        assert tables.rows["reichweite.csv"][0]["art"] == "eigene_auswahl"
    assert doc[:2] == b"PK"
    r = client.post("/surveys/1/results/turf/2/delete", data={"turf_delete": "0"}, headers={"X-Requested-With": "fetch"})
    assert r.get_json()["message"] == "Szenario „Zwei“ gelöscht."
    assert client.post("/surveys/1/results/turf/2/undo", headers={"X-Requested-With": "fetch"}).get_json()["message"]


def test_word_table_of_a_scenario(app, client, survey):
    _maxdiff(app, client)
    app.config.update(HB_FAST)
    client.post("/surveys/1/results/hb/2", data={"source": "real", "speeder": "50"})
    client.post("/surveys/1/results/turf/2/save", data={"turf": "2", "turf_mode": "top", "turf_m": "2",
                                                        "turf_name": "Basis"})
    r = client.get("/surveys/1/results/scales.docx?lang=de")
    assert r.status_code == 200
    import io
    import zipfile

    xml = zipfile.ZipFile(io.BytesIO(r.data)).read("word/document.xml").decode()
    assert "Reichweite (TURF)" in xml and "Basis" in xml and "Zuwachs" in xml


def test_multiple_choice_dialog(app, client, survey):
    from datetime import datetime, timedelta

    from werkzeug.datastructures import MultiDict

    from tests.conftest import add

    add(client, "multiple_choice")                                  # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([
        ("code", "mc"), ("question", "Welche?"), ("answer_mode", "optional"),
        ("option_id", "a"), ("option_code", "1"), ("option_label", "A"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "B"),
        ("option_id", "c"), ("option_code", "3"), ("option_label", "C")]))
    t0 = datetime(2026, 9, 1, 10)
    with app.app_context():
        s = db.session.get(Survey, 1)
        for chosen in (["1"], ["1", "2"], ["2"], ["3"], ["1", "3"], ["2", "3"], []):
            s.responses.append(Response(status=Response.COMPLETED, started_at=t0, answers={"2": chosen},
                                        completed_at=t0 + timedelta(seconds=300)))
        db.session.commit()
    html = client.get("/surveys/1/results?go=1").data.decode()
    assert 'data-turf-open="/surveys/1/results/turf/2"' in html
    part = client.get("/surveys/1/results/turf/2?turf=2&turf_m=1&turf_s=0&turf_s=1",
                      headers={"X-Requested-With": "fetch"}).data.decode()
    assert "Beste Auswahl mit 1 Optionen" in part and "Leiter: beste Auswahl je Größe" in part
    own = re.search(r"Eigene Auswahl.*?<strong>([\d,]+)\s*%</strong>", part, re.S).group(1)
    assert own == "71,4"  # A or B: 5 of the 7 who saw the question (one ticked nothing)
    page = client.get("/surveys/1/results/turf/2").data.decode()
    assert "Reichweite der Optionen" in page and "turf.js" in page
