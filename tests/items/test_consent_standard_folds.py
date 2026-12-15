"""The standard consent text as a layered notice on the participant page (Ralf 2026-12-14/15, WP260 of the Art. 29
group): with the tick fold_sections (on for new consents) everything needed to decide stays in view up to "Kontakt"
(ethics and compensation as sentences of open paragraphs, withdrawal and deleting together, one line on what is also
recorded, the controller, a link to the privacy page), and only the details of what is recorded beyond the answers and
the separate details follow as sections to unfold. Only the page changes: the stored text and every export stay whole."""
import re

from app import export_documents
from app.extensions import db
from app.items import consent as consent_mod
from app.items import get as get_kind
from app.items.consent import FOLD
from app.models import Item, Survey
from tests.conftest import add, fill_consent


def _standard(app, fold=True, lang="de", **config):
    """Item 1 with the standard text in `lang`, recording paradata and page times, with or without the tick."""
    with app.app_context():
        survey = db.session.get(Survey, 1)
        survey.paradata, survey.page_timing = True, True
        item = db.session.get(Item, 1)
        kind = get_kind("consent")
        item.config = {**item.config, FOLD: fold, **config}
        texts = dict(item.texts or {})
        texts[lang] = {**texts.get(lang, {}), "body": kind.template_body(item, lang)}
        item.texts = texts
        db.session.commit()
        return kind.template_body(item, lang)


def _folded(app, lang="de", controller=""):
    with app.app_context():
        item = db.session.get(Item, 1)
        kind = get_kind("consent")
        return kind.folded_body(item, lang, kind.controller_sentence(item, lang, controller)), kind.shown_body(item, lang)


def _paragraph(text, head):
    return next(p for p in text.split("\n\n") if p.startswith(f"**{head}"))


def test_new_consents_fold_and_earlier_ones_do_not(app, client, survey):
    assert get_kind("consent").default_config()[FOLD] is True
    with app.app_context():
        assert db.session.get(Item, 1).config.get(FOLD) is True  # a new survey's consent
        item = db.session.get(Item, 1)
        item.config = {k: v for k, v in item.config.items() if k != FOLD}  # a consent made before the tick
        db.session.commit()
        kind = get_kind("consent")
        assert kind.folded_body(item, "de") == kind.shown_body(item, "de")


def test_the_core_stays_open_and_the_details_fold_after_the_contact(app, client, survey):
    fill_consent(client)
    _standard(app, ethics=True)
    folded, shown = _folded(app)
    core, _, tail = folded.partition("<details>")
    assert _paragraph(core, "Kontakt") == core.strip().split("\n\n")[-1]  # every fold comes after "Kontakt"
    assert "<summary>Was zusätzlich erfasst wird</summary>" in tail and "<summary>Vergütung" not in folded
    assert "Für die Teilnahme erhalten Sie keine Vergütung." in _paragraph(core, "Ablauf und Dauer")  # E2
    assert "von einer Ethikkommission geprüft" in _paragraph(core, "Worum geht es?")  # E3
    anonymity = _paragraph(core, "Anonymität und Datenschutz")
    assert "grobe technische Angaben" not in anonymity and "  " not in anonymity
    # E5: the line names what the fold details
    assert ("Außer Ihren Antworten erfassen wir Gerät und Browser in groben Klassen und die Zeit je Seite; Einzelheiten "
            "stehen am Ende unter „Was zusätzlich erfasst wird“.") in anonymity
    recorded = tail.split("<summary>Was zusätzlich erfasst wird</summary>")[1].split("</details>")[0]
    assert "grobe technische Angaben" in recorded and "wie lange Sie auf jeder Seite" in recorded
    # E8: withdrawal and deleting together, after the use of the data, before the rights
    heads = [re.match(r"\*\*([^*:]+)", p).group(1) for p in core.strip().split("\n\n")]
    assert heads.index("Widerruf und Löschen") == heads.index("Verwendung der Daten") + 1
    assert heads.index("Datenverarbeitung und Ihre Rechte") == heads.index("Widerruf und Löschen") + 1
    withdrawal = _paragraph(core, "Widerruf und Löschen")
    assert "widerrufen" in withdrawal and ("Datenschutzseite dieser Befragung selbst löschen" in withdrawal
                                           or "Löschcode" in withdrawal)
    assert "widerrufen" not in _paragraph(core, "Datenverarbeitung und Ihre Rechte")
    # nothing is lost: without the headings, every sentence of the text is still there
    unlabelled = re.sub(r"<summary>.*?</summary>|</?details>|\*\*[^*]+\*\*", " ", folded)
    for paragraph in re.sub(r"\*\*[^*]+\*\*", " ", shown).split("\n\n"):
        for sentence in paragraph.replace("\n", " ").split(". "):
            assert " ".join(sentence.split())[:40] in " ".join(unlabelled.split())


