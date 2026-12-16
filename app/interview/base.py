"""Interview guides ("Interviewleitfaden"): the third kind of survey, next to the questionnaire and the live vote
(concept interviewleitfaden-konzept.md, version 3, all decisions as recommended, Ralf 2026-10-04).

An interview guide is a survey with `Survey.interview` set (state below). It has no participant link: the
researchers conduct the interviews. The interview view (`conduct`) shows the guide; opened for a stored interview
("Interviews erheben", app/interview/data.py) it saves that interview as it goes, otherwise it keeps its ticks in the
browser tab only (interview.js, sessionStorage).

Blocks carry their part in `Block.settings["part"]`:
  guide  a Themenblock: Leitfragen (app/items/guide_question.py), hints (text), stimuli (image) and tasks (ranking,
         card sort, Likert, image choice; app/interview/tasks.py), each task belonging to the Leitfrage above it
  short  the Kurzfragebogen (Witzel 2000): simple element types and the task types, filled in on paper or in the
         recording tool
  post   the Postskript (Witzel 2000): the same, written by the interviewer after the interview
Themenblöcke stand in the order of their positions; the Kurzfragebogen before or after them (state "short"), the
Postskript at the end. There is no flow logic (randomizers, conditions, loops), with one exception: a Leitfrage or a
Themenblock may carry a filter "Nur stellen, wenn …" (app/interview/gate.py), by which the interview view in the
order "Der Reihe nach" leaves its pages out.

  guide       /guide/<code>                the guide: Themenblöcke on the left, the element editor beside them
  settings    /guide/<code>/settings  title, research question, target group, mode, order, parts, members
  export      /guide/<code>/export         the Word documents (app/interview/docx.py)
  conduct     /guide/<code>/conversation      the interview view, for a tablet or laptop during the interview

State: {"template", "target", "mode", "order": "free" | "linear", "short": "after" | "before" | "off", "post": bool}.
"""
from flask import g, render_template

from app import study_plan, surveys
from app.diary import base as diary_base
from app.extensions import db
from app.interview import case_vars as interview_case_vars
from app.interview import material as interview_material
from app.lang import de_en, english
from app.models import Block, Item, Survey

PARTS = {"guide": "Themenblock", "short": "Kurzfragebogen", "post": "Postskript"}
# what each part offers to add (concept 3.2, decision I6)
GUIDE_TYPES = {"guide_question": "Leitfrage", "info": "Hinweis (Text)", "image": "Stimulus (Bild)"}
# tasks (app/interview/tasks.py, concept konzept-interview-formate, stage 1 = A + D, Ralf 2026-10-20): in a
# Themenblock under a Leitfrage (A), and in the Kurzfragebogen and the Postskript too (D); the keys are palette keys
# ("image_choice" is the single choice with images, editor PRESETS)
TASK_TYPES = {"ranking": "Rangfolge", "card_sort": "Kartensortierung", "likert": "Likert-Bewertung", "image_choice": "Bildauswahl"}
TASK_ITEM_TYPES = ("ranking", "card_sort", "likert", "single_choice")  # the element types a task is made of
FORM_TYPES = {"single_choice": "Einfachauswahl", "multiple_choice": "Mehrfachauswahl", "text_input": "Freitext",
              "date_time": "Datum / Uhrzeit", "federal_state": "Bundesland", "rating": "Bewertung", **TASK_TYPES,
              "info": "Text"}
TARGETS = {"erwachsene": "Erwachsene", "jugendliche": "Jugendliche", "kinder": "Kinder",
           "fachleute": "Fachleute (Experteninterview)", "beschaeftigte": "Beschäftigte einer Organisation",
           "patienten": "Patientinnen und Patienten", "andere": "andere Zielgruppe"}
# the words of the DDI vocabulary ModeOfCollection (Interview.FaceToFace, .WebBased, .Telephone; Ralf 2026-10-27)
MODES = {"praesenz": "Persönliches Interview", "video": "Webbasiertes Interview (Video)", "telefon": "Telefonisches Interview",
         "gemischt": "Gemischt"}
ORDERS = {"free": ("Frei springen", "Themenblöcke in beliebiger Reihenfolge, wie das Gespräch es ergibt"),
          "linear": ("Der Reihe nach", "eine Leitfrage nach der anderen mit „Weiter“ und „Zurück“")}
SHORT = {"after": "nach dem Gespräch", "before": "vor dem Gespräch", "off": "ohne Kurzfragebogen"}
# what the template "Information und Einwilligung" says about the recording (app/interview/docx.py, decision I11)
AUDIO_KEEP = {"transcript": "bis die Transkription geprüft ist", "12": "1 Jahr", "24": "2 Jahre", "60": "5 Jahre"}
DATA_KEEP = {"60": "5 Jahre", "120": "10 Jahre", "end": "bis zum Ende des Projekts"}
DEFAULTS = {"template": "leer", "target": "", "mode": "praesenz", "order": "free", "short": "after", "post": True,
            "audio": True, "audio_keep": "transcript", "data_keep": "120", "versions": [],
            "prefix": "I",  # prefix of the interviews' identifiers (app/interview/data.py)
            # the transcript export (app/transcript_export.py): the page header's prefix (empty: the guide's title) and
            # the codes of the Kurzfragebogen questions that fill "Befragte(r)" (occupation, age, gender)
            "head_title": "", "head_job": "", "head_age": "", "head_gender": "",
            # "Vorhandene Texte auswerten" (app/interview/material.py): no guide shown, texts instead of interviews
            "texts": False, "material": None,
            "case_vars": []}  # Fallvariablen named by the researchers (app/interview/case_vars.py)
