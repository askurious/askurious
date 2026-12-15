"""The page "Datensatz ansehen" below the tab Export (app/dataset_view.py, app/surveys/dataset.py; concept
"Einsehen des aktuellen Datensatzes", Ralf 2026-12-15): the same rows as the CSV download, labels or codes, search,
sort and pages, groups by block, the kept table, the role and the access log once per day."""
import csv
import io

from werkzeug.datastructures import MultiDict

from app import dataset_view
from app.extensions import db
from app.models import AccessLog, Response, Survey
from tests.conftest import add, allow
from tests.editor.test_linked import OTHER


def _questions(app, client, answers):
    add(client, "likert")  # item 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([
        ("code", "L"), ("question", "Wie sehr?"), ("points", "5"), ("labeling", "full"),
        ("stmt_id", "s1"), ("stmt_code", "L_1"), ("stmt_text", "Erste")]))
    add(client, "text_input")  # item 3
    client.post("/surveys/1/editor/items/3", data={"code": "T", "question": "Was noch?"})
    with app.app_context():
        s = db.session.get(Survey, 1)
        for likert, text in answers:
            s.responses.append(Response(source="real", status=Response.COMPLETED,
                                        answers={"2": {"s1": likert}, "3": text}))
        db.session.commit()


def _rows(client, **args):
    r = client.get("/surveys/1/dataset/rows", query_string=args)
    assert r.status_code == 200, r.status_code
    assert r.headers["Cache-Control"] == "no-store"
    return r.get_json()


def _column(found, name):
    i = [c["name"] for c in found["columns"]].index(name)
    return [row["cells"][i] for row in found["rows"]]


def test_the_table_has_the_rows_of_the_csv_with_labels_or_codes(app, client, survey):
    _questions(app, client, [(4, "Mehr Busse"), (2, "")])
    found = _rows(client)
    body = client.get("/surveys/1/export/data.csv").data.decode("utf-8-sig")
    download = list(csv.DictReader(io.StringIO(body)))
    assert [c["name"] for c in found["columns"]] == list(download[0])
    assert found["total"] == found["matched"] == 2 and found["pages"] == 1
    assert _column(found, "L_1") == ["stimme eher zu", "stimme eher nicht zu"]
    assert _column(_rows(client, codes="1"), "L_1") == [4, 2]
    assert _column(found, "T") == ["Mehr Busse", None]  # an empty answer is no value


def test_search_sort_and_pages(app, client, survey):
    _questions(app, client, [(n % 5 + 1, f"Antwort {n}") for n in range(25)])
    first = _rows(client, n=10)
    assert first["pages"] == 3 and len(first["rows"]) == 10 and first["rows"][0]["n"] == 1
    third = _rows(client, n=10, page=3)
    assert len(third["rows"]) == 5 and third["rows"][0]["n"] == 21
    assert _rows(client, n=7)["per"] == 20  # only 10, 20 or 50
    found = _rows(client, q="antwort 1")  # any case; "Antwort 1", "Antwort 10" … "Antwort 19"
    assert found["matched"] == 11 and found["total"] == 25
    assert _rows(client, q="stimme eher zu")["matched"] == 5  # the labels are searched too
    down = _column(_rows(client, sort="L_1", desc="1", codes="1", n=50), "L_1")
    assert down == sorted(down, reverse=True)


def test_columns_are_grouped_by_block(app, client, survey):
    _questions(app, client, [(3, "x")])
    found = _rows(client)
    groups = {c["name"]: c["group"] for c in found["columns"]}
    keys = [g["key"] for g in found["groups"]]
    assert keys[0] == "meta" and groups[found["columns"][0]["name"]] == "meta"
    assert groups["L_1"] == groups["T"] and groups["L_1"].startswith("b")
    assert len(set(keys)) == len(keys)


def test_the_table_is_kept_until_the_data_change(app, client, survey, monkeypatch):
    _questions(app, client, [(3, "x")])
    built = []
    real = dataset_view.build
    monkeypatch.setattr(dataset_view, "build", lambda *a, **k: built.append(1) or real(*a, **k))
    _rows(client)
    _rows(client, page=1, q="x")
    assert len(built) == 1
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.responses.append(Response(source="real", status=Response.COMPLETED, answers={"2": {"s1": 1}}))
        db.session.commit()
    assert _rows(client)["total"] == 2 and len(built) == 2


def _member(app, client, role):
    client.post("/surveys/1/members", data={"orcid": OTHER, "name": "Kollegin", "role": role})
    other = app.test_client()
    other.get(f"/auth/dev-login?orcid={OTHER}&name=Kollegin")
    other.post("/terms/", data={"accept": "1"})
    return other


def test_only_who_may_download_sees_it(app, client, survey):
    _questions(app, client, [(3, "x")])
    allow(app, OTHER)
    viewer = _member(app, client, "viewer")
    for path in ("/surveys/1/dataset", "/surveys/1/dataset/rows"):
        assert viewer.get(path).status_code in (302, 403), path
    assert "/surveys/1/dataset" not in viewer.get("/surveys/1/data").get_data(as_text=True)
    page = client.get("/surveys/1/dataset")
    assert page.status_code == 200 and page.headers["Cache-Control"] == "no-store"
    assert "/surveys/1/dataset" in client.get("/surveys/1/data").get_data(as_text=True)


def test_the_access_log_has_one_row_per_day(app, client, survey):
    _questions(app, client, [(3, "x")])
    client.get("/surveys/1/dataset")
    _rows(client)
    _rows(client, page=2)
    with app.app_context():
        rows = db.session.scalars(db.select(AccessLog).where(AccessLog.action == "Datensatz angesehen")).all()
    assert len(rows) == 1 and rows[0].survey_id == 1
