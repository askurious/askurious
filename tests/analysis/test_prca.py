"""The penalty-reward contrast analysis (app/prca.py, app/prca_view.py, surveys/prca.py): thresholds, the least squares
fit with robust standard errors against a hand computation, weights, the classification, and the page with its
settings, undo, groups, CSV, results tables and Word table."""
import io
import random
import zipfile
from datetime import datetime, timedelta

import numpy as np
from werkzeug.datastructures import MultiDict

from app import prca, prca_view
from app.extensions import db
from app.models import Item, Response, Survey
from tests.conftest import add

# --- the core ------------------------------------------------------------------------------------------------------


def test_default_steps_and_bounds():
    assert [prca.default_steps(k) for k in (3, 4, 5, 7, 8, 11)] == [1, 1, 2, 2, 3, 3]
    assert prca.steps(5, None) == 2 and prca.steps(5, 1) == 1
    assert prca.steps(5, 3) == 2       # would leave no middle step: the default
    assert prca.steps(4, 2) == 1       # 4 steps: at most one at each end
    assert prca.steps(3, "x") == 1
    d = {"code": "a", "lo": 1, "k": 5}
    assert [prca.dummies(v, d) for v in (1, 2, 3, 4, 5)] == [(1, 0), (1, 0), (0, 0), (0, 1), (0, 1)]
    assert prca.dummies(6, d) is None and prca.dummies(-98, d) is None and prca.dummies("", d) is None
    assert prca.dummies(2, {**d, "low": 1, "high": 1}) == (0, 0)
    assert prca.dummies(0, {"code": "b", "lo": 0, "k": 11}) == (1, 0)   # 0 to 10: three steps at each end
    assert prca.dummies(8, {"code": "b", "lo": 0, "k": 11}) == (0, 1)


def test_fit_matches_hand_computation():
    """OLS coefficients equal (X'X)⁻¹X'y and the HC1 errors the sandwich with n / (n − p); weights 2 equal a row
    taken twice in the coefficients."""
    rng = np.random.default_rng(3)
    X = np.column_stack([np.ones(40), rng.integers(0, 2, 40), rng.integers(0, 2, 40)]).astype(float)
    y = X @ np.array([5.0, -1.5, 0.8]) + rng.normal(0, 1, 40)
    found = prca.fit(y, X)
    beta = np.linalg.solve(X.T @ X, X.T @ y)
    e = y - X @ beta
    A = np.linalg.inv(X.T @ X)
    cov = A @ (X.T * e ** 2) @ X @ A * 40 / 37
    assert np.allclose(found["beta"], beta) and np.allclose(found["se"], np.sqrt(np.diag(cov)))
    assert found["df"] == 37 and 0 < found["r2"] < 1
    w = np.ones(40)
    w[:5] = 2.0
    weighted = prca.fit(y, X, w)
    doubled = prca.fit(np.concatenate([y, y[:5]]), np.vstack([X, X[:5]]))
    assert np.allclose(weighted["beta"], doubled["beta"])
    assert prca.fit(y, np.column_stack([X, X[:, 1]])) is None   # singular


def _rows(n=300, seed=2):
    random.seed(seed)
    rows = []
    for _ in range(n):
        a, b, c = random.randint(1, 5), random.randint(1, 5), random.randint(1, 5)
        y = 5 - 2 * (a <= 2) + 1.5 * (b >= 4) - 1 * (c <= 2) + 1 * (c >= 4) + random.gauss(0, 0.5)
        rows.append({"s": round(y, 2), "a": a, "b": b, "c": c})
    return rows


DRIVERS = [{"code": x, "label": x.upper(), "lo": 1, "k": 5} for x in "abc"]


def test_analyse_classifies_basic_performance_excitement():
    r = prca.analyse(_rows(), "s", DRIVERS)
    cats = {a["code"]: a["category"] for a in r["attributes"]}
    assert cats == {"a": "basic", "b": "excitement", "c": "performance"}
    a = r["attributes"][0]
    assert a["penalty"]["b"] < -1.5 and a["penalty"]["ci"][0] < a["penalty"]["b"] < a["penalty"]["ci"][1]
    assert r["n"] == 300 and r["max_vif"] < 3 and not r["vif_high"]
    assert r["chart"]["rows"][0]["bars"][0]["key"] == "penalty"
    # equal weights change nothing
    same = prca.analyse(_rows(), "s", DRIVERS, [1.0] * 300)
    assert abs(same["attributes"][0]["penalty"]["b"] - a["penalty"]["b"]) < 1e-9 and same["weighted"]


def test_classification_rule_and_small_samples():
    sig = {"b": -1.0, "sig": True}
    ns = {"b": 0.2, "sig": False}
    assert prca.classify(sig, ns) == "basic"
    assert prca.classify(ns, {"b": 1.0, "sig": True}) == "excitement"
    assert prca.classify(sig, {"b": 1.0, "sig": True}) == "performance"
    assert prca.classify(ns, ns) == "unclear" and prca.classify(None, None) == "unclear"
    assert prca.classify({"b": 1.0, "sig": True}, ns) == "unclear"   # a penalty that raises satisfaction
    assert prca.analyse(_rows(12), "s", DRIVERS)["error"] == "too_few"
    # a missing answer leaves the person out
    rows = _rows(100)
    rows[0]["a"] = None
    assert prca.analyse(rows, "s", DRIVERS)["incomplete"] == 1


# --- the page ------------------------------------------------------------------------------------------------------


