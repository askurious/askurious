"""The handbook under /docs/ (Philipp, 2026-10-10): what Askurious is for, its pages and dialogs with the trade-offs
of their settings, and where AI is used; for researchers and students, in German and English, in the look of the
site and without an account. Reached by the book in the header (base.html).

The texts are Markdown files, one per page and language: app/data/handbook/<de|en>/<page>.md, rendered by
app/handbook_md.py; the screenshots are in static/handbook/<de|en>/ (tools/handbook_shots takes them again). A page missing in the language of the reader is shown
in the other one."""
import os
import re

from flask import current_app, g

from app import brand
from app.handbook_md import PAGES, slug
from app.lang import current, de_en

TITLES = {"index": ("Das Konzept", "The concept"), "guides": ("Anleitungen", "Guides"),
          "build": ("Eine Befragung aufbauen", "Building a survey"), "field": ("Feldphase", "Fieldwork"),
          "analysis": ("Auswerten", "Analysis"), "kinds": ("Weitere Befragungsarten", "Other kinds of survey"),
          "more": ("Weitere Seiten", "Other pages"), "ai": ("KI in Askurious", "AI in Askurious"),
          "metadata": ("Metadaten, Archivierung und Veröffentlichung", "Metadata, archiving and publication"),
          "dialogs": ("Seiten und Dialoge", "Pages and dialogs"),
          "api": ("Programmzugänge (Schnittstelle)", "Program access (interface)")}
API_REFERENCE = "{api:reference}"  # the line of api.md that becomes the reference of every request
# the pages that were "Seiten und Dialoge" until 2026-10-22, in their order (the overview /docs/dialogs lists them)
DIALOG_PAGES = ("build", "field", "analysis", "kinds", "more")
_cache = {}
_anchor_cache = {}

# "Hilfe zu dieser Seite" in the menu "Hilfe und Werkzeuge" (UI/UX audit 2026-10-16, 17 and 156): the section of
# the handbook for the tab that is open (help_url finds the page that has the heading, page_of), as (German anchor, English anchor). TAB_ANCHORS per kind of survey
# and key of active_tab (surveys/_tabs.html), PAGE_ANCHORS per blueprint for the pages outside a survey. A test
# (tests/platform/test_handbook.py) asks for every tab of surveys/_tabs.html an anchor in both languages: a PR that
# changes the tabs or the build of a page changes the handbook with it (CLAUDE.md).
TAB_ANCHORS = {
    "survey": {"settings": ("4-einstellungen", "4-settings"), "plan": ("5-studienplan", "5-research-plan"),
               "editor": ("6-fragebogen-editor", "6-questionnaire-editor"), "flow": ("7-ablauf", "7-flow"),
               "quotas": ("8-quoten", "8-quotas"), "translation": ("9-übersetzung", "9-translation"),
               "schedule": ("zeitplan-einer-tagebuchstudie", "schedule-of-a-diary-survey"),
               "field": ("11-datenerhebung", "11-data-collection"),
               "quality": ("12-qualitätssicherung", "12-quality-assurance"), "results": ("13-ergebnisse", "13-results"),
               "boards": ("14-dashboards", "14-dashboards"), "data": ("15-export-und-offene-daten", "15-export-and-open-data"),
               # a page below "Ergebnisse" with a section of its own (surveys/analysis.html, help_key)
               "conjoint_analysis": ("conjoint-auswertung", "conjoint-analysis"),
               "sem_analysis": ("modelle-auf-eigenen-seiten", "models-on-pages-of-their-own"),
               "panel_analysis": ("modelle-auf-eigenen-seiten", "models-on-pages-of-their-own"),
               "vignette_analysis": ("modelle-auf-eigenen-seiten", "models-on-pages-of-their-own"),
               "prca_analysis": ("penalty-reward-kontrastanalyse", "penalty-reward-contrast-analysis")},
    # one section per tab for the live poll and the interview guide too (concept "Befragungstypen im Vergleich"
    # 2026-10-17, T15)
    "live": {"settings": ("einstellungen-einer-live-abstimmung", "settings-of-a-live-poll"),
             "editor": ("folien", "slides"), "present": ("präsentieren", "present"),
             "results": ("ergebnisse-einer-live-abstimmung", "results-of-a-live-poll"),
             "data": ("export-einer-live-abstimmung", "export-of-a-live-poll")},
    "interview": {"settings": ("einstellungen-eines-interviewleitfadens", "settings-of-an-interview-guide"),
                  "editor": ("leitfaden", "guide"), "interviews": ("interviews", "interviews"),
                  "analysis": ("ergebnisse-eines-interviewleitfadens", "results-of-an-interview-guide"),
                  "data": ("export-eines-interviewleitfadens", "export-of-an-interview-guide")},
}
# a diary survey has the tabs of a questionnaire; its "Datenerhebung" (joining, participants) has a section of its own
TAB_ANCHORS["diary"] = {**TAB_ANCHORS["survey"],
                        "field": ("beitreten-und-teilnehmende-einer-tagebuchstudie", "joining-and-participants-of-a-diary-survey")}
