"""The consent of a draft through MCP (update_consent; concept "Einwilligung über MCP", E1-E6, Ralf 2026-12-14): an
agent sets the duration, a contact address the study's people already use and the text; a text it wrote waits for a
person's "Text geprüft" before the start (items/consent.py AGENT_TEXT, design._check_consent_agent)."""
from werkzeug.datastructures import MultiDict

from app import agent_tools
from app.extensions import db
from app.models import Survey, SurveyMember, User, UserLogin
from tests.editor.test_agent_tools import ORCID, OTHER, _call, _refused

AGENT_ERROR = "hat ein KI-Agent geschrieben"


def _consent(app):
    with app.app_context():
        item = db.session.get(Survey, 1).consent_item
        return item.id, dict(item.config), {k: dict(v) for k, v in (item.texts or {}).items()}


def _errors(app):
    return [f["message"] for f in _call(app, "check_survey", survey_id=1)["findings"] if f["severity"] == "error"]


def _sign_in_address(app, email, orcid=ORCID):
    with app.app_context():
        user = db.session.scalar(db.select(User).filter_by(orcid=orcid))
        db.session.add(UserLogin(user_id=user.id, email=email))
        db.session.commit()


def _editor_form(client, item_id, lang="de"):
    page = client.get(f"/surveys/1/editor/items/{item_id}?lang={lang}").get_data(as_text=True)
    values, _controls = agent_tools.form_fields(page)
    return page, [(n, v) for n, v in values if n not in ("autosave", "base")]


def test_duration_follows_into_the_untouched_standard_text(app, survey):
    item_id, config, texts = _consent(app)
    before = texts["de"].get("body", "")
    done = _call(app, "update_consent", survey_id=1, duration=23)
    assert done["duration"] == 23 and done["unchecked_texts"] == []
    _id, config, texts = _consent(app)
    assert config["duration"] == 23
    if before:  # the standard text of a new survey names the duration and takes the new one
        assert "23" in texts["de"]["body"]
    assert "Nichts zu ändern" in _refused(app, "update_consent", survey_id=1)
    assert "ganze Minuten" in _refused(app, "update_consent", survey_id=1, duration=0)


def test_contact_only_from_addresses_the_study_already_uses(app, client, survey):
    msg = _refused(app, "update_consent", survey_id=1, contact_email="fremd@example.org")
    assert "Einstellungen › Einwilligung" in msg and "fremd@example.org" not in msg
    _sign_in_address(app, "forscherin@uni.example")
    assert _call(app, "update_consent", survey_id=1, contact_email="Forscherin@uni.example")["contact_email_set"]
    assert _consent(app)[1]["contact_email"] == "Forscherin@uni.example"
    # the contact of another survey of a member counts too
    client.post("/surveys/new", data={"title": "Zweite", "languages": ["de"], "default_language": "de"})
    with app.app_context():
        other = db.session.get(Survey, 2).consent_item
        other.config = {**other.config, "contact_email": "studie@uni.example"}
        db.session.commit()
    _call(app, "update_consent", survey_id=1, contact_email="studie@uni.example")
    assert _consent(app)[1]["contact_email"] == "studie@uni.example"


def test_a_text_of_the_agent_waits_for_a_person(app, client, survey):
    _sign_in_address(app, "forscherin@uni.example")
    _call(app, "update_consent", survey_id=1, contact_email="forscherin@uni.example")
    done = _call(app, "update_consent", survey_id=1,
                 text="**Worum es geht:** Eine Studie.\n\n**Kontakt:** [[CONTACT_EMAIL]]")
    assert done["unchecked_texts"] == ["de"]
    item_id, config, texts = _consent(app)
    assert texts["de"]["body"].endswith("forscherin@uni.example")             # the stand-in filled in
    assert any(AGENT_ERROR in m for m in _errors(app))                         # the start waits
    page, form = _editor_form(client, item_id)
    assert "consent_reviewed" in page and "Text geprüft" in page
    # saving another field leaves the mark; "Text geprüft" takes it away
    client.post(f"/surveys/1/editor/items/{item_id}?lang=de", data=MultiDict([*form, ("autosave", "1")]))
    assert _consent(app)[1]["agent_text"] == ["de"]
    client.post(f"/surveys/1/editor/items/{item_id}?lang=de", data=MultiDict([*form, ("consent_reviewed", "1")]))
    assert _consent(app)[1]["agent_text"] == []
    assert not any(AGENT_ERROR in m for m in _errors(app))
    assert "Text geprüft" not in _editor_form(client, item_id)[0]
    assert _consent(app)[2]["de"]["body"].endswith("forscherin@uni.example")  # the text stayed