# the same lists in English for the researchers' pages (app/lang.py), shown through the functions below; the German
# ones stay what the documents and the templates' content use
PARTS_EN = {"guide": "Topic block", "short": "Short questionnaire", "post": "Postscript"}
GUIDE_TYPES_EN = {"guide_question": "Guide question", "info": "Note (text)", "image": "Stimulus (image)"}
TASK_TYPES_EN = {"ranking": "Ranking", "card_sort": "Card sorting", "likert": "Likert rating", "image_choice": "Image choice"}
FORM_TYPES_EN = {"single_choice": "Single choice", "multiple_choice": "Multiple choice", "text_input": "Free text",
                 "date_time": "Date / time", "federal_state": "Federal state", "rating": "Rating", **TASK_TYPES_EN,
                 "info": "Text"}
TARGETS_EN = {"erwachsene": "Adults", "jugendliche": "Adolescents", "kinder": "Children",
              "fachleute": "Experts (expert interview)", "beschaeftigte": "Employees of an organisation",
              "patienten": "Patients", "andere": "other target group"}
MODES_EN = {"praesenz": "Face-to-face interview", "video": "Web-based interview (video)", "telefon": "Telephone interview",
            "gemischt": "Mixed"}
ORDERS_EN = {"free": ("Jump freely", "topic blocks in any order, as the conversation goes"),
             "linear": ("In order", "one guide question after the other with “Next” and “Back”")}
SHORT_EN = {"after": "after the conversation", "before": "before the conversation", "off": "without short questionnaire"}
AUDIO_KEEP_EN = {"transcript": "until the transcription is checked", "12": "1 year", "24": "2 years", "60": "5 years"}
DATA_KEEP_EN = {"60": "5 years", "120": "10 years", "end": "until the end of the project"}


def day_text(iso):
    """A stored day "YYYY-MM-DD" in the page language: 06.10.2026 or 6 Oct 2026 (as timeutil.fmt)."""
    from app.timeutil import MONTHS_EN

    iso = (iso or "")[:10]
    if english():
        try:
            y, m, d = (int(x) for x in iso.split("-"))
            return f"{d} {MONTHS_EN[m - 1]} {y}"
        except (ValueError, IndexError):
            return iso
    return ".".join(reversed(iso.split("-"))) if iso else ""


def _shown(de, en):
    return en if english() else de


def parts():
    """PARTS in the language of the page (likewise the functions below for the other lists)."""
    return _shown(PARTS, PARTS_EN)


def guide_types():
    return _shown(GUIDE_TYPES, GUIDE_TYPES_EN)


def form_types():
    return _shown(FORM_TYPES, FORM_TYPES_EN)


def task_types():
    return _shown(TASK_TYPES, TASK_TYPES_EN)


def targets():
    return _shown(TARGETS, TARGETS_EN)


def modes():
    return _shown(MODES, MODES_EN)


def orders():
    return _shown(ORDERS, ORDERS_EN)


def shorts():
    return _shown(SHORT, SHORT_EN)


def audio_keeps():
    return _shown(AUDIO_KEEP, AUDIO_KEEP_EN)


def data_keeps():
    return _shown(DATA_KEEP, DATA_KEEP_EN)


VERSION_KEYS = ("n", "at", "by", "note", "text", "sha256", "name", "zenodo", "material_license")

WITZEL = ("Witzel, A. (2000). Das problemzentrierte Interview. Forum Qualitative Sozialforschung / Forum: Qualitative "
          "Social Research, 1(1), Art. 22. https://doi.org/10.17169/fqs-1.1.1132")
SCHUETZE = "Schütze, F. (1983). Biographieforschung und narratives Interview. Neue Praxis, 13(3), 283–293."
HOPF = ("Hopf, C. (1978). Die Pseudo-Exploration: Überlegungen zur Technik qualitativer Interviews in der "
        "Sozialforschung. Zeitschrift für Soziologie, 7(2), 97–115. https://doi.org/10.1515/zfsoz-1978-0201")


def template_sources():
    from app.items.guide_question import GLAESER_LAUDEL, HELFFERICH

    return [(de_en("Leitfadenschema", "Guide scheme"), [HELFFERICH]),
            (de_en("Vorlagen", "Templates"), [WITZEL, GLAESER_LAUDEL, SCHUETZE])]


def guide_sources(survey):
    """The full citations a guide document names: the scheme, and the source of its template."""
    from app.items.guide_question import GLAESER_LAUDEL, HELFFERICH

    return [HELFFERICH] + {"witzel": [WITZEL], "narrativ": [SCHUETZE], "experte": [GLAESER_LAUDEL]}.get(state(survey)["template"], [])


def guide_runs(block):
    """A Themenblock for a document: its Leitfragen together in tables, hints and stimuli between them where they
    stand. [{"table": bool, "elements": [...]}]"""
    out = []
    for item in block.items:
        if item.type == "page_break":
            continue
        table = item.type == "guide_question"
        if out and out[-1]["table"] and table:
            out[-1]["elements"].append(item)
        else:
            out.append({"table": table, "elements": [item]})
    return out