def _setup(app, client, n=120):
    """Item 2: a Likert matrix with satisfaction (zuf) and three attributes (a, b, c), item 3: a group question."""
    add(client, "likert")
    data = [("code", "m"), ("question", "Wie zufrieden?"), ("points", "5")]
    for sid, code in (("s0", "zuf"), ("s1", "a"), ("s2", "b"), ("s3", "c")):
        data += [("stmt_id", sid), ("stmt_code", code), ("stmt_text", code.upper())]
    client.post("/surveys/1/editor/items/2", data=MultiDict(data))
    add(client, "single_choice")
    client.post("/surveys/1/editor/items/3", data=MultiDict([
        ("code", "grp"), ("question", "Gruppe?"), ("option_id", "o1"), ("option_code", "1"), ("option_label", "Ost"),
        ("option_id", "o2"), ("option_code", "2"), ("option_label", "West")]))
    random.seed(5)
    with app.app_context():
        s = db.session.get(Survey, 1)
        t0 = datetime(2026, 9, 1, 10)
        for i in range(n):
            a, b, c = random.randint(1, 5), random.randint(1, 5), random.randint(1, 5)
            y = 3 - 1.2 * (a <= 2) + 1.2 * (c >= 4) + random.choice((-1, 0, 0, 1))
            y = min(5, max(1, round(y)))
            s.responses.append(Response(status=Response.COMPLETED, started_at=t0, completed_at=t0 + timedelta(seconds=300),
                                        answers={"2": {"s0": y, "s1": a, "s2": b, "s3": c}, "3": "1" if i % 2 else "2"}))
        db.session.commit()


def test_columns_save_undo_and_page(app, client, survey):
    _setup(app, client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        from app import compare

        cols = compare.rating_columns(s)
        assert [c["code"] for c in cols] == ["zuf", "a", "b", "c"] and all(c["driver"] and c["k"] == 5 for c in cols)
    page = client.get("/surveys/1/results/prca").data.decode()
    assert 'name="ziel"' in page and "zuf:" in page
    r = client.get("/surveys/1/results/prca?ziel=zuf")
    assert r.status_code == 302 and "/results/prca/2" in r.headers["Location"]
    # saving needs a driver; then the settings are kept and the page shows the result
    client.post("/surveys/1/results/prca/2/save", data=MultiDict([("prca_target", "zuf")]))
    with app.app_context():
        assert prca_view.saved(db.session.get(Item, 2)) is None
    client.post("/surveys/1/results/prca/2/save", data=MultiDict(
        [("prca_target", "zuf"), ("prca_driver", "a"), ("prca_driver", "b"), ("prca_driver", "c"),
         ("prca_driver", "zuf"), ("prca_low", "")]))
    with app.app_context():
        item = db.session.get(Item, 2)
        assert prca_view.saved(item) == {"target": "zuf", "drivers": ["a", "b", "c"], "low": None, "high": None}
        assert "prca" not in __import__("app.simulator", fromlist=["x"]).without_sim(item.config)
    html = client.get("/surveys/1/results/prca/2").data.decode()
    assert 'class="prca-chart"' in html and "Basisfaktor" in html and "Brandt, D. R. (1988)" in html
    assert "Mikulić, J., &amp; Prebežac, D. (2011)" in html
    # the section "Analysen" of the results page lists it
    assert "/results/prca/2" in client.get("/surveys/1/results?go=1").data.decode()
    # groups
    html = client.get("/surveys/1/results/prca/2?gruppen=3").data.decode()
    assert "Ost" in html and "West" in html
    # CSV
    csv = client.get("/surveys/1/results/prca/2/prca.csv").data.decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("zielgroesse,merkmal") and len(csv.splitlines()) == 4
    # change, then undo
    client.post("/surveys/1/results/prca/2/save", data=MultiDict(
        [("prca_target", "zuf"), ("prca_driver", "a"), ("prca_low", "1"), ("prca_high", "1")]))
    client.post("/surveys/1/results/prca/2/undo")
    with app.app_context():
        assert prca_view.saved(db.session.get(Item, 2))["drivers"] == ["a", "b", "c"]
    client.post("/surveys/1/results/prca/2/delete")
    with app.app_context():
        assert prca_view.saved(db.session.get(Item, 2)) is None
    client.post("/surveys/1/results/prca/2/undo")
    with app.app_context():
        assert prca_view.saved(db.session.get(Item, 2))["target"] == "zuf"


def test_downloads_and_survey_file(app, client, survey):
    _setup(app, client)
    client.post("/surveys/1/results/prca/2/save", data=MultiDict(
        [("prca_target", "zuf"), ("prca_driver", "a"), ("prca_driver", "c")]))
    with app.app_context():
        from app import compare, manuscript_tables, results_tables, transfer

        s = db.session.get(Survey, 1)
        body = results_tables.build(s, page=False)
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            text = z.read("prca.csv").decode("utf-8-sig")
        assert "zuf,a," in text and "zuf,c," in text
        from app.surveys.base import stored_pool

        f = {**stored_pool(s, drop=True), "speed_real": True}
        found = compare.prca_results(s, f)
        doc = manuscript_tables.build(s, {"overview": {"rows": [], "corr": []}, "items": []}, "de", prca=found)
        from docx import Document

        texts = [p.text for p in Document(io.BytesIO(doc)).paragraphs]
        assert any("Penalty-Reward-Kontrastanalyse: zuf" in t for t in texts)
        # the survey file leaves the analysis out (no change of the questionnaire, no difference to a pre-registration)
        dumped = transfer.dump(s, with_files=False)
        likert = next(i for b in dumped["blocks"] for i in b["items"] if i["code"] == "m")
        assert "prca" not in likert["config"]


def test_other_types_hold_no_analysis(app, client, survey):
    _setup(app, client, n=20)
    with app.app_context():
        assert prca_view.rows(db.session.get(Survey, 1)) == []
    assert client.post("/surveys/1/results/prca/3/save").status_code == 404   # a single choice holds no target
