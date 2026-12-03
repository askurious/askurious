"""Lernhilfen: reasons at the decisions of a study and reading aids at the statistics, for researchers new to
empirical work (concept "Askurious für Studierende und Berufseinsteiger", package B).

A switch on the page "Anzeige und Sprache" (User.learning_aids) shows or hides them; new accounts start with it on, accounts that
existed before with it off (migration 0004). Each text is short (two sentences at most), says what speaks for and
against the options, and names its sources, in full as everywhere in Askurious (templates/_sources.html). The
glossary page (/learn/glossary) lists the reading aids with an example each.

REASONS: decisions in the editor and the settings, rendered by `why(key)` in templates/_learn.html.
TERMS: statistics in tables and texts, rendered by `term(key)`: the symbol with a link to its entry in the glossary.
Sources are named as (module, constant) and read when shown, so this module imports none of the statistics modules.
"""
import importlib

from flask_login import current_user

from app.lang import de_en, english
from app.learning_texts import (  # noqa: F401 (other modules and the templates read them here)
    ANDERSON_GERBING,
    AUSPURG_HINZ,
    BAKER_2013,
    BARCHARD_PACE,
    BIERNACKI_WALDORF,
    BRAZELL,
    COUPER_2004,
    COUPER_2013,
    DDI_CV,
    DDI_L4,
    DELACRE,
    DFG_KODEX,
    DILLMAN,
    DOERING,
    FIORELLA_MAYER_2016,
    FUNKE,
    GALESIC,
    GLASER_STRAUSS,
    HAAIJER,
    HAYES_2022,
    HOEKSTRA,
    KEUSCH,
    KROSNICK_PRESSER,
    LENZNER_HOEHNE,
    LIU_CERNAT,
    LOHR,
    MAVLETOVA,
    NOSEK_2018,
    PATTON,
    REASON_PLACES,
    REASONS,
    REASONS_EN,
    REVILLA,
    REVILLA_COUPER,
    REVILLA_VOICE,
    RFC_3161,
    SCHNEIDER_2018,
    SECTIONS,
    SECTIONS_EN,
    SEM_SECTION,
    SIMMONS_2011,
    STGB_201,
    TERMS,
    TERMS_EN,
    VILLAR,
)


def _interviewer():
    """For a request of an interviewer link without an account: whether the link shows the learning aids ("Lernhilfen
    zeigen", InterviewerAccess.show_learning, set by app/interviewer.current); None for every other request."""
    from flask import g, has_request_context

    if not has_request_context() or getattr(current_user, "is_authenticated", False):
        return None
    return g.get("interviewer_learning")


def on(user=None):
    """Are the learning aids shown to this person (the current one by default)? An interviewer link without an account
    shows them when it has "Lernhilfen zeigen" (Ralf 2026-10-29)."""
    if user is None and _interviewer() is not None:
        return _interviewer()
    user = user if user is not None else current_user
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "learning_aids", False))


def _source(ref):
    if isinstance(ref, tuple):
        return getattr(importlib.import_module(ref[0]), ref[1])
    return ref


def reason(key):
    """A fold "Warum?" in the language of the page (title and text; the sources stay as they are)."""
    title, text, refs = REASONS[key]
    if english():
        title, text = REASONS_EN[key]
    return {"key": key, "title": title, "text": text, "sources": [_source(r) for r in refs]}


# folds "Warum?" that only explain the basics to beginners: shown only with the learning aids on. Every other fold
# weighs a methodological choice right at the decision and is shown to everybody (UI/UX audit 2026-10-05, V28)
BEGINNER_REASONS = {"answer_mode", "scale_points", "missing_option", "randomize"}


# folds that would repeat under every group comparison of a page: only the first one is drawn (per request)
ONCE_REASONS = {"which_test", "sem_drop"}


def may_hide():
    """"Nicht mehr zeigen" is kept at the account: offered only to a signed-in person, not to an interviewer link."""
    return bool(getattr(current_user, "is_authenticated", False))


def show_reason(key):
    """Is the fold "Warum?" of this decision shown to the current person (and not shown on this page yet)?"""
    if _interviewer() is False:  # an interviewer link without "Lernhilfen zeigen": none at all
        return False
    if key in BEGINNER_REASONS and not on():
        return False
    if key in (getattr(current_user, "learning_hidden", None) or []):
        return False  # "Nicht mehr zeigen" (E7)
    if key in ONCE_REASONS:
        from flask import g

        seen = g.setdefault("learning_reasons_shown", set())
        if key in seen:
            return False
        seen.add(key)
    return True


# terms everybody meets on every page: their "?" only once per page (UI/UX audit 2026-10-05, V27)
SIMPLE_TERMS = {"n", "m", "sd", "md"}


