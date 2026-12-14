"""The standard consent text folds its supplementary sections on the participant page (Ralf 2026-12-14): with the
tick "Ergänzende Abschnitte zum Aufklappen" (config fold_sections, on for new consents) ethics, compensation, the same
questions, separate details and the sentences on what is recorded beyond the answers are sections to unfold; who runs
the study, what the data are for, anonymity, deleting, the rights and the contact stay in view. Only the page folds:
the stored text and every export stay whole."""
import re

from app import export_documents
from app.extensions import db
from app.items import get as get_kind
from app.items.consent import FOLD
from app.models import Item, Survey
from tests.conftest import add, fill_consent


def _standard(app, fold=True, lang="de"):
    """Item 1 with the standard text in `lang`, recording paradata and page times, with or without the tick."""
    with app.app_context():
        survey = db.session.get(Survey, 1)
        survey.paradata, survey.page_timing = True, True
        item = db.session.get(Item, 1)
        kind = get_kind("consent")
        item.config = {**item.config, FOLD: fold}
        texts = dict(item.texts or {})
        texts[lang] = {**texts.get(lang, {}), "body": kind.template_body(item, lang)}
        item.texts = texts
        db.session.commit()
        return kind.template_body(item, lang)


def _folded(app, lang="de"):
    with app.app_context():
        item = db.session.get(Item, 1)
        return get_kind("consent").folded_body(item, lang), get_kind("consent").shown_body(item, lang)


def test_new_consents_fold_and_earlier_ones_do_not(app, client, survey):
    assert get_kind("consent").default_config()[FOLD] is True
    with app.app_context():
        assert db.session.get(Item, 1).config.get(FOLD) is True  # a new survey's consent
        item = db.session.get(Item, 1)
        item.config = {k: v for k, v in item.config.items() if k != FOLD}  # a consent made before the tick
        db.session.commit()
        kind = get_kind("consent")
        assert kind.folded_body(item, "de") == kind.shown_body(item, "de")


def test_supplementary_sections_fold_and_the_core_stays_in_view(app, client, survey):
    fill_consent(client)
    _standard(app)
    folded, shown = _folded(app)
    assert "<details>\n<summary>Vergütung</summary>\n\nFür die Teilnahme erhalten Sie keine Vergütung.\n\n</details>" in folded
    assert "<summary>Was zusätzlich erfasst wird</summary>" in folded
    recorded = folded.split("<summary>Was zusätzlich erfasst wird</summary>")[1].split("</details>")[0]
    assert "grobe technische Angaben" in recorded and "wie lange Sie auf jeder Seite" in recorded
    anonymity = next(p for p in folded.split("\n\n") if p.startswith("**Anonymität und Datenschutz"))
    assert "technische Angaben" not in anonymity and "ohne Namen" in anonymity and "  " not in anonymity
    for head in ("Worum geht es?", "Ablauf und Dauer", "Freiwilligkeit", "Datenverarbeitung und Ihre Rechte",
                 "Verantwortlich"):
        assert f"**{head}" in folded and f"<summary>{head}" not in folded
    # nothing is lost: without the headings, every sentence of the text is still there
    unlabelled = re.sub(r"<summary>.*?</summary>|</?details>|\*\*[^*]+\*\*", " ", folded)
    for sentence in re.sub(r"\*\*[^*]+\*\*", " ", shown).replace("\n", " ").split(". "):
        assert " ".join(sentence.split())[:40] in " ".join(unlabelled.split())


def test_english_and_an_untouched_text_of_ones_own(app, client, survey):
    fill_consent(client)
    _standard(app, lang="en")
    folded, _ = _folded(app, "en")
    assert "<summary>Compensation</summary>" in folded and "<summary>What else we record</summary>" in folded
    with app.app_context():
        item = db.session.get(Item, 1)
        own = "**Worum geht es?** Eine Studie.\n\n<details>\n<summary>Mehr</summary>\n\nText\n\n</details>"
        item.texts = {**item.texts, "de": {**item.texts["de"], "body": own}}
        db.session.commit()
        assert get_kind("consent").folded_body(item, "de") == get_kind("consent").shown_body(item, "de")


def test_without_the_tick_nothing_folds(app, client, survey):
    fill_consent(client)
    _standard(app, fold=False)
    folded, shown = _folded(app)
    assert folded == shown and "<details>" not in folded


def test_the_tick_in_the_editor_and_the_participant_page(app, client, survey):
    fill_consent(client)  # the editor form without the tick switches it off
    with app.app_context():
        assert db.session.get(Item, 1).config[FOLD] is False
    page = client.get("/surveys/1/editor/items/1").data.decode()
    assert 'name="fold_sections"' in page
    body = _standard(app, fold=False).replace("[Kurze Beschreibung der Studie]", "Eine Studie.")  # no gap at the start
    add(client, "info")
    client.post("/surveys/1/editor/items/2", data={"code": "hi", "question": "Hallo"})
    client.post("/surveys/1/editor/items/1", data={
        "code": "consent", "question": "Einwilligung", "body": body, "duration": "5", "confirm_voluntary": "1",
        "confirm_data": "1", "confirm_commitment": "1", "agree": "Weiter", "disagree": "Nein", "fold_sections": "1"})
    with app.app_context():
        item = db.session.get(Item, 1)
        assert item.config[FOLD] is True and item.texts["de"]["body"] == body  # the stored text stays whole
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})
    with app.app_context():
        survey_ = db.session.get(Survey, 1)
        url, md = f"/s/{survey_.code}", export_documents.questionnaire_md(survey_)
    page = app.test_client().get(url).data.decode()
    assert "<details><summary>Vergütung</summary>" in page and "<details><summary>Was zusätzlich erfasst wird</summary>" in page
    assert "<summary>" not in md and "Was zusätzlich erfasst wird" not in md  # the export as stored, whole