def state(survey):
    raw = dict(survey.interview or {})
    out = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    out["order"] = out["order"] if out["order"] in ORDERS else "free"
    out["short"] = out["short"] if out["short"] in SHORT else "after"
    out["mode"] = out["mode"] if out["mode"] in MODES else "praesenz"
    out["target"] = out["target"] if out["target"] in TARGETS else ""
    out["post"] = bool(out["post"])
    out["audio"] = bool(out["audio"])
    out["audio_keep"] = out["audio_keep"] if out["audio_keep"] in AUDIO_KEEP else "transcript"
    out["data_keep"] = out["data_keep"] if out["data_keep"] in DATA_KEEP else "120"
    out["prefix"] = out["prefix"] if out["prefix"] in ("I", "E", "P", "B") else "I"
    for key in ("head_title", "head_job", "head_age", "head_gender"):
        out[key] = out[key][:120] if isinstance(out[key], str) else ""
    out["texts"] = bool(out["texts"])
    out["case_vars"] = interview_case_vars.clean(out["case_vars"])
    out["material"] = interview_material.clean(out["material"]) if out["texts"] or out["material"] else None
    out["versions"] = [{k: v.get(k) for k in VERSION_KEYS} for v in out["versions"] if isinstance(v, dict)]         if isinstance(out["versions"], list) else []
    return out


def guide_state(survey):
    """The settings without the versions: what a copy or a survey file takes (its versions stay with the original)."""
    return {k: v for k, v in state(survey).items() if k != "versions"}


def part(block):
    value = (block.settings or {}).get("part")
    return value if value in PARTS else "guide"


def guide_blocks(survey):
    return sorted((b for b in survey.blocks if part(b) == "guide"), key=lambda b: b.position)


def form_block(survey, which):
    """The block of the Kurzfragebogen ("short") or the Postskript ("post"), if there is one."""
    return next((b for b in sorted(survey.blocks, key=lambda b: b.position) if part(b) == which), None)


def shown_form(survey, which):
    """The block of a part if the guide uses it (settings), else None."""
    st = state(survey)
    on = st["short"] != "off" if which == "short" else st["post"]
    return form_block(survey, which) if on else None


def ordered_blocks(survey):
    """All blocks the guide shows, in the order of an interview: [(part, block)]."""
    st, out = state(survey), []
    short, post = shown_form(survey, "short"), shown_form(survey, "post")
    if short is not None and st["short"] == "before":
        out.append(("short", short))
    out += [("guide", b) for b in guide_blocks(survey)]
    if short is not None and st["short"] == "after":
        out.append(("short", short))
    if post is not None:
        out.append(("post", post))
    return out


def addable(block):
    """What a block offers to add: {type key: name in the language of the page}."""
    return guide_types() if part(block) == "guide" else form_types()


def may_add(survey, block, kind_key):
    """Whether an element of this type may go into this block (editor.add_item): in a guide only the types of the
    block's part (a Themenblock also the task types), the Leitfrage nowhere else."""
    if survey.interview is None:
        return kind_key != "guide_question"
    if part(block) == "guide":
        return kind_key in GUIDE_TYPES or kind_key in TASK_ITEM_TYPES
    return kind_key in FORM_TYPES


def is_task(item):
    """A task of a Themenblock (app/interview/tasks.py): an element of a task type there."""
    return item.type in TASK_ITEM_TYPES and item.block is not None and part(item.block) == "guide"


def planned_minutes(block):
    return sum(i.kind.minutes(i) for i in block.items if i.type == "guide_question")


# --- Unterfragen (concept unterfragen-konzept, Ralf 2026-10-18: A, F, E1-E6 as recommended) -------------------


def is_sub(item):
    """Indented as an Unterfrage (`config.sub`); whether it has a Leitfrage to belong to says `outline`."""
    return item.type == "guide_question" and bool((item.config or {}).get("sub"))


def outline(block):
    """The elements of a block with the Leitfrage each Unterfrage belongs to: [(item, Leitfrage or None)]. An
    Unterfrage belongs to the Leitfrage it follows directly or after other Unterfragen of it; one without such a
    Leitfrage (first in its block, after a hint or a stimulus) stands as a Leitfrage of its own (`settle`). A task
    between them does not part an Unterfrage from its Leitfrage (it belongs to that Leitfrage too, `task_owner`)."""
    out, main = [], None
    guide = part(block) == "guide"
    for item in block.items:
        if item.type == "page_break":
            continue
        if item.type != "guide_question":
            if not (guide and item.type in TASK_ITEM_TYPES):
                main = None
            out.append((item, None))
        elif is_sub(item) and main is not None:
            out.append((item, main))
        else:
            main = item
            out.append((item, None))
    return out


def subs_of(block):
    """{Leitfrage id: [its Unterfragen in their order]}"""
    out = {}
    for item, main in outline(block):
        if main is not None:
            out.setdefault(main.id, []).append(item)
    return out


def task_owner(block):
    """{task id: the Leitfrage it belongs to}: a task of a Themenblock belongs to the Leitfrage above it (directly or
    after its Unterfragen and other tasks of it); one without (first in its block, after a hint or a stimulus) stands
    alone. The interview view shows it on its Leitfrage's page, beneath the Unterfragen."""
    out, main = {}, None
    if part(block) != "guide":
        return out
    for item, leitfrage in outline(block):
        if item.type == "guide_question":
            main = leitfrage or item
        elif item.type in TASK_ITEM_TYPES:
            if main is not None:
                out[item.id] = main
        else:
            main = None
    return out


