"""Mahalanobis distance and psychometric synonyms over the pool (app/careless.py, app/quality.py; E2, 2026-12-15).
Reference values from R 4.2.1 with the package careless 1.2.1 as an independent way: mahad(x, plot = FALSE) and
psychsyn(x, critval = .60) over the fixed data ROWS (40 persons, 8 statements, drawn in R with set.seed(7)); the
numbers are fixed here."""
import math

from werkzeug.datastructures import MultiDict

from app import careless, export, quality
from app.extensions import db
from app.models import Response, Survey
from tests.conftest import add

ROWS = [[5, 5, 5, 5, 4, 5, 4, 4],
        [2, 3, 2, 2, 2, 3, 2, 1],
        [1, 5, 1, 5, 1, 5, 1, 5],
        [2, 2, 3, 3, 2, 1, 2, 2],
        [1, 2, 3, 3, 2, 3, 3, 3],
        [2, 3, 2, 1, 4, 2, 2, 2],
        [4, 4, 4, 3, 4, 5, 5, 5],
        [3, 3, 3, 3, 4, 4, 3, 4],
        [2, 2, 3, 2, 2, 3, 3, 4],
        [5, 5, 4, 5, 5, 5, 4, 5],
        [4, 3, 2, 3, 2, 2, 3, 2],
        [5, 5, 5, 5, 1, 4, 3, 4],
        [5, 5, 5, 5, 3, 3, 4, 4],
        [3, 4, 3, 3, 5, 5, 5, 5],
        [5, 5, 5, 5, 4, 3, 4, 4],
        [3, 3, 4, 4, 3, 4, 3, 3],
        [3, 2, 2, 2, 1, 1, 1, 2],
        [2, 3, 3, 3, 4, 3, 4, 4],
        [3, 3, 3, 2, 3, 2, 3, 4],
        [4, 5, 4, 4, 2, 2, 3, 1],
        [4, 3, 5, 4, 3, 3, 3, 2],
        [4, 3, 5, 3, 2, 3, 3, 5],
        [4, 5, 5, 5, 5, 4, 3, 4],
        [1, 2, 1, 2, 4, 4, 3, 4],
        [5, 5, 5, 4, 4, 3, 3, 3],
        [2, 3, 3, 4, 5, 4, 5, 4],
        [4, 3, 4, 4, 3, 5, 5, 2],
        [4, 4, 4, 3, 4, 4, 4, 5],
        [2, 2, 1, 2, 4, 4, 4, 4],
        [3, 2, 2, 2, 5, 4, 4, 4],
        [2, 2, 1, 3, 4, 4, 4, 3],
        [4, 4, 5, 3, 2, 3, 2, 2],
        [4, 3, 3, 3, 2, 3, 2, 2],
        [3, 3, 2, 3, 1, 1, 3, 2],
        [2, 3, 2, 3, 1, 2, 1, 1],
        [3, 2, 3, 1, 3, 2, 1, 2],
        [3, 3, 4, 4, 3, 2, 2, 2],
        [2, 2, 2, 2, 3, 2, 1, 2],
        [3, 4, 2, 3, 4, 3, 2, 3],
        [4, 3, 4, 3, 5, 5, 5, 5]]
MAHAD = [4.5916762405, 9.1896751619, 27.3944933967, 7.5052898247, 9.3033420055]  # mahad(), the first five
PSYCHSYN = [0.4472135955, -0.5773502692, 0.3333333333, 0.5000000000, 0.5477225575]  # psychsyn(), the first five


def test_mahalanobis_as_careless_mahad():
    per_row, df, complete = careless.mahalanobis([list(map(float, r)) for r in ROWS])
    assert df == 8 and complete == 40
    for (d2, p), ref in zip(per_row, MAHAD, strict=False):
        assert math.isclose(d2, ref, rel_tol=1e-9) and 0 < p < 1
    # the χ² limit at p = .001 with 8 df is 26.12 (tables of the χ² distribution)
    assert math.isclose(careless.chi2_critical(8, 0.001), 26.1245, abs_tol=1e-3)
    assert per_row[2][1] < careless.MAHAL_P < per_row[0][1]


