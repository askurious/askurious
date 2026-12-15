"""Stata export (.dta, format 118): app/dta.py writes it, app/export_spss.py fills it like the SPSS and R files.
Read back with pandas (requirements-dev.txt), which reads Stata files on its own."""
import io
import warnings
from datetime import datetime

import pytest
from werkzeug.datastructures import MultiDict

from app import dta
from app.extensions import db
from app.models import Response, Survey
from tests.conftest import add

pd = pytest.importorskip("pandas")


def read(body, **kw):
    """(data frame, variable labels, value labels, data label, notes) as pandas reads the file."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        reader = pd.io.stata.StataReader(io.BytesIO(body), convert_categoricals=False, **kw)
        with reader:
            frame = reader.read()
            return frame, reader.variable_labels(), reader.value_labels(), reader.data_label, body


def test_names_valid_short_and_unique():
    names = dta.stata_names(["ok", "1st", "a-b", "if", "str12", "x" * 40, "x" * 40 + "_2", "ä"])
    assert names["ok"] == "ok" and names["1st"] == "v1st" and names["a-b"] == "a_b"
    assert names["if"] == "v_if" and names["str12"] == "v_str12" and names["ä"] == "_"
    assert len(names["x" * 40]) == 32 and len(set(names.values())) == len(names)
    assert all(len(n) <= 32 for n in names.values())


def test_dates_as_stata_counts():
    assert dta.date_value("date", "1960-01-02") == 1 and dta.date_value("month", "1961-02") == 13
    assert dta.date_value("datetime", "1960-01-01T00:01") == 60000 and dta.date_value("time", "14:30") == 52200000
    assert dta.date_value("date", "kein Datum") is None


def test_writer_labels_missing_long_texts_and_umlauts():
    variables = [
        {"name": "q", "label": "Geschlecht – mit Ümläuten " + "x" * 100, "kind": "num",
         "value_labels": {1.0: "weiblich", 2.0: "männlich", -1.0: "weiß nicht", 1.5: "halb"}, "missing": {-1.0: 0, -2.0: 1}},
        {"name": "t", "label": "Text", "kind": "str"},
        {"name": "lang", "label": "", "kind": "str"},
        {"name": "d", "label": "Datum", "kind": "num", "format": "%td"},
    ]
    long_text = "Grüße ☺ " * 400                                    # over 2045 bytes: strL
    rows = [[1, "äöü", long_text, dta.date_value("date", "1987-05-23")], [-1, None, None, None],
            [-2, "", "kurz", 0], [2, "x", "", None]]
    body = dta.write(variables, rows, label="Umfrage Ü", notes=["umbenannt: a-b -> a_b"])
    frame, labels, value_labels, title, _ = read(body, convert_missing=True, convert_dates=False)
    assert list(frame.columns) == ["q", "t", "lang", "d"] and title == "Umfrage Ü"
    assert labels["q"].startswith("Geschlecht – mit Ümläuten") and len(labels["q"]) == 80 and labels["q"].endswith("…")
    q = list(frame["q"])
    assert q[0] == 1 and str(q[1]) == ".a" and str(q[2]) == ".b" and q[3] == 2
    assert value_labels["q"][1] == "weiblich" and value_labels["q"][2] == "männlich"
    assert value_labels["q"][dta.LONG_MISSING + 1] == "weiß nicht [-1]" and value_labels["q"][dta.LONG_MISSING + 2] == "[-2]"
    assert 1.5 not in value_labels["q"]                              # Stata labels whole numbers only
    assert list(frame["t"]) == ["äöü", "", "", "x"] and frame["lang"][0] == long_text and frame["lang"][1] == ""
    plain, *_ = read(body)
    assert plain["d"][0] == pd.Timestamp("1987-05-23") and pd.isna(plain["d"][1]) and pd.isna(plain["q"][1])
    assert b"umbenannt: a-b -> a_b" in body and b"_dta" in body
    assert read(dta.write(variables, []))[0].empty


def test_stata_export_of_a_survey(app, client, survey):
    add(client, "single_choice")                                    # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict([
        ("code", "gender"), ("question", "Geschlecht?"), ("option_id", "a"), ("option_code", "1"), ("option_label", "weiblich"),
        ("option_id", "b"), ("option_code", "2"), ("option_label", "männlich")]))
    add(client, "text_input")                                       # 3
    client.post("/surveys/1/editor/items/3", data={"code": "kommentar_mit_einem_sehr_langen_namen_x",
                                                   "question": "Ihr Kommentar"})
    long_text = "Grüße " * 500
    with app.app_context():
        s = db.session.get(Survey, 1)
        for g, c in (("1", "gut ☺"), ("2", long_text)):
            s.responses.append(Response(status=Response.COMPLETED, completed_at=datetime(2026, 9, 2),
                                        started_at=datetime(2026, 9, 2), answers={"2": g, "3": c}))
        db.session.commit()
    html = client.get("/surveys/1/data").data.decode()
    assert "Stata (.dta)" in html and 'export/data.dta"' in html
    r = client.get("/surveys/1/export/data.dta")
    assert r.status_code == 200 and r.headers["Content-Disposition"].endswith('.dta"')
    frame, labels, value_labels, title, body = read(r.data)
    assert list(frame["gender"]) == [1, 2] and labels["gender"] == "Geschlecht?"
    assert value_labels["gender"] == {1: "weiblich", 2: "männlich"}
    name = dta.stata_names(["kommentar_mit_einem_sehr_langen_namen_x"])["kommentar_mit_einem_sehr_langen_namen_x"]
    assert len(name) == 32 and frame[name][0] == "gut ☺" and frame[name][1] == long_text
    assert f"kommentar_mit_einem_sehr_langen_namen_x -> {name}".encode() in body
    book = client.get("/surveys/1/export/codebook.csv").data.decode("utf-8-sig")
    assert f"in Stata (.dta) als „{name}“" in book


def test_every_missing_code_becomes_an_extended_missing_value(app, client, survey, monkeypatch):
    from app import export_spss

    add(client, "single_choice")                                    # 2
    client.post("/surveys/1/editor/items/2", data=MultiDict(
        [("code", "q"), ("question", "Frage?")]
        + [x for n in range(1, 7) for x in (("option_id", f"o{n}"), ("option_code", str(n)), ("option_label", f"Antwort {n}"))]))
    with app.app_context():
        s = db.session.get(Survey, 1)
        for code in ("1", "3", "4", "5", "6"):
            s.responses.append(Response(status=Response.COMPLETED, completed_at=datetime(2026, 9, 2),
                                        started_at=datetime(2026, 9, 2), answers={"2": code}))
        db.session.commit()
        kind = type(s.blocks[1].items[0].kind)
        monkeypatch.setattr(kind, "missing_codes", lambda self, item, column: ["3", "4", "5", "6"])
        frame, _, value_labels, _, _ = read(export_spss.stata_dta(s), convert_missing=True)
    assert [str(v) for v in frame["q"]] == ["1.0", ".a", ".b", ".c", ".d"]
    assert value_labels["q"][dta.LONG_MISSING + 1] == "Antwort 3 [3]" and value_labels["q"][1] == "Antwort 1"


def test_viewer_cannot_download_dta(app, client, survey):
    from tests.accounts.test_roles import _join, _login_other

    _join(app, "viewer")
    _login_other(app, client)
    assert client.get("/surveys/1/export/data.dta").status_code == 302

