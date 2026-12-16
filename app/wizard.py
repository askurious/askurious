"""Setup wizard for new surveys of every kind: the settings page, step by step.

One wizard for questionnaires, diary surveys and interview guides (Ralf 2026-10-27), each kind with its own list of
steps (KIND_KEYS) over the same fields: a diary survey has "Zeitplan und Beitritt" instead of "Teilnahme", an
interview guide only what it is about, who is interviewed and who carries it (interviewees see no pages and
Askurious does not collect their consent). The first step of a diary survey and an interview guide is the page that
creates it (diary.new, interview.new); every kind ends on the overview with the box "Für Datenarchive" and the two
ways on: into the survey, or into the kind's AI assistant where there is one (no AI exit halfway, Ralf 2026-10-27).

The survey is created after the first step; afterwards every step saves by itself, like the settings page
(UI/UX audit 2026-10-05, V23: data-autosave-form, `autosave=1`); "Weiter" moves on (and saves what a page without
script sends). Survey.setup_step remembers where to continue; everything stays editable later on the single
settings page ("Einstellungen"). No "Überspringen" (Ralf 2026-10-27): with every change saved at once it differed
from "Weiter" only in a mark; a posted "skip" (an old page) still moves on without saving.
"""
from flask import current_app
from flask_login import current_user

from app.extensions import db
from app.lang import current, de_en, english
from app.models import Block, Survey

# key, title, subtitle, optional
STEPS = [
    # six steps, each answers one question, then the overview (Ralf 2026-10-27, after checking every step for content):
    # what it is about (title, description, research question, aims, keywords, languages), who takes part (design,
    # selection, population, details about the person), who carries it (team, contact, funding), how people take part
    # (before the consent, whose text names it), what they agree to, how it looks. The keys stay, so addresses and
    # Survey.setup_step of before still lead somewhere; "sprachen" is now part of "projekt" (FORMER_KEYS).
    ("projekt", "Worum geht es?", "Titel, Beschreibung, Forschungsfrage und Sprachen", False),
    ("studienplan", "Wer nimmt teil?", "Studiendesign, Auswahl, Grundgesamtheit und Angaben zur Person", True),
    ("team", "Verantwortung", "Beteiligte, verantwortliche Personen, Kontakt und Förderung", True),
    # a diary survey: how people join; when they are asked stays on the tab "Zeitplan" (app/diary/pages.py)
    ("zeitplan", "Zeitplan und Beitritt", "wie Teilnehmende beitreten; wann gefragt wird, steht im Reiter „Zeitplan“", True),
    ("ablauf", "Teilnahme", "Navigation und erneute Teilnahme; Datenschutz und Paradaten wie empfohlen", True),
    ("einwilligung", "Einwilligung", "wozu Teilnehmende zustimmen", False),
    # the look of the participants' pages; the style of AI images is chosen with the first AI image (images page)
    ("gestaltung", "Erscheinungsbild", "Farben und Schrift der Seiten", True),
    # "Vorhandene Texte auswerten" (an interview guide without a guide, app/interview/material.py; Ralf 2026-12-16):
    # what the texts are, the texts themselves, the first analysis
    ("material", "Material", "Art, Herkunft und Zeitraum der Texte", True),
    ("texte", "Texte", "Transkripte oder Dokumente hochladen", True),
    ("kategorien", "Kategorien", "die erste Auswertung und ihr Kategoriensystem", True),
    ("fertig", "Übersicht", "Alle Angaben auf einen Blick", False),
]
TEXT_KEYS = ("material", "texte", "kategorien")
KEYS = [k for k, *_ in STEPS if k != "zeitplan" and k not in TEXT_KEYS]  # the steps of a questionnaire
# the steps of each kind (Survey.kind), in their order
KIND_KEYS = {"survey": KEYS,
             "diary": ["projekt", "studienplan", "team", "zeitplan", "einwilligung", "gestaltung", "fertig"],
             "interview": ["projekt", "studienplan", "team", "fertig"],
             "texts": ["projekt", "material", "texte", "kategorien", "team", "fertig"]}