def test_mahalanobis_needs_complete_persons():
    rows = [list(map(float, r)) for r in ROWS[:17]]          # 17 < 8 + 10
    assert careless.mahalanobis(rows) is None
    rows = [list(map(float, r)) for r in ROWS]
    rows[0][0] = None
    per_row, _df, complete = careless.mahalanobis(rows)
    assert per_row[0] is None and complete == 39


def test_synonyms_as_careless_psychsyn():
    per_row, pairs = careless.synonyms([list(map(float, r)) for r in ROWS])
    assert pairs >= careless.MIN_PAIRS
    for value, ref in zip(per_row, PSYCHSYN, strict=False):
        assert math.isclose(value, ref, abs_tol=5e-4)
    # fewer than five synonyms: nothing
    assert careless.synonyms([[1.0, 2.0, 3.0], [2.0, 2.0, 1.0], [3.0, 1.0, 2.0]]) is None


def test_quality_page_and_flags(app, client, survey):
    add(client, "likert")                                                       # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict(
        [("code", "skala"), ("points", "5"), ("labeling", "full"), ("level", "metric")]
        + [pair for k in range(1, 9) for pair in (("stmt_id", f"s{k}"), ("stmt_code", ""), ("stmt_text", f"A{k}"))]))
    with app.app_context():
        for row in ROWS:
            db.session.add(Response(survey_id=1, status=Response.COMPLETED, source="real",
                                    answers={"2": {f"s{k}": v for k, v in enumerate(row, start=1)}}))
        s = db.session.get(Survey, 1)
        s.quality_rules = {"flags": ["mahal", "synonym"], "min": 1}
        db.session.commit()
    with app.test_request_context("/"):
        s = db.session.get(Survey, 1)
        found = quality.summary(s)
        rows = {r["column"]: r for r in found["rows"]}
        crit = careless.chi2_critical(8, 0.001)
        per_row = careless.mahalanobis([list(map(float, r)) for r in ROWS])[0]
        assert rows["qc_mahal"]["notable"] == sum(d2 > crit for d2, _p in per_row) >= 1
        assert "df = 8" in rows["qc_mahal"]["rule"] and rows["qc_synonym"]["rule"]
        assert {"mahal", "synonym"} <= {key for key, *_ in found["flags"]}
        items = export._items(s)
        responses = sorted(db.session.scalars(db.select(Response).filter_by(survey_id=1)), key=lambda r: r.id)
        ctx = quality.context(s, items, responses)
        third = responses[2]
        values = quality.values(s, third, ctx)
        assert math.isclose(values["qc_mahal"], 27.39, abs_tol=0.005) and values["qc_flags"] >= 1
        assert ("qc_mahal", quality.CARELESS_COLUMNS[0][1]) in quality.columns(items)


def test_too_few_says_so(app, client, survey):
    add(client, "likert")                                                       # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict(
        [("code", "skala"), ("points", "5"), ("labeling", "full"), ("level", "metric")]
        + [pair for k in range(1, 9) for pair in (("stmt_id", f"s{k}"), ("stmt_code", ""), ("stmt_text", f"A{k}"))]))
    with app.app_context():
        for row in ROWS[:10]:
            db.session.add(Response(survey_id=1, status=Response.COMPLETED, source="real",
                                    answers={"2": {f"s{k}": v for k, v in enumerate(row, start=1)}}))
        db.session.commit()
    with app.test_request_context("/"):
        found = quality.summary(db.session.get(Survey, 1))
        rows = {r["column"]: r for r in found["rows"]}
        assert rows["qc_mahal"]["notable"] is None and "Zu wenige" in rows["qc_mahal"]["note"]
        assert "18" in rows["qc_mahal"]["note"] and "mahal" not in {key for key, *_ in found["flags"]}