def test_a_person_changing_the_text_takes_it_over_and_undo_brings_the_mark_back(app, client, survey):
    _call(app, "update_consent", survey_id=1, standard_text=True)
    item_id = _consent(app)[0]
    assert _consent(app)[1]["agent_text"] == ["de"]
    _page, form = _editor_form(client, item_id)
    form = [(n, "Mein eigener Text für die Studie." if n == "body" else v) for n, v in form]
    client.post(f"/surveys/1/editor/items/{item_id}?lang=de", data=MultiDict([*form, ("autosave", "1")]))
    assert _consent(app)[1]["agent_text"] == []
    client.post("/surveys/1/editor/undo")                                       # the person's step back
    assert _consent(app)[1]["agent_text"] == ["de"]
    _call(app, "update_consent", survey_id=1, text="Zweiter Text des Agenten.", lang="en")
    assert sorted(_consent(app)[1]["agent_text"]) == ["de", "en"]
    _call(app, "undo", survey_id=1)                                             # the agent's own step back
    assert _consent(app)[1]["agent_text"] == ["de"]


def test_a_translation_of_the_text_by_the_agent_waits_too(app, survey):
    item_id = _consent(app)[0]
    _call(app, "update_consent", survey_id=1, text="Ein Text des Agenten.")
    units = _call(app, "get_translation", survey_id=1, lang="en")["items"]
    assert any(u["unit"] == f"item:{item_id}" and u["path"] == "body" for u in units)
    _call(app, "set_translation", survey_id=1, lang="en",
          items=[{"unit": f"item:{item_id}", "path": "body", "text": "A text the agent translated."}])
    assert _consent(app)[1]["agent_text"] == ["de", "en"]
    assert any(AGENT_ERROR in m and "Engl" in m for m in _errors(app)), _errors(app)


def test_only_admins_of_a_draft_and_not_both_texts(app, client, survey):
    assert "entweder" in _refused(app, "update_consent", survey_id=1, text="x", standard_text=True)
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.members.append(SurveyMember(orcid=OTHER, name="Kollegin", role="editor", position=1))
        db.session.commit()
    client.get("/auth/logout")
    client.get(f"/auth/dev-login?orcid={OTHER}&name=Kollegin")
    client.post("/terms/", data={"accept": "1"})
    assert _refused(app, "update_consent", orcid=OTHER, survey_id=1, duration=5)
    client.get("/auth/logout")
    with app.app_context():
        s = db.session.get(Survey, 1)
        s.status = Survey.RUNNING
        db.session.commit()
    assert "Nur Textkorrekturen" in _refused(app, "update_consent", survey_id=1, duration=5)


def test_no_contact_from_a_survey_the_person_cannot_open(app, client, survey):
    """A member's other survey that the token's person cannot open gives no address (security review 2026-12-15)."""
    client.post("/surveys/new", data={"title": "Fremde", "languages": ["de"], "default_language": "de"})
    with app.app_context():
        other = db.session.scalar(db.select(User).filter_by(orcid=OTHER))
        if other is None:
            other = User(orcid=OTHER, name="Kollegin")
            db.session.add(other)
            db.session.flush()
        foreign = db.session.get(Survey, 2)
        foreign.consent_item.config = {**foreign.consent_item.config, "contact_email": "geheim@uni.example"}
        for m in foreign.members:
            m.user_id = other.id                                   # only the colleague can open it
        db.session.add(SurveyMember(survey_id=1, user_id=other.id, role="viewer"))
        db.session.commit()
    msg = _refused(app, "update_consent", survey_id=1, contact_email="geheim@uni.example")
    assert "Einstellungen › Einwilligung" in msg
    _sign_in_address(app, "kollegin@uni.example", orcid=OTHER)     # a member's sign-in address still counts
    assert _call(app, "update_consent", survey_id=1, contact_email="kollegin@uni.example")["contact_email_set"]