# what a step is about where a kind asks something else in it: {kind: {key: ((de), (en))}}
KIND_SUBTITLES = {
    "diary": {"projekt": ("Titel, Beschreibung, Schlagwörter und Sprache", "Title, description, keywords and language"),
              "studienplan": ("Auswahl, Grundgesamtheit, Land und Region", "Selection, population, country and region")},
    "interview": {"projekt": ("Titel, Beschreibung, Forschungsfrage, Schlagwörter und Sprache",
                              "Title, description, research question, keywords and language"),
                  "studienplan": ("Zielgruppe, Auswahl, Grundgesamtheit, Land und Interviewform",
                                  "Target group, selection, population, country and interview mode"),
                  "team": ("Beteiligte und ihre Organisation", "People involved and their organisation")},
    "texts": {"projekt": ("Titel, Beschreibung, Forschungsfrage, Schlagwörter und Sprache",
                          "Title, description, research question, keywords and language"),
              "team": ("Beteiligte und ihre Organisation", "People involved and their organisation")},
}
# addresses and setup_step from before 2026-10-07, and "sprachen" from before 2026-10-27 (now in "projekt")
FORMER_KEYS = {"bildstil": "gestaltung", "aussehen": "gestaltung", "sprachen": "projekt"}
# the same steps in English: {key: (title, subtitle)}
STEPS_EN = {"projekt": ("What is it about?", "Title, description, research question and languages"),
            "studienplan": ("Who takes part?", "Research design, selection, population and details about the person"),
            "team": ("Responsibility", "People involved, responsible persons, contact and funding"),
            "ablauf": ("Participation", "Navigation and taking part again; privacy and paradata as recommended"),
            "zeitplan": ("Schedule and joining", "how participants join; when they are asked is on the tab “Schedule”"),
            "einwilligung": ("Consent", "what participants agree to"),
            "gestaltung": ("Appearance", "Colours and font of the pages"),
            "material": ("Material", "Kind, origin and period of the texts"),
            "texte": ("Texts", "Upload transcripts or documents"),
            "kategorien": ("Categories", "the first analysis and its category system"),
            "fertig": ("Overview", "All details at a glance")}


def kind_of(survey):
    """"survey", "diary", "interview" or "texts" (an interview guide that only analyses texts, app/interview/material.py):
    whose steps the wizard shows; None for a live poll (it has no wizard)."""
    kind = survey.kind if survey is not None else "survey"
    if kind == "interview" and (survey.interview or {}).get("texts"):
        return "texts"
    return kind if kind in KIND_KEYS else None


def keys_of(kind="survey"):
    return KIND_KEYS[kind]


def steps(kind="survey"):
    """The steps of a kind as the wizard shows them, in the language of the page: [(key, title, subtitle, optional)]."""
    own = KIND_SUBTITLES.get(kind, {})
    out = []
    for k, title, subtitle, optional in STEPS:
        if k not in KIND_KEYS[kind]:
            continue
        if english():
            title, subtitle = STEPS_EN[k]
        if k in own:
            subtitle = own[k][1 if english() else 0]
        out.append((k, title, subtitle, optional))
    return sorted(out, key=lambda row: KIND_KEYS[kind].index(row[0]))


def _neighbours(key, keys=KEYS):
    i = keys.index(key)
    return (keys[i - 1] if i > 0 else None), (keys[i + 1] if i + 1 < len(keys) else None)


DEMOGRAPHICS = {"de": "Demographische Angaben", "en": "Demographics"}


# the gender question of every new survey: GES_1 of the RatSWD (male, female, diverse; the codes of the KonsortSWD
# variable x_sex). The construct "Geschlecht" after Spiel et al. (2019) with self-description stays in the toolbox
# (concept Demografie-Standards 2026-10-15, decision 6b; before: "gender").
DEFAULT_GENDER = "ratswd_ges1"
# what the block "Demographische Angaben" of a new survey asks: age and gender, or the bundle "Demografie kurz
# (RatSWD)" with all its parts (app/ratswd.py); offered by the wizard and AInstein
DEMOGRAPHIC_CHOICES = ("basis", "ratswd")


def demographic_choices():
    """[(value, label)] for the choice of the block "Demographische Angaben", in the language of the page."""
    return [("basis", de_en("Alter und Geschlecht", "Age and sex")),
            ("ratswd", de_en("Demografie kurz (RatSWD): Alter, Geschlecht, Bildung, Erwerb, Beruf, Einkommen, Herkunft, "
                             "Haushalt, Familienstand", "Short demographics (RatSWD): age, sex, education, employment, "
                             "occupation, income, origin, household, marital status"))]


def demographics_block(survey):
    return next((b for b in survey.blocks if (b.settings or {}).get("demographics")), None)


def demographics_kind(survey):
    """"basis", "ratswd" or "none": what the block "Demographische Angaben" holds; "" once it was changed by hand
    (its questions are no longer those the wizard put there, settings "made")."""
    block = demographics_block(survey)
    if block is None:
        return "none"
    made = (block.settings or {}).get("made") or {}
    if made.get("kind") in DEMOGRAPHIC_CHOICES and sorted(made.get("codes") or []) == sorted(i.code for i in block.items):
        return made["kind"]
    return ""


