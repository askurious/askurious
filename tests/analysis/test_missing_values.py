"""Missing values over the pool (app/missing_values.py, app/missing_overview.py; E4, 2026-12-15). Little's MCAR test
against the documented result of naniar::mcar_test(airquality) in R (statistic 35.1, df 14, p.value 0.00142, 4 missing
patterns) as an independent reference; the data are R's airquality, written out with write.csv."""
import csv
import math
import random
from pathlib import Path

from werkzeug.datastructures import MultiDict

from app import missing_overview, missing_values, quality
from app.extensions import db
from app.models import Response, Survey
from tests.conftest import add

AIRQUALITY = Path(__file__).resolve().parents[1] / "data" / "airquality.csv"


def _airquality():
    with open(AIRQUALITY, encoding="utf-8") as f:
        return [[float(v) if v else None for v in row] for row in list(csv.reader(f))[1:]]


def test_little_as_naniar_mcar_test():
    found = missing_values.little(_airquality())
    assert math.isclose(found["chi2"], 35.1, abs_tol=0.05) and found["df"] == 14
    assert math.isclose(found["p"], 0.00142, abs_tol=5e-6) and found["patterns"] == 4 and found["n"] == 153


def test_em_estimates_complete_data_as_plain_moments():
    rows = [[1.0, 2.0], [2.0, 1.0], [3.0, 5.0], [4.0, 3.0]]
    mu, sigma = missing_values.em_normal(__import__("numpy").array(rows))
    assert list(mu) == [2.5, 2.75] and math.isclose(sigma[0][1], 0.875)  # divisor n: 3.5 / 4
    assert missing_values.little(rows) is None  # nothing missing: no test
    assert missing_values.little([[1.0, None]]) is None


def test_overview_counts_only_what_was_shown(app, client, survey):
    add(client, "text_input")                                                   # 2
    client.post("/surveys/1/editor/items/2", data={"code": "alter", "question": "Alter?", "validation": "integer",
                                                   "answer_mode": "optional"})
    add(client, "text_input")                                                   # 3
    client.post("/surveys/1/editor/items/3", data={"code": "groesse", "question": "Größe?", "validation": "integer",
                                                   "answer_mode": "optional"})
    add(client, "likert")                                                       # 4
    client.post("/surveys/1/editor/items/4", data=MultiDict(
        [("code", "skala"), ("points", "5"), ("labeling", "full"), ("level", "metric"), ("answer_mode", "optional")]
        + [pair for k in (1, 2) for pair in (("stmt_id", f"s{k}"), ("stmt_code", ""), ("stmt_text", f"A{k}"))]))
    data = _airquality()[:60]
    with app.app_context():
        from app import runtime

        layout = runtime.build_layout(db.session.get(Survey, 1), random.Random(1))  # the path: what was shown
        for row in data:
            answers = {"2": str(int(row[0])) if row[0] is not None else "",
                       "3": str(int(row[1])) if row[1] is not None else "",
                       "4": {"s1": int(row[4]) % 5 + 1, "s2": int(row[5]) % 5 + 1}}
            db.session.add(Response(survey_id=1, status=Response.COMPLETED, source="real", answers=answers,
                                    layout=layout))
        db.session.commit()
    with app.test_request_context("/"):
        s = db.session.get(Survey, 1)
        m = quality.summary(s)["missing"]
        by_code = {q["code"]: q for q in m["questions"]}
        gone_ozone = sum(r[0] is None for r in data)
        assert by_code["alter"]["shown"] == 60 and by_code["alter"]["missing"] == gone_ozone
        assert math.isclose(by_code["alter"]["share"], gone_ozone / 60)
        assert by_code["skala"]["missing"] == 0
        gone_solar = sum(r[1] is None for r in data)
        assert by_code["groesse"]["missing"] == ("< 5" if gone_solar < 5 else gone_solar)
        assert m["variables"] == 4 and m["little"] and "Littles MCAR-Test: χ²(" in m["sentence"]
        assert all(p["n"] >= 5 for p in m["patterns"])


def test_small_counts_and_hidden_questions():
    item = type("I", (), {"id": 2, "code": "x", "kind": None})()
    responses = [Response(id=i, answers={}) for i in range(1, 8)]
    per_person = ([{"_missing": [(2, "2", True)]}] * 3 + [{"_missing": [(2, "2", False)]}] * 3
                  + [{"_missing": []}])  # the seventh never saw the question
    m = missing_overview.build([item], responses, per_person)
    [q] = m["questions"]
    assert q["shown"] == 6 and q["missing"] == "< 5" and q["share"] is None and m["patterns"] == [] and m["rest"] == 1
