"""Who is responsible for a survey, in its consent (Ralf 2026-12-08): the people named stand in a paragraph
"Verantwortlich" of their own, apart from "Kontakt"; an untouched standard text of before follows; a person named who
is no longer part of the survey is a point of the pre-launch check and is never exchanged by itself."""
from app.extensions import db
from app.models import Response, Survey, SurveyMember
from tests.conftest import fill_consent


def _consent(app):
    return db.session.get(Survey, 1).consent_item


def _former_member(app, name="Vera Beispiel", named=True):
    """A second author who left after real participations: kept as a name without account (accounts.leave_survey)."""
    from app import accounts
    from app.items.consent import member_ref

    with app.app_context():
        s = db.session.get(Survey, 1)
        m = SurveyMember(survey_id=1, orcid="0000-0002-1825-0097", name=name, role="admin", position=1,
                         affiliation="Universität Köln")
        db.session.add(m)
        db.session.flush()
        item = s.consent_item
        if named:
            item.config = {**item.config, "researchers": [*item.config.get("researchers", []), member_ref(m)]}
        db.session.add(Response(survey_id=1, source="real", is_preview=False))
        db.session.commit()
        accounts.leave_survey(s, m)
        db.session.commit()
        assert m.is_former


def test_standard_text_has_responsible_apart_from_contact(app, client, survey):
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        de, en, fr = (item.kind.template_body(item, lang) for lang in ("de", "en", "fr"))
    assert "**Verantwortlich:** Die Studie verantwortet Philipp" in de
    assert "**Kontakt:** Bei Fragen erreichen Sie uns unter studie@example.org." in de
    assert de.count("**Kontakt") == 1 and de.index("**Verantwortlich:**") < de.index("**Kontakt:**")
    assert "**Responsible:** The study is run by Philipp" in en and "**Contact:** If you have questions" in en
    assert "**Responsables :**" in fr or "**Responsables:**" in fr


def test_without_address_no_contact_paragraph_until_one_is_set(app, client, survey):
    client.post("/surveys/1/consent-facts", data={"min_age": "", "researchers": "0000-0000-0000-001X",
                                                  "contact_email": ""})
    with app.app_context():
        item = _consent(app)
        body = item.kind.template_body(item, "de")
        assert "**Verantwortlich:**" in body and "**Kontakt" not in body
        item.texts = {**item.texts, "de": {**item.texts.get("de", {}), "body": body}}
        item.config = {**item.config, "contact_email": "neu@example.org"}
        db.session.commit()
        shown = item.kind.shown_body(item, "de")
    assert shown.endswith("**Kontakt:** Bei Fragen erreichen Sie uns unter neu@example.org.")


def test_untouched_text_of_before_becomes_the_new_one(app, client, survey):
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        old = item.kind.template_body(item, "de", former=True)
        assert "**Kontakt:** Die Studie verantwortet Philipp" in old and "**Verantwortlich" not in old
        assert item.kind.upgrade_body(item, "de", old) == item.kind.template_body(item, "de")
        # a text of before 2026-10-20 as well: without the paragraph on rights, which goes in before the people
        older = "\n\n".join(p for p in old.split("\n\n") if not p.startswith("**Datenverarbeitung"))
        assert item.kind.upgrade_body(item, "de", older) == item.kind.template_body(item, "de")
        own = old.replace("Die Studie verantwortet", "Verantwortlich ist")  # words of its own stay
        assert "Verantwortlich ist" in item.kind.upgrade_body(item, "de", own)


def test_upgrade_leaves_started_surveys_alone(app, client, survey):
    from app.items import consent

    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        old = item.kind.template_body(item, "de", former=True)
        item.texts = {**item.texts, "de": {**item.texts["de"], "body": old}}
        item.survey.status = Survey.RUNNING
        db.session.commit()
        consent.upgrade_drafts()
        assert _consent(app).texts["de"]["body"] == old  # participants agreed to this text


def test_former_member_named_is_a_check_point(app, client, survey):
    fill_consent(client)
    _former_member(app)
    with app.app_context():
        item = _consent(app)
        hints = item.kind.former_named(item)
        assert len(hints) == 1 and "„Vera Beispiel“ ist als verantwortlich genannt" in hints[0]
        assert item.kind.check_warnings(item) == []
        assert "Vera Beispiel" in item.kind.template_body(item, "de")  # never exchanged by itself
        from app import design

        findings = design.check(db.session.get(Survey, 1))
        assert any("Vera Beispiel" in f.message and f.severity == design.WARNING and f.anchor == "einwilligung"
                   for f in findings)
        assert not any("Vera Beispiel" in f.message and f.severity == design.ERROR for f in findings)
    page = client.get("/surveys/1").get_data(as_text=True)
    assert "(nicht mehr beteiligt)" in page