def set_demographics(survey, kind):
    """The choice "Welche Angaben zur Person erheben?" on the step "Wer nimmt teil?" (Ralf 2026-10-27): replaces the
    block "Demographische Angaben" while it is as the wizard made it and the survey is a draft; a block changed by
    hand stays (the questionnaire is the place for it)."""
    from app import flow

    now = demographics_kind(survey)
    if kind == now or now == "" or survey.status != "draft":
        return False
    import copy

    block = demographics_block(survey)
    root = copy.deepcopy(flow.tree(survey))
    old_id = block.id if block is not None else None
    if block is not None:
        if any(i.kind.has_real_answers(i) for i in block.items):
            return False
        survey.blocks.remove(block)  # delete-orphan removes it with its questions
        db.session.flush()
    new_id = None
    if kind in DEMOGRAPHIC_CHOICES:
        added = add_demographics(survey, kind)
        db.session.flush()
        new_id = added.id
    # the flow keeps the place: the new block takes the old one's node; a first one goes right after the consent
    consent_block = survey.consent_item.block_id if survey.consent_item is not None else None

    def swap(node):
        kids = []
        for child in node.get("children", []):
            if child.get("t") == "block" and child.get("block") == old_id:
                if new_id is not None:
                    kids.append({**child, "block": new_id})
                continue
            if child.get("t") in flow.GROUPS:
                swap(child)
            kids.append(child)
            if old_id is None and new_id is not None and child.get("t") == "block" and child.get("block") == consent_block:
                kids.append({"t": "block", "block": new_id})
        node["children"] = kids

    swap(root)
    survey.flow = root
    flow.normalize(survey)
    return True


def add_demographics(survey, kind="basis"):
    """Append the block "Demographische Angaben": "basis" asks age and gender from the construct toolbox (age in
    years and GES_1, DEFAULT_GENDER), "ratswd" the bundle "Demografie kurz (RatSWD)" with all its parts. The survey
    must be in the session (the bundle's filters need the ids of its questions)."""
    from app import constructs, ratswd
    from app.models import Item

    block = Block(position=len(survey.blocks), settings={"demographics": True},  # not counted for "Block n" names
                  titles={l: DEMOGRAPHICS.get(l, DEMOGRAPHICS["en"]) for l in survey.languages})
    survey.blocks.append(block)
    if kind == "ratswd":
        ratswd.add_bundle(survey, ratswd.PARTS, block)
        _mark_made(block, kind)
        return block
    rows = []
    for key in ("age", DEFAULT_GENDER):
        if constructs.get(key) is None:
            continue
        kind_key, code, config, texts = constructs.build(key, survey.languages)
        rows.append(Item(type=kind_key, answer_mode="nudge", code=code, config=config, texts=texts, position=len(rows)))
    block.items = rows
    _mark_made(block, kind)
    return block


def _mark_made(block, kind):
    """What the wizard put into the block, so "Wer nimmt teil?" may still swap it (set_demographics)."""
    block.settings = {**(block.settings or {}), "made": {"kind": kind, "codes": [i.code for i in block.items]}}