def tasks_of(block):
    """{Leitfrage id: [its tasks in their order]}"""
    out, owned = {}, task_owner(block)
    for item in block.items:
        if item.id in owned:
            out.setdefault(owned[item.id].id, []).append(item)
    return out


def members_of(block):
    """{Leitfrage id: the Unterfragen and tasks that move with it, in their order}"""
    return {u[0].id: u[1:] for u in units(block) if len(u) > 1}


def task_at(block, selected):
    """Where "+ Aufgabe" puts the new task in `block` (an index of block.items): after the unit of the selected
    Leitfrage (or of the Leitfrage the selected Unterfrage or task belongs to); None (the end) without one there."""
    if selected is None or selected.block_id != block.id:
        return None
    unit = next((u for u in units(block) if selected in u), None)
    if unit is None or unit[0].type != "guide_question":
        return None
    return block.items.index(unit[-1]) + 1


def units(block):
    """The elements of a block as they move: a Leitfrage with its Unterfragen and its tasks, every other element
    alone. [[item]]"""
    out, owned = [], task_owner(block)
    for item, main in outline(block):
        if (main is not None or item.id in owned) and out:
            out[-1].append(item)
        else:
            out.append([item])
    return out


def settle(block):
    """An Unterfrage without a Leitfrage to belong to becomes a Leitfrage again (after a move or a deletion)."""
    belongs = {item.id for item, main in outline(block) if main is not None}
    for item in block.items:
        if is_sub(item) and item.id not in belongs:
            item.config = {**(item.config or {}), "sub": False}


def _set_sub(item, on):
    config = {**(item.config or {}), "sub": on}
    if on:
        config["core"] = False  # an Unterfrage is never a Kernfrage (E3)
    item.config = config


def add_sub(survey, main, question="", when=""):
    """A new Unterfrage after the last Unterfrage of the Leitfrage `main` (the guide's "+ Unterfrage", the AI
    assistant's suggestions). Returns it."""
    block = main.block
    new = _guide_item(survey, ("guide_question", question, [], [], [], "", False, 10))
    _set_sub(new, True)
    if when:
        lang = survey.default_language
        new.texts = {**new.texts, lang: {**new.texts[lang], "when": when}}
    rows = [i for i in block.items if i.type != "page_break"]
    group = [i for i in next(u for u in units(block) if u[0] is main) if i.type == "guide_question"]  # before its tasks
    at = rows.index(group[-1]) + 1
    _arrange({block: rows[:at] + [new] + rows[at:] + [i for i in block.items if i.type == "page_break"]})
    db.session.flush()
    return new


def add_question(survey, block, question, hint="", aspects=(), keep=(), probes=()):
    """A new Leitfrage at the end of the Themenblock `block`, before its page breaks (the MCP tool add_guide_question;
    the guide page adds through the element editor). Returns it."""
    new = _guide_item(survey, ("guide_question", question, list(aspects), list(keep), list(probes), hint, False, 10))
    rows = [i for i in block.items if i.type != "page_break"]
    _arrange({block: rows + [new] + [i for i in block.items if i.type == "page_break"]})
    db.session.flush()
    return new


def set_question(survey, item, question=None, hint=None, when=None, core=None, minutes=None):
    """Change the prompt, the hint, "Wann stellen?" of an Unterfrage, the tick "Kernfrage" or the planned minutes of a
    Leitfrage, in the guide's default language; what is None stays. An Unterfrage is never a Kernfrage (E3)."""
    lang = survey.default_language
    texts = dict((item.texts or {}).get(lang) or {})
    for key, value in (("question", question), ("hint", hint), ("when", when)):
        if value is not None:
            texts[key] = value
    item.texts = {**(item.texts or {}), lang: texts}
    config = dict(item.config or {})
    if core is not None:
        config["core"] = bool(core) and not is_sub(item)
    if minutes is not None:
        config["minutes"] = minutes
    item.config = config


def delete_item(item):
    """Delete an element of a Themenblock: its Unterfragen stand as Leitfragen then (E4), it goes to the trash.
    Returns whether the trash keeps it ("Rückgängig" brings it back). Part of the caller's transaction."""
    from app import trash

    block = item.block
    for sub in subs_of(block).get(item.id, []):
        _set_sub(sub, False)
    kept = trash.put(item)
    block.items.remove(item)
    for n, row in enumerate(block.items):
        row.position = n
    settle(block)
    return kept


def _arrange(rows_by_block):
    """Give each block its rows in this order ({block: [item]}). All lists are built before anything changes: an
    autoflush in between would treat an item as an orphan (delete-orphan) and delete it (editor _place)."""
    with db.session.no_autoflush:
        for block, rows in rows_by_block.items():
            block.items = rows
        for block, rows in rows_by_block.items():
            for n, row in enumerate(rows):
                row.position = n


# --- templates (concept 4.1, decision I4) ----------------------------------------------------------------------
# blocks: (title, part, [elements]); an element: ("guide_question", prompt, aspects, keep, probe, hint, core, minutes),
# ("info", text), or a form element (type, question, options or None)

