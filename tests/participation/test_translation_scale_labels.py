"""Scale labels of a Likert matrix on the translation page: a label counts as a standard wording (set per language)
only when the whole list of labels is one, never because a single label happens to equal the same step of the
five-step standard (a six-step agreement scale has "stimme überhaupt nicht zu" and "stimme eher zu" there too).
Such labels stay translatable on the page, in the file export and over the interface; a step left empty in a
translation shows the label of the default language to participants, never a gap (user report 2026-12-15)."""
from sqlalchemy.orm.attributes import flag_modified

from app import api_queries, translation_files, translations
from app.extensions import db
from app.items.likert import AGREEMENT
from app.models import Item, Survey
from tests.conftest import add

SIX = AGREEMENT["de"][6]
ENGLISH = ["Strongly disagree", "Disagree", "Rather disagree", "Rather agree", "Agree", "Strongly agree"]


def likert(app, client, points=6, labels=SIX, en=None):
    add(client, "likert")                                                         # item 2
    with app.app_context():
        item = db.session.get(Item, 2)
        item.config = {**item.config, "points": points}
        texts = {"de": {"question": "Bitte geben Sie an, inwiefern Sie zustimmen.", "labels": list(labels),
                        "statements": {}}}
        if en is not None:
            texts["en"] = {"labels": list(en)}
        item.texts = texts
        flag_modified(item, "config")
        db.session.commit()


def label_fields(app):
    with app.app_context():
        rows, _ = translations.overview(db.session.get(Survey, 1), "en", write=False)
        return {f["path"]: f for u in rows if u.key == "item:2" for f in u.fields if f["path"].startswith("labels.")}


def test_six_step_labels_are_all_translatable(app, client, survey):
    likert(app, client)
    f = label_fields(app)
    assert [f[f"labels.{i}"]["status"] for i in range(6)] == ["missing"] * 6
    for i, text in enumerate(ENGLISH):
        r = client.post("/surveys/1/translation/fieldwork?lang=en", data={"unit": "item:2", "path": f"labels.{i}",
                                                                          "text": text})
        assert r.json["status"] == "ok"
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.labels(item, "en") == ENGLISH


def test_unchanged_five_step_standard_stays_a_standard_wording(app, client, survey):
    likert(app, client, points=5, labels=AGREEMENT["de"][5])
    f = label_fields(app)
    assert {x["status"] for x in f.values()} == {"default"}
    assert f["labels.0"]["target"] == AGREEMENT["en"][5][0]


def test_file_export_and_interface_offer_every_label(app, client, survey):
    likert(app, client)
    with app.app_context():
        s = db.session.get(Survey, 1)
        exported = {row[3] for row in translation_files.export_rows(s, "en", "open")}
        listed = {r["path"]: r["status"] for r in api_queries.translation(s, "en") if r["unit"] == "item:2"}
    assert set(SIX) <= exported
    assert listed["labels.0"] == listed["labels.3"] == "missing"


def test_a_label_left_empty_shows_the_default_language(app, client, survey):
    likert(app, client, en=["", "Disagree", "Rather disagree", "", "Agree", "Strongly agree"])
    with app.app_context():
        item = db.session.get(Item, 2)
        assert item.kind.labels(item, "en") == ["stimme überhaupt nicht zu", "Disagree", "Rather disagree",
                                                "stimme eher zu", "Agree", "Strongly agree"]
    assert label_fields(app)["labels.3"]["status"] == "missing"                  # still open on the page