PAGE_ANCHORS = {"dashboard": ("1-meine-befragungen", "1-my-surveys"), "wizard": ("2-eine-befragung-anlegen", "2-creating-a-survey"),
                "constructs": ("konstrukte", "constructs"), "groups": ("gruppen", "groups"), "designs": ("designs", "designs"),
                "samplesize": ("stichprobengröße", "sample-size"), "accounts": ("konto", "account"), "ai_access": ("konto", "account"),
                "element_types": ("elementtypen", "element-types"), "learning": ("21-lernhilfen", "21-learning-aids"),
                "transcript_coding": ("interviews-kodieren", "coding-interviews"),
                # the pages of the account beyond its four (sign-in, second factor, set-up) and of its connections
                "passkeys": ("konto", "account"), "twofactor": ("konto", "account"), "account_setup": ("konto", "account"),
                "api_tokens": ("1-token-anlegen", "1-creating-a-token"), "webhooks": ("6-webhooks", "6-webhooks"),
                "coscine": ("5-archivieren-und-veröffentlichen", "5-archiving-and-publishing"),
                # the management of an organisation and the platform's Administration, each a section of its own
                "org": ("verwaltung", "management"), "admin": ("administration", "administration"),
                "ainstein": ("wo-ki-eingesetzt-wird", "where-ai-is-used")}


def survey_kind(survey):
    return ("live" if survey.live is not None else "interview" if survey.interview is not None
            else "diary" if survey.sampling is not None else "survey")


def note_tab(survey, tab):
    """Called by surveys/_tabs.html: remembers the open tab (and the survey) for the header, which base.html draws
    after the page."""
    g.help_tab = (survey_kind(survey), tab)
    g.find_survey = survey.id  # the survey of the page for the function search (app/find.py, base.html)
    return ""


def anchors(lang):
    """{heading id: page} over all pages in one language, the {kind:…} marks taken off as on the page; worked out
    again only when a page changed (base.html asks on every page, help_url)."""
    texts = tuple(_source(name, lang) for name in PAGES)
    key = (lang, tuple(id(text) for text in texts))  # _source hands out the same string while its file is unchanged
    hit = _anchor_cache.get(lang)
    if hit is not None and hit[0] == key:
        return hit[1]
    out = {}
    for name in PAGES:
        for line in _source(name, lang).splitlines():
            if re.match(r"^#{1,4}\s", line):
                out.setdefault(slug(_KIND_MARK.sub("", line).lstrip("#").strip()), name)
    _anchor_cache[lang] = (key, out)
    return out


def page_of(anchor, lang=None):
    """The page that has the heading `anchor` in the reader's language (or `lang`), or None."""
    return anchors(lang or current()).get(anchor)


def _source(name, lang):
    path = os.path.join(current_app.root_path, "data", "handbook", lang, name + ".md")
    if not os.path.exists(path):  # storage: local (the handbook of the code)
        other = "en" if lang == "de" else "de"
        path = os.path.join(current_app.root_path, "data", "handbook", other, name + ".md")
    stamp = os.stat(path).st_mtime_ns  # storage: local (the handbook of the code)
    hit = _cache.get(path)
    if hit is None or hit[0] != stamp:  # rendered again only when the file changed
        with open(path, encoding="utf-8") as f:  # storage: local (the handbook of the code)
            _cache[path] = hit = (stamp, f.read())
    if API_REFERENCE in hit[1]:  # the reference of the interface, made from its registry (app/api_spec.py)
        from app import api_spec

        return hit[1].replace(API_REFERENCE, api_spec.reference(lang))
    return hit[1]