def show_term(key):
    """Should this "?" be drawn? A simple term only at its first place on the page (per request)."""
    from flask import g

    if key not in SIMPLE_TERMS:
        return True
    seen = g.setdefault("learning_terms_shown", set())
    if key in seen:
        return False
    seen.add(key)
    return True


def term(key):
    """A reading aid in the language of the page (symbol, name, meaning, example; the sources stay as they are)."""
    symbol, name, text, example, refs = TERMS[key]
    if english():
        symbol, name, text, example = TERMS_EN[key]
    return {"key": key, "symbol": symbol, "name": name, "text": text, "example": example,
            "sources": [_source(r) for r in refs]}


def glossary():
    """[(section, note, [term, …])] in the order of SECTIONS, each section alphabetical by name."""
    sections = [SECTIONS_EN[i] + (keys,) if english() else (title, note, keys)
                for i, (title, note, keys) in enumerate(SECTIONS)]
    return [(title, note, sorted((term(k) for k in keys), key=lambda t: t["name"].lower()))
            for title, note, keys in sections]


# folds of an experimental feature (app/experimental.py): on the glossary page only for whom it is on
REASON_FEATURES = {"ai_chat": "ai_chat"}  # the participant screen is regular since 2026-10-22, Interviews kodieren since 2026-11-18

# the groups of the section "Entscheidungen" of the glossary page, named like the groups of the tabs (_tabs.html;
# concept "Lernhilfen: fünfte Runde", H3); a fold belongs where its decision is taken. Not listed: "Planen".
PHASES = (("Planen", "Plan"), ("Erheben", "Collect"), ("Analyse", "Analysis"))
REASON_PHASES = {key: 1 for key in ("attention_check", "speeder", "reminders", "conference", "interview_screen",
                                    "paper_check", "ink_slides")}
REASON_PHASES.update({key: 2 for key in ("data_pool", "hb_or_logit", "hb_prior", "segments_k", "segments_covariates",
                                         "segments_describe", "which_test", "weighting_scope", "preregistration",
                                         "second_coding", "transcript_export", "transcript_check", "archive_where",
                                         "sem_two_steps", "sem_drop", "sem_versions", "category_rules", "anchor_choice",
                                         "mains_fixed", "position", "search_hits")})


def decisions():
    """Every fold "Warum?" with where it stands, alphabetical by title, for the glossary page."""
    from flask import has_request_context

    from app import experimental

    rows = []
    for key in REASONS:
        if key in REASON_FEATURES and has_request_context() and not experimental.enabled(REASON_FEATURES[key]):
            continue
        r = reason(key)
        r["place"] = REASON_PLACES[key][1 if english() else 0]
        r["phase"] = REASON_PHASES.get(key, 0)
        rows.append(r)
    return sorted(rows, key=lambda r: r["title"].lower().lstrip("„“\"'"))


def decision_groups():
    """[(name of the group, [fold, …])] for the section "Entscheidungen": Planen, Erheben, Analyse (H3)."""
    rows = decisions()
    return [(name[1 if english() else 0], [r for r in rows if r["phase"] == i]) for i, name in enumerate(PHASES)]


# --- the glossary page -------------------------------------------------------------------------------------------


# --- method checks before the start (package D) -------------------------------------------------------------------
PRETEST_MIN = 5  # test runs before the start: enough to see whether the questions are understood (Döring 2023)
LENGTH_MAX = 20  # minutes; above it fewer start and later answers get worse (Galesic & Bosnjak, 2009)