def make_survey(form):
    """A new questionnaire for the current user from the form of step 1 (also the tool create_survey of app/agent_tools.py,
    the same survey as the button makes): (survey, None), stored, or (None, what is wrong)."""
    from app import links, surveys

    # the language of the new survey: English for a person whose pages are in English, else German (decision E7)
    first = "en" if current() == "en" else "de"
    survey = Survey(title="", created_by_id=current_user.id, languages=[first], default_language=first)
    error = surveys.apply_project(survey, form)
    from app import study_plan

    plan = dict(survey.study_plan or {})  # the country starts from the language (DDI; Ralf 2026-10-27)
    plan["sample"] = {**(plan.get("sample") or {}), "country": study_plan.default_country(language=first)}
    survey.study_plan = plan
    study_plan.apply_aims(survey, form)  # research question and aims of the first step
    label = links.normalize(form.get("label"))
    if not error and label:
        error = links.label_error(label, current_user) or (
            None if form.get("confirm") == "1" else de_en("Das Label wurde nicht bestätigt.", "The label was not confirmed."))
    if error:
        return None, error
    db.session.add(survey)
    surveys.add_person(survey, current_user, current_user.name)
    from app.items.consent import ensure_consent_block

    if form.getlist("languages"):
        surveys.apply_languages(survey, form)
    ensure_consent_block(survey, current_user)
    # the ethics vote stays unticked: ticked, the consent would tell participants the study was reviewed by
    # an ethics committee, also without one (UI/UX audit X1, Ralf 2026-10-09; was ticked by Philipp 2026-10-04)
    # right after the consent "Demographische Angaben" with the standard questions age and gender from the
    # construct toolbox (the same items as inserted in the editor), or the bundle "Demografie kurz (RatSWD)"
    # as chosen on the page, then an empty "Block 1" for the questions
    if current_app.config.get("NEW_SURVEY_DEMOGRAPHICS", True):
        chosen = form.get("demografie")
        add_demographics(survey, chosen if chosen in DEMOGRAPHIC_CHOICES else "basis")
    # tests without demographics: an empty content block, as before
    survey.blocks.append(Block(position=len(survey.blocks), titles={l: survey.next_block_title() for l in survey.languages}))
    db.session.flush()
    from app import flow

    flow.normalize(survey)
    if label:
        links.set_label(survey, label, current_user)
    # on to the research plan (optional, "Überspringen"), not past it (UI/UX audit 2026-10-05, V22)
    survey.setup_step = "studienplan"
    db.session.commit()
    return survey, None


# the cards of the new questionnaire: key: (title, what it does)
STARTS = {"leer": ("Leer beginnen", "Schritt für Schritt: Titel, Studienplan, Sprachen, Einwilligung"),
          "vorlage": ("Aus einer Vorlage", "typische Studien mit Studienplan, Fragebogen und Dummy-Daten"),
          "datei": ("Aus einer Datei", "eine aus Askurious exportierte Befragungsdatei (.json oder .zip) oder einen Fragebogen als .lss, .qsf "
                       "oder .xml einlesen, kein Word oder PDF")}
STARTS_EN = {"leer": ("Start empty", "Step by step: title, research plan, languages, consent"),
             "vorlage": ("From a template", "typical designs with research plan, questionnaire and dummy data"),
             "datei": ("From a file", "read in a survey file exported from Askurious (.json or .zip) or a questionnaire as .lss, .qsf "
                       "or .xml, not Word or PDF")}


# the same three cards on the pages that make the other kinds (Ralf, 2026-10-12): {kind: {key: ((de), (en))}}
KIND_STARTS = {
    "live": {"leer": (("Leer beginnen", "Titel und Sprache, dann die erste Frage"),
                      ("Start empty", "title and language, then the first question")),
             "vorlage": (("Aus einer Vorlage", "fertige Abstimmungen: Feedback, unklarster Punkt, Vorwissen, Einstieg"),
                         ("From a template", "ready-made polls: feedback, muddiest point, prior knowledge, warm-up")),
             "datei": (("Aus einer Datei", "eine exportierte Live-Abstimmung (.json oder .zip) einlesen"),
                       ("From a file", "read in an exported live poll (.json or .zip)"))},
    "leitfaden": {"leer": (("Leer beginnen", "ein Themenblock, Kurzfragebogen und Postskript"),
                           ("Start empty", "one topic block, short questionnaire and postscript")),
                  "vorlage": (("Aus einer Vorlage", "problemzentriert, Experteninterview oder narrativ, mit Leitfragen"),
                              ("From a template", "problem-centred, expert or narrative, with guide questions")),
                  "datei": (("Aus einer Datei", "einen exportierten Leitfaden (.json oder .zip) einlesen"),
                            ("From a file", "read in an exported guide (.json or .zip)")),
                  # an interview guide without a guide (app/interview/material.py; Ralf 2026-12-16, EB1)
                  "texte": (("Vorhandene Texte auswerten", "Transkripte oder Dokumente hochladen und kodieren, ohne Leitfaden"),
                            ("Analyse existing texts", "upload transcripts or documents and code them, without a guide"))},
    "tagebuch": {"leer": (("Leer beginnen", "Titel und Sprache, eine Kurzbefragung „Moment“"),
                          ("Start empty", "title and language, one short survey “Moment”")),
                 "vorlage": (("Aus einer Vorlage", "feste Zeiten, zufällige Signale, Ereignis melden oder abends einmal"),
                             ("From a template", "fixed times, random signals, report an event or once in the evening")),
                 "datei": (("Aus einer Datei", "eine exportierte Tagebuchstudie (.json oder .zip) einlesen"),
                           ("From a file", "read in an exported diary survey (.json or .zip)"))},
}