def text(name, lang):
    """The Markdown of a handbook page as its reader gets it (the brand, the parts of the survey types they see),
    for the MCP resources (app/agent_resources.py)."""
    return _branded(_for_kinds(_source(name, lang)))


def _branded(source):
    """The page's heading with the brand of the domain ("POLLtergeist: das Konzept"), as on every other page; the
    text keeps the name of the software, Askurious (UI audit 2026-10-12, U50; decision of Ralf)."""
    head, sep, rest = source.partition("\n")
    return brand.apply(head) + sep + rest if head.startswith("# ") else source


_KIND_MARK = re.compile(r"\s*\{kind:(\w+)\}\s*$")


def _for_kinds(source):
    """The text without the parts about survey types that are "off" for the signed-in reader (app/kind_access.py): a
    line ending in {kind:live} (a table row) goes alone, a heading with it goes with its section. The marks never
    show; readers without an account see everything."""
    from flask_login import current_user

    from app import kind_access

    seen = (set(kind_access.visible_kinds(current_user)) if getattr(current_user, "is_authenticated", False)
            else set(kind_access.KINDS))
    out, skip_level = [], None
    for line in source.splitlines():
        level = len(line) - len(line.lstrip("#")) if line.startswith("#") else None
        if skip_level is not None:
            if level is None or level > skip_level:
                continue
            skip_level = None
        mark = _KIND_MARK.search(line)
        if mark:
            if mark.group(1) not in seen:
                if level is not None:
                    skip_level = level
                continue
            line = line[:mark.start()]
        out.append(line)
    return "\n".join(out)


# --- full-text search (Philipp 2026-11-13) ------------------------------------------------------------------------------

SEARCH_LIMIT = 50  # sections shown at most
SNIPPET = 90  # characters around the first match on each side
_MD_NOISE = (
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),  # pictures
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),  # links keep their text
    (re.compile(r"[*_`|>]+"), " "),  # emphasis, code, table bars, quotes
    (re.compile(r"^\s*[-+]\s+", re.M), ""),  # list marks
    (re.compile(r"\s+"), " "),
)


def _plain(md):
    for pattern, repl in _MD_NOISE:
        md = pattern.sub(repl, md)
    return md.strip()


def sections(lang):
    """[(page, heading id or None for the page's top, heading, plain text)] of every page in `lang`, as the reader
    sees it (the {kind:…} parts for their survey types only)."""
    out = []
    for name in PAGES:
        heading, hid, lines = None, None, []

        def close():
            text = _plain("\n".join(lines))
            if heading is not None or text:
                out.append((name, hid, _plain(heading or ""), text))

        for line in _for_kinds(_source(name, lang)).splitlines():
            if re.match(r"^#{1,4}\s", line):
                close()
                level = len(line) - len(line.lstrip("#"))
                heading = line.lstrip("#").strip()
                hid, lines = (None if level == 1 else slug(heading)), []
            else:
                lines.append(line)
        close()
    return out


def search(query, lang=None):
    """The sections that hold every word of `query` (case ignored), those with the words in the heading first:
    [{"page", "anchor", "heading", "title", "snippet" (HTML with <mark>)}]."""
    from markupsafe import Markup, escape

    words = [w for w in query.lower().split() if w][:10]
    if not words:
        return []
    hits = []
    for name, hid, heading, text in sections(lang or current()):
        low_head, low_text = heading.lower(), text.lower()
        if not all(w in low_head or w in low_text for w in words):
            continue
        score = sum(3 * low_head.count(w) + low_text.count(w) for w in words)
        first = min((low_text.find(w) for w in words if w in low_text), default=0)
        start, end = max(first - SNIPPET, 0), min(first + SNIPPET, len(text))
        cut = ("… " if start else "") + text[start:end] + (" …" if end < len(text) else "")
        marked = re.sub("(" + "|".join(re.escape(str(escape(w))) for w in words) + ")", r"<mark>\1</mark>",
                        str(escape(cut)), flags=re.I)
        hits.append((-score, len(hits), {"page": name, "anchor": hid, "heading": brand.apply(heading),
                                        "title": brand.apply(de_en(*TITLES[name])), "snippet": Markup(marked)}))
    return [h for _, _, h in sorted(hits, key=lambda x: x[:2])][:SEARCH_LIMIT]
