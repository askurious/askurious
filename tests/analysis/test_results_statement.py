"""The one statement of a matrix in the results (Ralf, 2026-12-15): a Likert scale with a single statement showed only
the matrix question („Wie sehr stimmst du der folgenden Aussage zu?“) as heading; which statement was asked stood
nowhere, because the head of a column with its label only appears with several columns."""
from datetime import datetime, timedelta

from werkzeug.datastructures import MultiDict

from app import results
from app.extensions import db
from app.models import Response, Survey
from tests.conftest import add

QUESTION = "Wie sehr stimmst du der folgenden Aussage zu?"
STATEMENT = "Ich nutze regelmäßig den Hochschulsport."


def _likert(app, client, statements, values):
    form = [("code", "STUD_UNISPORT"), ("question", QUESTION), ("points", "5"), ("labeling", "full"),
            ("level", "ordinal")]
    for j, text in enumerate(statements):
        form += [("stmt_id", f"s{j + 1}"), ("stmt_code", ""), ("stmt_text", text)]
    add(client, "likert")
    client.post("/surveys/1/editor/items/2", data=MultiDict(form))
    with app.app_context():
        s = db.session.get(Survey, 1)
        t0 = datetime(2026, 12, 1, 10)
        for i, v in enumerate(values):
            s.responses.append(Response(status=Response.COMPLETED, started_at=t0, completed_at=t0 + timedelta(seconds=300 + i),
                                        answers={"2": {f"s{j + 1}": v for j in range(len(statements))}}))
        db.session.commit()


def _entry(app):
    with app.app_context():
        r = results.compute(db.session.get(Survey, 1))
        return next(e for e in r["items"] if e["item"].code == "STUD_UNISPORT")


def test_a_single_statement_is_named_on_the_results_page(app, client, survey):
    _likert(app, client, [STATEMENT], [1, 2, 4])
    assert _entry(app)["statement"] == STATEMENT
    html = client.get("/surveys/1/results").data.decode()
    section = html.split('id="res-STUD_UNISPORT"', 1)[1].split("</section>", 1)[0]
    assert QUESTION in section and STATEMENT in section


def test_several_statements_keep_their_heads_and_no_statement(app, client, survey):
    _likert(app, client, [STATEMENT, "Ich treibe in meiner Freizeit Sport."], [1, 3, 5])
    assert _entry(app)["statement"] == ""
    section = client.get("/surveys/1/results").data.decode().split('id="res-STUD_UNISPORT"', 1)[1]
    assert STATEMENT in section and "Ich treibe in meiner Freizeit Sport." in section


def test_a_question_with_its_own_column_gets_no_statement(app, client, survey):
    """A single choice question: its one column is the question itself, nothing to add."""
    add(client, "single_choice")
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.responses.append(Response(status=Response.COMPLETED, answers={"2": "1"}))
        db.session.commit()
        entries = results.compute(db.session.get(Survey, 1))["items"]
    assert entries and all(not e.get("statement") for e in entries)


def test_the_report_names_the_statement_below_the_question(app, client, survey):
    from app import results_pdf
    from tests.exports.test_results_pdf import _flow_text

    _likert(app, client, [STATEMENT], [1, 2, 4])
    e = _entry(app)
    with app.app_context():
        text = " ".join(_flow_text(results_pdf._item(results_pdf.Report(None, "de"), e, "1")).split())
    assert QUESTION in text and STATEMENT in text