KEEP = ["Und wie ging es dann weiter?", "Können Sie das noch genauer erzählen?", "Wie war das für Sie?"]
SHORT_DEFAULT = [
    ("text_input:integer", "Wie alt sind Sie?", None),
    ("single_choice", "Welches Geschlecht haben Sie?", ["weiblich", "männlich", "divers", "keine Angabe"]),
    ("single_choice", "Was ist Ihr höchster Bildungsabschluss?",
     ["kein Abschluss", "Haupt- oder Volksschulabschluss", "Mittlere Reife", "Abitur oder Fachhochschulreife",
      "Hochschulabschluss", "anderer Abschluss"]),
    ("single_choice", "Sind Sie zurzeit erwerbstätig?", ["Vollzeit", "Teilzeit", "nicht erwerbstätig", "in Ausbildung oder Studium"]),
]
POST_DEFAULT = [
    ("date_time", "Datum des Interviews", None),
    ("single_choice", "Interviewform", list(MODES.values())),
    ("text_input:long", "Gesprächsatmosphäre und Rahmen (Ort, Störungen, Anwesende)", None),
    ("text_input:long", "Inhalte vor dem Einschalten und nach dem Ausschalten der Aufnahme", None),
    ("text_input:long", "Nonverbale Auffälligkeiten", None),
    ("text_input:long", "Ideen und Auffälligkeiten für die Auswertung", None),
]
OPENING = ("info", "Begrüßung und Dank. Ablauf, Dauer und Tonaufnahme erklären, Fragen klären, Einwilligung einholen. "
                   "Die Aufnahme erst nach der Einwilligung starten.")
CLOSING_Q = ("guide_question", "Wir sind am Ende angekommen. Gibt es noch etwas, das Ihnen wichtig ist und über das wir "
                               "noch nicht gesprochen haben?", [], [], [], "Dank; Aufnahme beenden; Postskript direkt im Anschluss.", False, 5)

# name and description of each template in English (its blocks and questions are content in the survey's language)
TEMPLATES_EN = {
    "leer": ("Empty", "one topic block, short questionnaire and postscript"),
    "witzel": ("Problem-centred interview", "after Witzel (2000): opening, two topic blocks, short questionnaire after the "
                                            "conversation, postscript"),
    "experte": ("Expert interview", "after Gläser & Laudel (2010): the person's role, subject topics with core questions, closing"),
    "narrativ": ("Narrative interview", "after Schütze (1983): narrative prompt, immanent and exmanent follow-up questions"),
}


def template_names():
    """{key: (name, description)} of the templates in the language of the page."""
    return {key: (TEMPLATES_EN[key] if english() else spec[:2]) for key, spec in TEMPLATES.items()}


TEMPLATES = {
    "leer": ("Leer", "ein Themenblock, Kurzfragebogen und Postskript", "after", [
        ("Themenblock 1", "guide", [("guide_question", "", [], [], [], "", False, 10)]),
    ]),
    "witzel": ("Problemzentriertes Interview", "nach Witzel (2000): Einstieg, zwei Themenblöcke, Kurzfragebogen nach dem Gespräch, Postskript", "after", [
        ("Einstieg", "guide", [OPENING,
                               ("guide_question", "Zum Einstieg: Erzählen Sie doch einmal, wie Sie zu [Thema] gekommen sind.",
                                ["Anlass", "erste Erfahrungen", "beteiligte Personen"], KEEP[:2],
                                ["Seit wann beschäftigt Sie [Thema]?"], "Nicht unterbrechen, Pausen aushalten.", True, 10)]),
        ("Themenblock 1", "guide", [("guide_question", "Wie erleben Sie [Thema 1] im Alltag? Erzählen Sie doch einmal.",
                                     ["Aspekt A", "Aspekt B"], KEEP, ["Konkrete Frage zu Aspekt A?"], "", True, 15)]),
        ("Themenblock 2", "guide", [("guide_question", "Wenn Sie an [Thema 2] denken: Was fällt Ihnen dazu ein?",
                                     ["Aspekt C", "Aspekt D"], KEEP, ["Konkrete Frage zu Aspekt C?"], "", False, 15)]),
        ("Abschluss", "guide", [CLOSING_Q]),
    ]),
    "experte": ("Experteninterview", "nach Gläser & Laudel (2010): Rolle der Person, Sachthemen mit Kernfragen, Abschluss", "after", [
        ("Einstieg", "guide", [OPENING,
                               ("guide_question", "Beschreiben Sie bitte zu Beginn Ihre Aufgaben und Ihre Rolle in [Organisation].",
                                ["Position", "Zuständigkeiten", "Dauer der Tätigkeit"], KEEP[1:2], [], "", True, 5)]),
        ("Sachthema 1", "guide", [("guide_question", "Wie läuft [Prozess] bei Ihnen ab?",
                                   ["Beteiligte", "Entscheidungen", "Probleme"], KEEP[1:2], ["Wer entscheidet über …?"], "", True, 15)]),
        ("Sachthema 2", "guide", [("guide_question", "Welche Entwicklungen sehen Sie bei [Thema]?",
                                   ["Ursachen", "Folgen"], KEEP[1:2], ["Woran machen Sie das fest?"], "", False, 15)]),
        ("Abschluss", "guide", [("guide_question", "Mit wem sollte ich zu diesem Thema unbedingt noch sprechen?",
                                 [], [], [], "Kontaktdaten weiterer Personen nicht hier notieren.", False, 5), CLOSING_Q]),
    ]),
    "narrativ": ("Narratives Interview", "nach Schütze (1983): Erzählaufforderung, immanente und exmanente Nachfragen", "off", [
        ("Erzählaufforderung", "guide", [OPENING,
                                         ("guide_question", "Ich möchte Sie bitten, mir Ihre Geschichte zu erzählen: wie alles "
                                          "angefangen hat und wie es weiterging, bis heute. Sie können sich dafür so viel Zeit nehmen, "
                                          "wie Sie möchten. Ich werde Sie nicht unterbrechen.",
                                          [], [], [], "Die Haupterzählung nicht unterbrechen; Notizen für Nachfragen machen.", True, 45)]),
        ("Immanente Nachfragen", "guide", [("info", "Nachfragen zu Stellen der Erzählung, die unklar, angedeutet oder "
                                                    "abgebrochen blieben, in der Reihenfolge der Erzählung: „Sie haben erzählt, dass … "
                                                    "Können Sie darüber noch mehr erzählen?“")]),
        ("Exmanente Nachfragen", "guide", [("info", "Eigene Fragen der Forschung, die in der Erzählung nicht vorkamen; erst jetzt, "
                                                    "auch Fragen nach Beschreibungen und Begründungen.")]),
    ]),
}


