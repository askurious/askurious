"""The privacy texts say what the platform does (data protection audit 2026-11-11): "not passed on to third parties"
only where nothing goes to an AI either (KI-Chat, handwriting), stopping a survey keeps what was sent, transcripts go
to an AI only for coding suggestions, the security log's daily files and their period, ORCID and the app store among
the services outside the EU, a provider of an own AI access possibly outside the EU, and the name and address of
complaints for three years after they were settled."""
from app import consent_text as consent


def test_not_passed_on_only_without_ai_chat_or_handwriting():
    assert not consent.passes_on({})
    assert consent.passes_on({"ai_chat": "participants chat with an AI assistant"})
    assert consent.passes_on({"ai_handwriting": "handwritten answers may be sent"})
    assert consent.use_sentence("de", passed_on=True) == consent.USE[0]
    assert "nicht an Dritte" not in consent.use_sentence("de", passed_on=consent.passes_on({"ai_chat": "x"}))


def test_stopping_keeps_what_was_sent_and_drafts_get_the_new_sentence():
    de, en = consent.WITHDRAWAL
    assert "bleibt gespeichert und kann ausgewertet werden" in de and "stays stored and may be analysed" in en
    assert "indem Sie die Befragung abbrechen" not in de
    for lang in ("fr", "es", "de-du", "zh-Hans"):            # every language of the catalog has it
        assert consent.tr(lang, de, en) != en
    assert consent.tr("de-du", *consent.WITHDRAWAL).startswith("Du kannst")


def test_deleting_while_open_says_that_what_was_sent_goes_too(app, client, survey):
    """Ralf 2026-12-19: "werden auch sie gelöscht" left open what "sie" were; the sentence names the answers already
    sent, the privacy page of the participants says the same, and drafts with the sentence of before get the new one
    in every language."""
    from tests.conftest import fill_consent

    de, en = consent.WITHDRAWAL
    assert "werden auch die bereits gesendeten Antworten gelöscht und nicht ausgewertet" in de
    assert "the answers you have already sent are deleted as well and are not analysed" in en
    assert "auch sie gelöscht" not in consent.tr("de-du", de, en)
    fill_consent(client)
    with app.app_context():
        from app.extensions import db
        from app.models import Survey

        item = db.session.get(Survey, 1).consent_item
        for lang in ("de", "en", "de-du", "fr", "zh-Hans"):
            old = item.kind.template_body(item, lang).replace(consent.tr(lang, *consent.WITHDRAWAL),
                                                              consent.tr(lang, *consent.WITHDRAWAL_2026_11))
            assert consent.tr(lang, *consent.WITHDRAWAL_2026_11) in old
            assert item.kind.upgrade_body(item, lang, old) == item.kind.template_body(item, lang)
    page = client.get("/s/1/privacy?lang=de").data.decode()
    assert "werden auch die bereits gesendeten Antworten gelöscht" in page


def test_the_third_country_sentence_is_in_every_language():
    de, en = consent.THIRD_COUNTRY
    for lang in ("fr", "ar", "tr"):
        assert consent.tr(lang, de, en) != en


def test_the_public_privacy_page_says_what_happens(app, client):
    page = client.get("/imprint").data.decode()
    assert "an OpenAI oder andere KI-Anbieter gehen Aufnahmen, Notizen und Transkripte nicht" not in page
    assert "Abschnitte geprüfter Transkripte gehen nur an einen KI-Dienst" in page
    assert "Abschnitte des pseudonymisierten Transkripts" not in page and "sobald es als geprüft übergeben ist" in page
    assert f"die nach {app.config['SECURITY_LOG_DAYS']} Tagen gelöscht werden" in page
    assert "ORCID für die Anmeldung" in page and "Google Play für die Tagebuch-App (USA)" in page
    assert "Nutzen Forschende einen eigenen KI-Zugang" in page
    assert "Name und E-Mail-Adresse löscht die Plattform drei Jahre, nachdem die Beschwerde erledigt ist" in page
    assert "Muss nach einem Ausfall eine Sicherung zurückgespielt werden" in page
    assert "steht in der Kette außerdem je gelöschter Teilnahme ein Vermerk" in page
    assert "Dasselbe Zugriffsprotokoll hält auch fest" in page


def test_the_english_privacy_page_says_the_same(app, client):
    client.post("/account/language", data={"lang": "en"})
    page = client.get("/imprint").data.decode()
    assert "<h1>Legal notice and privacy</h1>" in page
    assert "recordings and notes go to no AI provider" in page
    assert "once it has been handed over as checked" in page
    assert f"deleted after {app.config['SECURITY_LOG_DAYS']} days" in page
    assert "deletes name and email address by itself three years after the complaint was settled" in page