def method_checks(survey, tests, open_comments):
    """What good practice expects before the start, beside the pre-launch check (which only stops errors): a pretest
    with a few people and the comments read, an attention check in longer matrix questions. [(ok, text, hint,
    anchor or None, reason key)]; nothing stops the start."""
    from app import quality

    rows = sum(len(quality.rows_of(i)) for b in survey.blocks for i in b.items if i.type == "likert")
    # one line for the pretest, with how far it is (UI/UX audit 2026-10-07, W8; before: "Noch nicht getestet" too)
    checks = [(tests >= PRETEST_MIN and not open_comments,
               de_en("Pretest: {t} von {n} Testdurchläufen, {c} offene Kommentare",
                     "Pretest: {t} of {n} test runs, {c} open comments", t=tests, n=PRETEST_MIN, c=open_comments),
               de_en("Vorschau oder Pretest-Link unter „Testen“; Kommentare lesen", "preview or pretest link under "
                     "“Testing”; read the comments") if tests < PRETEST_MIN or open_comments else "", "#testing", None)]
    if rows >= 10:
        has_check = any(quality.checks_of(i) for b in survey.blocks for i in b.items)
        checks.append((has_check, de_en("Aufmerksamkeitsprüfung in den Likert-Fragen",
                                        "Attention check in the Likert questions"),
                       de_en("{n} Aussagen; eine Aussage kann eine vorgegebene Antwort verlangen",
                             "{n} statements; a statement can ask for a set answer", n=rows), None, "attention_check"))
    # choice tasks (Conjoint, MaxDiff) with a holdout task that tests the predictions (Orme 2009)
    for item in (i for b in survey.blocks for i in b.items if hasattr(i.kind, "holdout_count")):
        checks.append((item.kind.holdout_count(item) > 0,
                       de_en("Holdout-Aufgabe in „{code}“", "Holdout task in “{code}”", code=item.code),
                       de_en("eine feste Aufgabe, die nicht in die Schätzung eingeht",
                             "a fixed task that is left out of the estimation"), None, "holdout"))
    # concept "Lernhilfen: Erweiterungen und Verbesserungen", E5: required questions and length, only when they matter
    asked = [i for b in survey.blocks for i in b.items if i.kind.collects_answer and i.kind.has_answer_mode
             and i.type != "consent"]
    required = sum(i.required for i in asked)
    if len(asked) >= 4 and required * 2 > len(asked):
        checks.append((False, de_en("Höchstens die Hälfte der Fragen als Pflicht", "At most half of the questions required"),
                       de_en("{r} von {n} Fragen sind Pflicht; „Nachfragen“ markiert die Frage einmal und lässt dann weiter",
                             "{r} of {n} questions are required; “Request” marks the question once and then lets people go on",
                             r=required, n=len(asked)), None, "answer_mode"))
    # side-by-side matrices with more than three columns (concept side-by-side, E14): the more questions in one grid,
    # the more is skipped or clicked through
    for item in (i for b in survey.blocks for i in b.items if i.type == "side_by_side"):
        n = len(item.kind.columns(item))
        if n > 3:
            checks.append((False, de_en("Höchstens drei Spalten in „{code}“", "At most three columns in “{code}”", code=item.code),
                           de_en("{n} Spalten nebeneinander; eine Bedingung oder eine zweite Matrix halten sie kurz",
                                 "{n} columns side by side; a condition or a second grid keeps it short", n=n), None, "side_by_side"))
    # concept "Lernhilfen: vierte Runde", G6: a required voice message without typing as a way out
    for item in (i for b in survey.blocks for i in b.items if i.type == "voice"):
        if item.required and not item.kind.text_fallback(item):
            checks.append((False, de_en("Sprachnachricht „{code}“ nicht als Pflicht", "Voice message “{code}” not required",
                                        code=item.code),
                           de_en("Pflicht und ohne Tippen als Ausweg; viele mögen nicht laut sprechen",
                                 "required and without typing as a way out; many do not like to speak aloud"),
                           None, "voice"))
    # what is set on later pages but fixed at the start, because the consent names it (UI/UX audit 2026-10-16, 3): the
    # data quality options of "Qualitätssicherung" and the return links of a panel
    from flask import has_request_context, url_for

    from app.panel import entry as panel

    def link(endpoint, anchor):  # a link on the page; without a request (tests, scripts) none
        return url_for(endpoint, survey_id=survey.id, _anchor=anchor) if has_request_context() else None

    quality_on = (survey.paradata or survey.page_timing or survey.focus_paste or survey.ai_bait
                  or (survey.tempo_hint or "off") != "off")
    checks.append((quality_on, de_en("Datenqualität vor dem Start eingestellt", "Data quality set before the start"),
                   de_en("Paradaten, Zeit je Seite, Tempo-Hinweis, Köder für KI-Agenten; nach dem Start nicht mehr änderbar",
                         "paradata, time per page, tempo note, bait for AI agents; cannot be changed after the start")
                   if not quality_on else "", link("surveys.quality", "prevent"), None))
    cfg = panel.config(survey)
    if cfg["params"]:
        returns = any((url or "").strip() for url in cfg["redirects"].values())
        checks.append((returns, de_en("Abschlusslinks für das Panel", "Return links for the panel"),
                       de_en("Kennungen werden übernommen, aber niemand wird am Ende zurückgeleitet",
                             "identifiers are kept, but nobody is sent back at the end") if not returns else "",
                       link("surveys.field", "panel"), None))
    from app import duration

    minutes = duration.minutes(duration.estimate(survey)["typical"])
    if minutes > LENGTH_MAX:
        checks.append((False, de_en("Dauer bis {m} Minuten", "Duration up to {m} minutes", m=LENGTH_MAX),
                       de_en("geschätzt etwa {n} Minuten", "estimated about {n} minutes", n=minutes), None, "length"))
    return checks


def hide(user, key):
    """A fold "Warum?" no longer appears for the person. The caller commits."""
    hidden = list(user.learning_hidden or [])
    if key not in hidden:
        user.learning_hidden = hidden + [key]


def unhide(user, key):
    """One fold "Warum?" appears again. The caller commits."""
    hidden = [k for k in (user.learning_hidden or []) if k != key]
    user.learning_hidden = hidden or None


def show_all(user):
    """Every fold "Warum?" appears again. The caller commits."""
    user.learning_hidden = None