def _form_item(survey, kind_key, question, options):
    from app import items
    from app.editor import _unique_code
    from app.items.choice import _new_id

    lang = survey.default_language
    variant = ""
    if ":" in kind_key:
        kind_key, variant = kind_key.split(":", 1)
    kind = items.get(kind_key)
    config, texts = kind.default_config(), {**kind.default_texts(lang), "question": question}
    if options:
        config["options"] = [{"id": _new_id(), "code": str(n)} for n in range(1, len(options) + 1)]
        texts["options"] = {o["id"]: label for o, label in zip(config["options"], options)}
    if variant == "integer":
        config.update(validation="integer", min=0, max=120)
    if variant == "long":
        config.update(multiline=True)
    return Item(type=kind_key, answer_mode="optional", code=_unique_code(survey, "K"), config=config, texts={lang: texts})


def _guide_item(survey, spec):
    from app.editor import _unique_code
    from app.items.base import new_id

    lang = survey.default_language
    if spec[0] == "info":
        return Item(type="info", answer_mode="optional", code=_unique_code(survey, "H"), config={}, texts={lang: {"question": spec[1]}})
    _, prompt, aspects, keep, probe, hint, core, minutes = spec
    config, texts = {"core": core, "minutes": minutes}, {"question": prompt, "hint": hint}
    for key, rows in (("aspects", aspects), ("keep", keep), ("probe", probe)):
        ids = [new_id() for _ in rows]
        config[key], texts[key] = ids, dict(zip(ids, rows))
    return Item(type="guide_question", answer_mode="optional", code=_unique_code(survey, "L"), config=config, texts={lang: texts})


def reflow(survey, guides=None):
    """A flat flow in the order of a guide: the Themenblöcke (in the order `guides`, else as they stand), then the
    Kurzfragebogen and the Postskript. flow.normalize then gives every block its position."""
    from app import flow

    guides = guides if guides is not None else guide_blocks(survey)
    rest = sorted((b for b in survey.blocks if part(b) != "guide"), key=lambda b: (part(b) == "post", b.position))
    db.session.flush()
    survey.flow = {"t": "root", "children": [{"t": "block", "block": b.id} for b in list(guides) + rest]}
    flow.normalize(survey)


def _add_block(survey, title, which, position):
    block = Block(position=position, titles={survey.default_language: title}, settings={"part": which})
    survey.blocks.append(block)
    return block


def add_guide_block(survey):
    """A new Themenblock at the end of the guide, named with the next free number. Returns (block, number)."""
    blocks = guide_blocks(survey)
    n = len(blocks) + 1
    names = {b.title() for b in blocks}
    while f"Themenblock {n}" in names:
        n += 1
    new = _add_block(survey, f"Themenblock {n}", "guide", max((b.position for b in survey.blocks), default=-1) + 1)
    reflow(survey, blocks + [new])
    return new, n


def rename_block(survey, block, title):
    block.titles = {**(block.titles or {}), survey.default_language: title}


def switch_off(survey, which):
    """Take the Kurzfragebogen ("short") or the Postskript ("post") out of the guide; its block stays with its
    questions."""
    st = state(survey)
    st.update(short="off") if which == "short" else st.update(post=False)
    survey.interview = st


def move_block(survey, block, up):
    """Move a Themenblock one place up or down. False when it is at the end already."""
    blocks = guide_blocks(survey)
    at = blocks.index(block)
    other = at - 1 if up else at + 1
    if not 0 <= other < len(blocks):
        return False
    blocks[at], blocks[other] = blocks[other], blocks[at]
    reflow(survey, blocks)
    return True


def place_block(survey, block, target, before):
    """Put a Themenblock before or after another one."""
    rest = [b for b in guide_blocks(survey) if b is not block]
    at = rest.index(target) + (0 if before else 1)
    reflow(survey, rest[:at] + [block] + rest[at:])


def _fill_block(survey, block, elements):
    for n, spec in enumerate(elements):
        item = _guide_item(survey, spec) if part(block) == "guide" else _form_item(survey, *spec)
        item.position = n
        block.items.append(item)
        db.session.flush()  # the next element's code is unique against this one


def build_template(survey, key):
    """The blocks of a template, with the Kurzfragebogen and the Postskript."""
    _, _, short_when, blocks = TEMPLATES[key]
    n = 0
    for title, which, elements in blocks:
        _fill_block(survey, _add_block(survey, title, which, n), elements)
        n += 1
    _fill_block(survey, _add_block(survey, "Kurzfragebogen", "short", n), SHORT_DEFAULT)
    _fill_block(survey, _add_block(survey, "Postskript", "post", n + 1), POST_DEFAULT)
    return short_when