def starts(kind=""):
    """The cards to begin with in the language of the page: of the new questionnaire, or of another kind
    (KIND_STARTS)."""
    if kind:
        return {k: pair[1 if english() else 0] for k, pair in KIND_STARTS[kind].items()}
    return STARTS_EN if english() else STARTS


# the pages a file can be read in from (?origin= on the form): the preview and a refusal lead back there
IMPORT_ORIGINS = {"live": ("live.new", "Neue Live-Abstimmung"), "leitfaden": ("interview.new", "Neuer Interviewleitfaden"),
                  "tagebuch": ("diary.new", "Neue Tagebuchstudie")}
IMPORT_ORIGINS_EN = {"live": "New live poll", "leitfaden": "New interview guide", "tagebuch": "New diary survey",
                     "": "New survey"}


def _interview_names(kind):
    """The names of interview modes and target groups for the overview of an interview guide."""
    if kind != "interview":
        return {}
    from app.interview import base as interview

    return {"interview_modes": interview.modes(), "interview_targets": interview.targets()}


def _save(survey, key, form, lang):
    from app import surveys

    if key == "projekt":
        error = surveys.apply_project(survey, form)
        if error:
            return error
        from app import study_plan, study_plan_web

        study_plan.apply_aims(survey, form)  # research question and aims, nothing else of the plan
        if form.getlist("languages") or "default_language" in form:
            surveys.apply_languages(survey, form)
        return None
    if key == "studienplan" and kind_of(survey) != "survey":
        # a diary survey or an interview guide: who takes part, as on its creating page before (_who_takes_part.html)
        from app import study_plan, study_plan_web

        study_plan.apply_who(survey, form)
        if kind_of(survey) == "interview":
            from app.interview import base as interview

            st = dict(survey.interview or {})
            if "target" in form:
                st["target"] = form.get("target") if form.get("target") in interview.TARGETS else ""
            if form.get("mode") in interview.MODES:
                st["mode"] = form.get("mode")
            survey.interview = st
        return None
    if key == "studienplan":
        from app import study_plan, study_plan_web

        study_plan_web.apply(survey, form)
        if form.get("demografie") in DEMOGRAPHIC_CHOICES + ("none",):
            set_demographics(survey, form.get("demografie"))
    if key == "team" and survey.consent_item is not None:
        # the responsible researchers, contact and funding are facts of the consent (items/consent.update_facts)
        item = survey.consent_item
        item.kind.apply_facts(item, form, lang)
    elif key == "team":  # an interview guide has no consent: the organisation of each person (publisher, DDI)
        for m in survey.members:
            if f"aff_{m.id}" in form:
                m.affiliation = form.get(f"aff_{m.id}", "").strip()[:300]
    elif key == "zeitplan" and survey.sampling is not None:
        from app.diary import base as diary

        survey.sampling = {**survey.sampling, **diary.join_settings(form, survey.sampling)}
        if diary.invite_only(survey) and not diary.invites(survey):  # the codes, once, when personal codes are chosen
            db.session.flush()
            diary.make_invites(survey, diary._int(form.get("persons"), 20, 1, 500))
    elif key == "ablauf":  # participation, and privacy and data quality where their fold was sent (wizard/_options.html)
        def change():
            surveys.apply_participation(survey, form)
            from app.surveys import base as survey_base

            if "privacy_shown" in form:
                survey_base.apply_privacy(survey, form)
            if "quality_shown" in form:
                survey_base.apply_quality_options(survey, form)

        surveys._with_consent(survey, change)
    elif key == "gestaltung":
        if form.get("preset"):
            ok, message = surveys.apply_theme_choice(survey, form.get("preset"))
            if not ok:
                return message
        if "key" in form:  # the image style (its cards send "key")
            surveys.apply_image_style(survey, form)
    elif key == "einwilligung" and survey.consent_item is not None:
        item = survey.consent_item
        problem = item.kind.facts_problem(form)
        if problem:
            return problem
        item.kind.apply_facts(item, form, lang)  # an untouched standard text follows the facts
        action = form.get("wizard")
        if action in ("draft_template", "draft_ai"):
            from app.editor import _draft_consent

            # saved before the AI is asked: an open write would keep the database locked for everyone (all
            # participants included) for as long as the answer takes
            db.session.commit()
            _draft_consent(item, lang, "template" if action == "draft_template" else "ai")
    return None


def go_to(survey, key):
    """The step of the setup the survey continues at ("Einrichtung fortsetzen"); None: the setup is over.
    The caller commits."""
    survey.setup_step = key