def test_the_controller_joins_responsible(app, client, survey):
    fill_consent(client)
    _standard(app)
    folded, _ = _folded(app, controller="Verantwortlich ist die Einrichtung X.")  # the installation's sentence
    assert _paragraph(folded, "Verantwortlich").endswith("Verantwortlich ist die Einrichtung X.")
    _standard(app, controller="Beispiel-Universität, Musterstraße 1, 12345 Musterstadt")  # entered in the settings
    folded, _ = _folded(app, controller="Verantwortlich ist die Einrichtung X.")
    assert _paragraph(folded, "Verantwortlich").endswith(
        "Verantwortlich im Sinne der DSGVO: Beispiel-Universität, Musterstraße 1, 12345 Musterstadt.")
    assert "Einrichtung X" not in folded


def test_separate_details_fold_and_same_questions_join_the_use(app, client, survey):
    fill_consent(client)
    _standard(app)
    with app.app_context():
        item = db.session.get(Item, 1)
        body = item.texts["de"]["body"].replace(
            "**Datenverarbeitung", "**Gleiche Fragen in mehreren Befragungen:** Einige Fragen stellen wir mehrfach.\n\n"
            "**Getrennte Angaben:** Am Ende können Sie freiwillig weitere Angaben machen.\n\n**Datenverarbeitung")
        item.texts = {**item.texts, "de": {**item.texts["de"], "body": body}}
        db.session.commit()
    folded, _ = _folded(app)
    assert _paragraph(folded, "Verwendung der Daten").endswith("Einige Fragen stellen wir mehrfach.")
    assert folded.endswith("<details>\n<summary>Getrennte Angaben</summary>\n\nAm Ende können Sie freiwillig weitere "
                           "Angaben machen.\n\n</details>")
    assert folded.index("<summary>Was zusätzlich erfasst wird") < folded.index("<summary>Getrennte Angaben")


def test_english_and_an_untouched_text_of_ones_own(app, client, survey):
    fill_consent(client)
    _standard(app, lang="en")
    folded, _ = _folded(app, "en")
    assert "<summary>What else we record</summary>" in folded and "**Withdrawal and deletion:**" in folded
    assert "Besides your answers we record device and browser in coarse classes and the time per page" in folded
    with app.app_context():
        item = db.session.get(Item, 1)
        own = "**Worum geht es?** Eine Studie.\n\n<details>\n<summary>Mehr</summary>\n\nText\n\n</details>"
        item.texts = {**item.texts, "de": {**item.texts["de"], "body": own}}
        db.session.commit()
        assert get_kind("consent").folded_body(item, "de") == get_kind("consent").shown_body(item, "de")


def test_without_the_tick_nothing_folds(app, client, survey):
    fill_consent(client)
    _standard(app, fold=False)
    folded, shown = _folded(app, controller="Verantwortlich ist die Einrichtung X.")
    assert folded == shown and "<details>" not in folded


def test_the_deletion_sentences_are_those_of_the_standard_text(app, client, survey):
    """The paragraph "Widerruf und Löschen" finds its sentences only if they are word for word those of the text."""
    fill_consent(client)
    with app.app_context():
        item = db.session.get(Item, 1)
        kind = get_kind("consent")
        body = kind.template_body(item, "de")
        assert consent_mod.tr("de", *consent_mod.DELETE_BROWSER) in body
        assert consent_mod.tr("de", *consent_mod.WITHDRAWAL) in body


def test_the_tick_in_the_editor_and_the_participant_page(app, client, survey):
    fill_consent(client)  # the editor form without the tick switches it off
    with app.app_context():
        assert db.session.get(Item, 1).config[FOLD] is False
    page = client.get("/surveys/1/editor/items/1").data.decode()
    assert 'name="fold_sections"' in page and "Gestufte Darstellung" in page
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
    assert "<details><summary>Was zusätzlich erfasst wird</summary>" in page and "<summary>Vergütung" not in page
    assert re.search(r'<a href="[^"]*/privacy[^"]*" target="_blank" rel="noopener">Datenschutzseite dieser Befragung</a>',
                     page)  # E6
    assert "Verantwortlich im Sinne der DSGVO sind die genannten Forschenden" in page  # E7: the installation's sentence
    assert "<summary>" not in md and "Was zusätzlich erfasst wird" not in md  # the export as stored, whole