SUB_ACTIONS = ("indent", "outdent", "item_up", "item_down", "add_sub", "delete_item")


def _short_items(survey):
    """[(code, question)] of the Kurzfragebogen, to pick what fills "Befragte(r)" in the transcript head."""
    from app.interview import data as interview_data
    from app.items.base import plain

    return [(i.code, f"{i.code}: {plain(i.text('question'))[:80]}")
            for i in interview_data.form_items(survey, "short") if i.kind.collects_answer]


# --- export ----------------------------------------------------------------------------------------------------

DOCUMENTS_EN = {
    "leitfaden": ("Guide", "per topic block the table with narrative prompt, aspects, maintenance questions and specific "
                           "questions (Helfferich, 2011), with notes, core questions and duration"),
    "interviewkarte": ("Interview card", "only narrative prompts and aspects, large, one page per topic block, for the "
                                         "conversation without a device"),
    "einwilligung": ("Information and consent", "template to sign, from your settings (audio recording, retention), "
                                                "to adapt to your study and your ethics committee"),
    "kurzfragebogen": ("Short questionnaire", "to fill in on paper, with a field for the interview identifier"),
    "postskript": ("Postscript", "for the notes right after the interview, with a field for the interview identifier"),
}

DOCUMENTS = {
    "leitfaden": ("Leitfaden", "je Themenblock die Tabelle mit Erzählaufforderung, Aspekten, Aufrechterhaltungsfragen und "
                               "konkreten Fragen (Helfferich, 2011), dazu Hinweise, Kernfragen und Dauer"),
    "interviewkarte": ("Interviewkarte", "nur Erzählaufforderungen und Aspekte, groß, eine Seite je Themenblock, für das Gespräch ohne Gerät"),
    "einwilligung": ("Information und Einwilligung", "Vorlage zum Unterschreiben aus Ihren Einstellungen (Tonaufnahme, Aufbewahrung), "
                                                     "zum Anpassen an Ihre Studie und Ihre Ethikkommission"),
    "kurzfragebogen": ("Kurzfragebogen", "zum Ausfüllen auf Papier, mit Feld für die Interviewkennung"),
    "postskript": ("Postskript", "für die Notizen direkt nach dem Interview, mit Feld für die Interviewkennung"),
}


def documents(survey):
    """The documents this guide offers: the forms only while their part is used."""
    names = DOCUMENTS_EN if english() else DOCUMENTS
    return {k: v for k, v in names.items()
            if not (k == "kurzfragebogen" and shown_form(survey, "short") is None)
            and not (k == "postskript" and shown_form(survey, "post") is None)}


def _coding_projects(survey):
    """The analyses of "Interviews kodieren" whose category systems the export lists (only for their team, who alone
    may download them, app/transcript_coding/export.py)."""
    from app.transcript_coding import base as transcript_coding

    if not transcript_coding.team(survey):
        return []
    return transcript_coding.projects(survey)


# --- the interview view ----------------------------------------------------------------------------------------


def steps(survey):
    """The pages of the interview view in their order: one per Leitfrage (with its Unterfragen), hint or stimulus of a
    Themenblock, one per Kurzfragebogen and Postskript, and a closing page. [{"part", "block", "item" or None, "n",
    "subs" and "gates" for a page of a Themenblock}]; "gates": the filters of its Themenblock and its Leitfrage as
    the interview view reads them (app/interview/gate.py), both must hold."""
    from app.interview import gate as interview_gate

    out = []
    for which, block in ordered_blocks(survey):
        if which == "guide":
            subs, tasks, owned = subs_of(block), tasks_of(block), task_owner(block)
            block_gate = interview_gate.attr(survey, interview_gate.of_block(block))
            for item, main in outline(block):
                # an Unterfrage is shown on its Leitfrage's page (E1), a task too (app/interview/tasks.py)
                if (item.type in GUIDE_TYPES or item.type in TASK_ITEM_TYPES) and main is None and item.id not in owned:
                    item_gate = interview_gate.attr(survey, interview_gate.of_item(item))
                    gates = ([{**block_gate, "scope": "block"}] if block_gate else []) + ([{**item_gate, "scope": "item"}] if item_gate else [])
                    out.append({"part": which, "block": block, "item": item, "subs": subs.get(item.id, []),
                                "tasks": tasks.get(item.id, []), "gates": gates})
        elif any(i.type != "page_break" for i in block.items):
            out.append({"part": which, "block": block, "item": None})
    out.append({"part": "end", "block": None, "item": None})
    leads = interview_gate.numbers(survey)
    for n, step in enumerate(out):
        step["n"] = n
        step["lead"] = leads.get(step["item"].id) if step["item"] is not None else None  # "Leitfrage 4"
    return out


