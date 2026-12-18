"""The names and filters every template may use, on both sides (architecture review 2026-11-29, E8).

They were registered by the blueprints of the pages that brought them (the editor, the survey pages, the interview
pages). A container of the participants loads only the blueprints of its side (app/factory/pages.py), so the names
its templates need too live here, in a module without pages, and the step `templating` registers them for every
container. A name only the pages of the researchers use may stay with its blueprint."""
import re
import secrets

from flask import g
from flask_login import current_user

from app import undo
from app.items.base import fill
from app.items.base import new_id as base_new_id
from app.lang import de_en


def csp_nonce():
    """The nonce of this response for a <style> element: the content policy lets a style element run only with it
    (style-src-elem, app/factory/responses.py), so a style block that got into a page through text does not apply.
    One per request; the header takes the same one."""
    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(18)
    return g.csp_nonce


def new_id():
    return base_new_id()


def edit_history(survey):
    """The steps the arrows in a survey's head offer the current person (editor/_undo.html)."""
    return undo.history(survey, current_user)


def _undo_helpers():
    return {"undo_when": undo.when, "undo_shown": undo.SHOWN, "undo_label": undo.label}


def consent_confirmations():
    from app.items.consent import CONFIRMATIONS

    return CONFIRMATIONS


def consent_labels():
    from app.items.consent import CONFIRMATION_LABELS

    return {key: de_en(de, en) for key, (de, en) in CONFIRMATION_LABELS.items()}


def consent_default(key, lang, config):
    from app.items.consent import default_confirmation

    return default_confirmation(key, lang, config)


def condition_text(survey, cond):
    from app import flow

    return flow.condition_text(survey, cond or {})


def condition_label(survey, rid, picked):
    from app import flow

    node, _ = flow.find(flow.tree(survey), rid)
    if node is None:
        return rid
    by_id = {flow.node_id(c): c for c in node.get("children", [])}
    return f"{node.get('name')} ({node.get('code')}): " + ", ".join(
        flow.child_label(survey, by_id[c]) for c in picked if c in by_id)