def test_unticked_but_still_in_own_text(app, client, survey):
    fill_consent(client)
    _former_member(app, named=False)
    with app.app_context():
        item = _consent(app)
        assert item.kind.check_warnings(item) == [] and item.kind.former_named(item) == []
        item.texts = {**item.texts, "de": {**item.texts["de"], "body": "**Kontakt:** Vera Beispiel und Philipp."}}
        db.session.commit()
        hints = item.kind.check_warnings(item)
    assert len(hints) == 1 and "steht noch im Einwilligungstext" in hints[0]


def test_current_members_give_no_hint(app, client, survey):
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        assert item.kind.check_warnings(item) == [] and item.kind.former_named(item) == []


# A person removed from the survey (no member any more) still named in a text of before (Ralf 2026-12-11): saving the
# ticks again lets the text follow them; until then the pre-launch check names the difference.
REMOVED = "Carola Beispiel (Lehrstuhl Beispiel, Universität Beispiel)"
OTHER_WARNING = "nennt andere Verantwortliche als die Einstellungen"


def _save_facts(client):
    client.post("/surveys/1/consent-facts", data={"min_age": "", "researchers": "0000-0000-0000-001X",
                                                  "contact_email": "studie@example.org"})


def _with_removed(item, body):
    """`body` naming the removed person first, as the text did while she was still ticked."""
    from app.items.consent import run_by_sentence

    current = item.kind._people(item)
    return body.replace(run_by_sentence("de", current), run_by_sentence("de", f"{REMOVED}, {current}"))


def _set(item, body):
    item.texts = {**item.texts, "de": {**item.texts["de"], "body": body}}
    db.session.commit()


def test_text_of_before_naming_a_removed_person_follows_the_ticks(app, client, survey):
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        old = _with_removed(item, item.kind.template_body(item, "de", former=True))
        assert REMOVED in old and old.count("**Kontakt") == 1
        _set(item, old)
        hints = item.kind.check_warnings(item)
        assert len(hints) == 1 and OTHER_WARNING in hints[0]
    _save_facts(client)
    with app.app_context():
        item = _consent(app)
        body = item.texts["de"]["body"]
        assert body == item.kind.template_body(item, "de") and REMOVED not in body
        assert "**Verantwortlich:** Die Studie verantwortet" in body and item.kind.check_warnings(item) == []


def test_two_contact_paragraphs_get_responsible(app, client, survey):
    """The text of the report: "Kontakt: Die Studie verantwortet …" and a second "Kontakt: Bei Fragen …"."""
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        new = item.kind.template_body(item, "de")
        old = _with_removed(item, new.replace("**Verantwortlich:**", "**Kontakt:**")).replace("Ihnen", "Euch", 1)
        _set(item, old)
    _save_facts(client)
    with app.app_context():
        item = _consent(app)
        body = item.texts["de"]["body"]
    assert REMOVED not in body and body.count("**Kontakt:**") == 1
    assert body == new.replace("Ihnen", "Euch", 1)  # words of its own stay


def test_own_text_with_the_standard_sentence_gets_the_new_names(app, client, survey):
    from app.items.consent import run_by_sentence

    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        current = item.kind._people(item)
        _set(item, f"Liebe Teilnehmende,\n\n{run_by_sentence('de', 'Dr. ' + REMOVED + ', ' + current)} Danke!")
        assert OTHER_WARNING in item.kind.check_warnings(item)[0]
    _save_facts(client)
    with app.app_context():
        item = _consent(app)
        assert item.texts["de"]["body"] == f"Liebe Teilnehmende,\n\n{run_by_sentence('de', current)} Danke!"
        assert item.kind.check_warnings(item) == []


def test_own_text_without_the_sentence_stays(app, client, survey):
    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        _set(item, f"Verantwortlich ist {REMOVED}.")
        assert item.kind.check_warnings(item) == []  # no standard sentence, nothing to compare
    _save_facts(client)
    with app.app_context():
        assert _consent(app).texts["de"]["body"] == f"Verantwortlich ist {REMOVED}."


def test_own_text_with_people_alone_under_contact(app, client, survey):
    """The text of the report (Ralf 2026-12-11): an introduction of its own, the people alone in a paragraph "Kontakt"
    at the end, the address added when shown. After saving: "Verantwortlich" with the ticked people, then "Kontakt"."""
    from app.items.consent import run_by_sentence

    fill_consent(client)
    with app.app_context():
        item = _consent(app)
        current = item.kind._people(item)
        _set(item, f"**Worum geht es?** Eigene Worte.\n\n**Kontakt:** {run_by_sentence('de', REMOVED + ', ' + current)}")
    _save_facts(client)
    with app.app_context():
        item = _consent(app)
        assert item.texts["de"]["body"] == ("**Worum geht es?** Eigene Worte.\n\n**Verantwortlich:** "
                                            + run_by_sentence("de", current))
        shown = item.kind.shown_body(item, "de")
    assert shown.endswith(f"**Verantwortlich:** {run_by_sentence('de', current)}\n\n**Kontakt:** Bei Fragen "
                          "erreichen Sie uns unter studie@example.org.")