def conduct_page(survey, row, record=None, offline=False, access=None):
    """The interview view of `row` (None: a trial without saving). offline: the field view of app/interview/offline.py,
    `row` a placeholder whose place the device picks; nothing of the server's interviews is in the page."""
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data
    from app.interview import tasks as interview_tasks

    conference = False
    if row is not None:
        g.microphone = True  # the view records the interview (app/interview/audio.py; Permissions-Policy in create_app)
        # the sound of the video conference shared with the browser (for everyone since 2026-10-16; before, the
        # experimental "conference"): offered once the interview has consent to a recording
        conference = bool(((row.interview or {}).get("consent") or {}).get("audio"))
        if conference:
            g.display_capture = True
    from app.interview import screen as interview_screen

    # the interviewee's own screen (experimental, app/interview/screen.py): for a stored interview of a guide with tasks
    # (regular since 2026-10-22); also for a guide without tasks whose Kurzfragebogen can go there (Ralf, A);
    # never in the field view of the offline mode
    screen = (row is not None and not offline and (bool(interview_tasks.tasks(survey)) or bool(interview_screen.short_items(survey)))
              and interview_screen.offered(survey))
    from app.interview import offline as interview_offline

    return render_template("interview/conduct.html", survey=survey, st=state(survey), steps=steps(survey), conference=conference,
                           offline=offline, offline_days=interview_offline.DAYS,
                           offline_max=interview_offline.MAX_SLOTS, offline_default=interview_offline.DEFAULT_SLOTS,
                           offline_access=access, modes=modes(), consent_forms=interview_data.consent_forms(),
                           screen=screen, screen_minutes=interview_screen.OPEN_MINUTES, screen_hours=interview_screen.HOURS,
                           rows=ordered_blocks(survey), parts=parts(), planned=planned_minutes, orders=orders(), row=row,
                           record=record, form_answers=interview_data.form_answers(survey, row) if row and not offline else {},
                           next_part=interview_audio.next_part, task_kind=interview_tasks.kind_name,
                           task_item_types=TASK_ITEM_TYPES,
                           sources=[(de_en("Reihenfolge im Gespräch", "Order in the conversation"), [HOPF]),
                                    (de_en("Kurzfragebogen und Postskript", "Short questionnaire and postscript"), [WITZEL])])


# --- the other pages of a survey -------------------------------------------------------------------------------

# what an interview guide may open of the pages of a survey (everything else goes to the guide, concept 4.2)
OPEN_SURVEY_PAGES = {"add_member", "remove_member", "move_member", "set_member_role", "add_group_access",
                     "remove_group_access", "set_group_access", "archive", "delete", "duplicate",
                     "export_file", "export_zip", "set_label", "set_showcase"}
CLOSED_EDITOR_PAGES = {"index", "flow_add", "flow_node", "loop_table", "preview_survey", "preview_block", "comments_page",
                       "ai_scale", "ai_ideas", "ai_more", "add_block", "move_block", "place_block", "copy_item_to",
                       "make_linked", "join_linked", "text_review_survey"}




def new_guide(user, title, lang, st, research_question, plan):
    """A new interview guide of `user` with its settings `st`, on into the setup wizard. The caller adds the project
    fields and the member and commits."""
    survey = Survey(title=title, created_by_id=user.id, languages=[lang], default_language=lang, language_choice=False,
                    interview=st, research_question=research_question.strip()[:3000], erase_code=False, retention=None,
                    setup_step="studienplan")
    survey.study_plan = plan
    db.session.add(survey)
    return survey


def create_guide(user, title, lang, form):
    """A new interview guide as the form "Neuer Interviewleitfaden" makes it (interview.new, the MCP tool create_survey
    with kind interview_guide): template, order, target group and mode from `form` (unknown values: the defaults),
    the research question and the project fields, `user` as its admin, the template's topic blocks built. The caller
    commits."""
    texts = bool(form.get("texts"))  # the start card "Vorhandene Texte auswerten": an empty guide, hidden
    key = form.get("template") if form.get("template") in TEMPLATES and not texts else "leer"
    st = {**DEFAULTS, "template": key, "texts": texts, "material": interview_material.clean({}) if texts else None,
          "order": form.get("order") if form.get("order") in ORDERS else "free",
          "target": form.get("target") if form.get("target") in TARGETS else "",
          "mode": form.get("mode") if form.get("mode") in MODES else "praesenz"}
    survey = new_guide(user, title, lang, st, form.get("research_question", ""), study_plan.start_plan(form, lang))
    diary_base.project_fields(survey, form)
    surveys.add_person(survey, user, user.name)
    db.session.flush()
    short_when = build_template(survey, key)
    set_state(survey, {**st, "short": short_when})
    reflow(survey)
    return survey


def texts_only(survey):
    """Whether the guide only analyses texts ("Vorhandene Texte auswerten"): no tab "Leitfaden", texts instead of
    interviews, until someone chooses "Leitfaden ergänzen" (app/interview/material.py)."""
    return survey is not None and bool((survey.interview or {}).get("texts"))


def add_guide(survey):
    """"Leitfaden ergänzen": the guide becomes an ordinary interview guide; texts, analyses and the material stay.
    The caller commits."""
    set_state(survey, {**dict(survey.interview or {}), "texts": False})


def set_material(survey, form):
    """The step "Material" of the wizard, and the target group it asks as the step "Wer nimmt teil?" does. The
    caller commits."""
    st = dict(survey.interview or {})
    st["material"] = interview_material.from_form(form)
    if "target" in form:
        st["target"] = form.get("target") if form.get("target") in TARGETS else ""
    set_state(survey, st)


def set_state(survey, st):
    """The settings of the guide (Survey.interview) as a whole. The caller commits."""
    survey.interview = st


def retitle(survey, title, research_question):
    """Title and research question of the guide. The caller commits."""
    survey.title = title
    survey.research_question = research_question.strip()[:3000]