def _readable(value):
    """A stored answer part as text: lists joined, mappings as "key: value" (not the Python form)."""
    if isinstance(value, dict):
        return " · ".join(f"{k}: {_readable(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return ", ".join(_readable(v) for v in value)
    return "" if value is None else str(value)


def preview_answer(item, answer, lang):
    """One answer of a test run as the summary under the end page shows it: codes of fixed answers with their
    wording, a typed text in quotes ("4 (Ich beschreibe mich selbst: „25“)"), everything else readable instead of
    the stored structure (UI audit 2026-10-12, U28)."""
    from app import flow
    from app.items.base import plain

    if answer is None or answer in ("", [], {}):
        return "—"
    labels = {code: plain(label) for code, label in flow.answer_codes(item, lang)}
    if not labels:
        return _readable(answer)
    texts = {}
    if isinstance(answer, dict) and "v" in answer and set(answer) <= {"v", "t", "h"}:
        texts, answer = {str(k): v for k, v in (answer.get("t") or {}).items()}, answer["v"]
    opening, closing = ("„", "“") if (lang or "de") == "de" else ("“", "”")

    def one(code):
        code = str(code)
        label, text = labels.get(code), texts.get(code)
        typed = f"{opening}{text}{closing}" if text not in (None, "") else ""
        inner = f"{label}: {typed}" if label and typed else label or typed
        return f"{code} ({inner})" if inner else code

    codes = answer if isinstance(answer, (list, tuple)) else [answer]
    return ", ".join(one(c) for c in codes) if codes else "—"


def rating_styles():
    """The styles of a rating (items/rating.py STYLES) in the language of the page."""
    from app.items.rating import STYLES
    from app.lang import english

    english_names = {"slider": "Slider", "smileys": "Smileys", "stars": "Stars", "numbers": "Row of numbers"}
    return {key: english_names.get(key, label) for key, label in STYLES.items()} if english() else STYLES


def kind_validations():
    """The input checks of a text field (items/text.py VALIDATIONS) in the language of the page."""
    from app.items.text import VALIDATIONS
    from app.lang import english

    english_names = {"none": "none", "integer": "whole number", "decimal": "decimal number", "email": "email address",
                     "plz_de": "postcode (DE)", "regex": "own regular expression"}
    return {key: english_names.get(key, label) for key, label in VALIDATIONS.items()} if english() else VALIDATIONS


def fmt_num(n):
    """A number for a field of the element editor in the language of the page, as units.read_entry reads it back
    (2,5 in German, 2.5 in English, no exponent; Mathe-Audit 2026-10-06, Z-4)."""
    from app.units import page_lang, shown_plain

    if n is None or n == "":
        return ""
    try:
        return shown_plain(n, page_lang())
    except (TypeError, ValueError, ArithmeticError):
        return str(n)


def rich_filter(text, variables=None, legal=False):
    from app.items.base import rich

    return rich(text, variables, legal=legal)


# where a long German compound may break in a narrow column (the palette, 280 px): after these parts, if a word of at
# least four letters follows (UI/UX audit 2026-10-09, X25; W40: browsers often leave German unhyphenated)
_SOFT_AFTER = re.compile(r"(ungs|heits|keits|tions|schafts|umwelt|technik|bewusst)(?=\w{4})", re.IGNORECASE)


def soft_hyphens(text):
    """`text` with soft hyphens (U+00AD) inside long compounds: Zuordnungs-aufgabe, Belohnungs-aufschub,
    Umwelt-bewusst-sein. Only words of 13 letters and more; the text reads and copies as before."""
    return re.sub(r"\w{13,}", lambda m: _SOFT_AFTER.sub(lambda p: p.group(1) + "\u00ad", m.group(0)), str(text or ""))


def inline_filter(text, variables=None):
    """Question texts: **bold**, *italic*, `code`, ~sub~, ^sup^ and a few tags, placeholders marked as in fill."""
    from app.items.base import inline_rich

    return inline_rich(text, variables, mark_missing=True)


def hl_colors():
    """The colours of a highlight category (items/highlight.py COLORS): {key: (name, css)}, names in the language
    of the page."""
    from app.items.highlight import COLORS
    from app.lang import english

    english_names = {"yellow": "Yellow", "green": "Green", "red": "Red", "blue": "Blue", "grey": "Grey", "violet": "Violet"}
    if not english():
        return COLORS
    return {key: (english_names.get(key, name), css) for key, (name, css) in COLORS.items()}


def format_hint():
    """The formatting a text field takes (items/base.py FORMAT_HINT), in the language of the page."""
    from app.items.base import FORMAT_HINT

    return de_en(FORMAT_HINT, "**bold**, *italic*, `code`, H~2~O subscript, x^2^ superscript; also <u>, <small>, <sub>, "
                              "<sup>, <br>")


def fill_filter(text, variables=None):
    return fill(text, variables, mark_missing=True)


def readable_placeholders(text):
    """A text with its placeholders shown readably where no value can go in (headings of the results, the jump
    list of the preview): „Wie erleben Sie [verkehrsmittel]?“ instead of the raw {{verkehrsmittel}} (UI/UX audit
    2026-10-05, V12)."""
    from app.items.base import PLACEHOLDER

    return PLACEHOLDER.sub(lambda m: f"[{m.group(1)}]", text or "")


def column_head(label, passes=False):
    """The label of one column in the heads of the results (distributions, group comparisons): placeholders shown
    readably, and in a loop only the pass, „Durchgang 1: dem Auto“, as the stacked bars show it (UI/UX audit
    2026-10-07, W60)."""
    label = label or ""
    if passes and label.endswith("]") and " [" in label:
        return label.rsplit(" [", 1)[1][:-1]
    return readable_placeholders(label)


# --- the survey's members (surveys/_members.html and others) -------------------------------------------------------


def _roles():
    from app import access
    from app.models import SurveyMember

    return {"role_names": SurveyMember.roles(), "role_names_for": SurveyMember.roles_for,
            # whether the current person may take the questionnaire out (survey file; AUTHZ-05)
            "may_copy_out": lambda survey: access.may_copy_out(current_user, survey)}


# --- interviews and their coding -----------------------------------------------------------------------------------


def part_label(p):
    """Where an uploaded part comes from and, if it holds one voice, whose: "Zoom, lokale Aufzeichnung · nur I"."""
    from app.interview import audio as interview_audio

    return " · ".join(t for t in (interview_audio.label(p.get("origin"), interview_audio.ORIGINS), interview_audio.label(p.get("speaker"), interview_audio.SPEAKERS) if p.get("speaker") else "") if t)


def skip_note(p):
    """The note in the draft and in the list for a part the transcription leaves out."""
    from app.interview import audio as interview_audio

    why = interview_audio.skipped(p)
    if why == "copy":
        return de_en("Teil {n} ist eine abgebrochene oder doppelte Kopie von Teil {m} und wird nicht transkribiert.",
                     "Part {n} is a broken-off or repeated copy of part {m} and is not transcribed.",
                     n=p.get("part"), m=p.get("copy_of"))
    if why == "incomplete":
        return de_en("Teil {n} ist nicht vollständig hochgeladen und wird nicht transkribiert. Dieselbe Datei noch einmal hochladen: Das Hochladen geht dann dort weiter, wo es abgebrochen ist.",
                     "Part {n} has not been uploaded in full and is not transcribed. Upload the same file again: the upload then continues where it broke off.",
                     n=p.get("part"))
    return ""


def _interviewer_helpers():
    from app import interviewer

    return {"interviews_url": interviewer.list_url, "interviewer_of": interviewer.actor,
            "interviewer_batch": interviewer.batch_token}


def _coding_helpers():
    from app.transcript_coding import base as transcript_coding

    return {"coding_projects_of_interviewer": transcript_coding.interviewer_projects}


def _ai_chat_helpers():
    from app import ai_chat

    return {"ai_chat_access": ai_chat.access_info}


GLOBALS = (csp_nonce, new_id, edit_history, consent_confirmations, consent_labels, consent_default, condition_text,
           condition_label, preview_answer, rating_styles, kind_validations, fmt_num, hl_colors, format_hint,
           part_label, skip_note)
FILTERS = {"rich": rich_filter, "soft_hyphens": soft_hyphens, "inline": inline_filter, "fill": fill_filter,
           "readable_placeholders": readable_placeholders, "column_head": column_head}
CONTEXT = (_undo_helpers, _roles, _interviewer_helpers, _coding_helpers, _ai_chat_helpers)


def install(app):
    for function in GLOBALS:
        app.add_template_global(function)
    for name, function in FILTERS.items():
        app.add_template_filter(function, name)
    for function in CONTEXT:
        app.context_processor(function)
