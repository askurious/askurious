"""The function search in the header (Funktionssuche 2026-12-07; Ralf: all decisions as recommended): Ctrl+K / ⌘ K or
the button "Suchen" opens a dialog that finds pages, tabs, settings blocks and elements, and, as a second part
(E2 option B), the surveys the person may open, the constructs of the Konstrukte page and the questions of the open
survey.

What this module gives the page (app/find_page.py, app/static/find.js):
- functions(user, survey): the functions this person may use, filtered here by their rights (E6): Administration only
  for site admins, an organisation's management only for its admins, experimental features only where they are on,
  the tabs, blocks and elements of `survey` only by its kind and the person's role in it (E4).
- surveys(user) and questions(user, survey): what a person wrote, only what they may open and never counted.
- construct_entries(user): the constructs the Konstrukte page lists to this person, by the same rule, never counted.
- pick(user, key): counts a picked function for the person's organisation (E9, E10): only the key and a number, no
  person and no time. A key of a survey or a question is no function and is refused.
- top(user, entries): "Häufig gewählt", the most picked of the given entries, or the fixed start list while the
  organisation has picked fewer than START_AFTER times (E11).

The words come from app/find_catalog.py; the matching happens in the browser (E7)."""
from inspect import getattr_static

from flask import url_for
from sqlalchemy.exc import IntegrityError

from app import (
    access,
    ai_access,
    auth,
    constructs,
    experimental,
    find_catalog,
    groups,
    items,
    kind_access,
    linked,
    my_surveys,
    orgs,
)
from app.extensions import db
from app.items.base import plain
from app.lang import current, de_en
from app.models import Block, Construct, FindCount, Item, SurveyMember
from app.settings_page import GROUPS_DE

START_AFTER = 20  # picks of an organisation before "Häufig gewählt" replaces the start list (E11)
TOP = 8
MAX_SURVEYS = 500  # the person's surveys sent at most, the last changed first (a payload that stays small)
MAX_QUESTIONS = 3000  # the questions of one survey sent at most
MAX_CONSTRUCTS = 1500  # the constructs sent at most
MAX_WORDING = 80  # the texts of a construct's items sent at most, each cut to 200 characters
GROUPS = ("page", "tab", "block", "element", "survey", "construct", "question")  # the order of the result groups (E8)

# who sees a page of find_catalog.PAGES (its "rule")
RULES = {
    "admin": lambda user: bool(getattr(user, "is_admin", False)),
    "org": lambda user: bool(orgs.administered(user)),
    "create": auth.may_create_surveys,
    "groups": groups.in_nav,
    "kind_survey": lambda user: kind_access.sees(user, "survey"),
    "ainstein": lambda user: experimental.enabled("ainstein", user=user) and ai_access.ai_on(user),
}
# where a page is reached from, the muted second line of a result (E8)
_ACCOUNT = ("accounts", "connections", "appearance", "ai_access", "passkeys", "twofactor", "account_setup",
            "api_tokens", "webhooks", "designs", "groups")
_HELP = ("element_types", "learning", "handbook", "samplesize")
TAB_ICONS = {"settings": "settings", "plan": "target", "editor": "edit", "flow": "block-down", "quotas": "filter",
             "schedule": "clock", "translation": "flag", "field": "play", "quality": "check", "results": "chart",
             "boards": "grid", "data": "download", "present": "play", "interviews": "interview", "analysis": "chart"}
KIND_ICONS = {"survey": "edit", "live": "play", "interview": "interview", "diary": "clock"}


def _lang_pair(entry):
    """(title, words) in the language of the page and (title words) in the other one, the fallback (E7)."""
    lang, other = ("en", "de") if current() == "en" else ("de", "en")
    return entry[lang], entry["syn_" + lang], (entry[other] + " " + entry["syn_" + other]).strip()


def _row(key, group, entry, url, icon, where, title=None):
    t, s, o = _lang_pair(entry)
    return {"k": key, "g": group, "t": title or t, "s": s, "o": o, "u": url, "i": icon, "w": where}


def _page_where(key):
    if key in _ACCOUNT:
        return de_en("Menü am Namen", "Menu at your name")
    if key in _HELP:
        return de_en("Hilfe und Werkzeuge", "Help and tools")
    if key.startswith("admin"):
        return de_en("Administration", "Administration")
    if key == "org":
        return de_en("Organisationsverwaltung", "Organisation management")
    return de_en("Kopfzeile", "Header")


def _pages(user):
    out = []
    for key, entry in find_catalog.PAGES.items():
        if entry["endpoint"] is None or (entry.get("rule") and not RULES[entry["rule"]](user)):
            continue
        if key == "org":  # one entry per organisation the person manages
            out += [_row("page:org", "page", entry, url_for(entry["endpoint"], org_id=o.id), entry["icon"],
                         _page_where(key), title=f'{_lang_pair(entry)[0]}: {o.name}') for o in orgs.administered(user)]
            continue
        out.append(_row("page:" + key, "page", entry, url_for(entry["endpoint"]), entry["icon"], _page_where(key)))
    return out


def tab_urls(survey):
    """{tab key: address} of the tabs `survey` shows (surveys/_tabs.html), by its kind."""
    if survey.kind == "live":
        return {"settings": url_for("live.settings", code=survey.code), "editor": url_for("live.manage", code=survey.code),
                "present": url_for("live.present", code=survey.code),
                "results": url_for("surveys.results", survey_id=survey.id),
                "data": url_for("surveys.data", survey_id=survey.id)}
    if survey.kind == "interview":
        return {"settings": url_for("interview.settings", code=survey.code),
                "editor": url_for("interview.guide", code=survey.code),
                "interviews": url_for("interview_data.index", code=survey.code),
                "analysis": url_for("interview_results.page", code=survey.code),
                "data": url_for("interview.export", code=survey.code)}
    sid = survey.id
    out = {"settings": url_for("surveys.detail", survey_id=sid), "plan": url_for("study_plan.page", survey_id=sid),
           "editor": url_for("editor.index", survey_id=sid), "flow": url_for("flow_page.index", survey_id=sid)}
    if survey.sampling is not None:
        out["schedule"] = url_for("diary.schedule", survey_id=sid)
    if len(survey.languages or []) > 1:
        out["translation"] = url_for("translations.index", survey_id=sid)
    out.update({"field": url_for("surveys.field", survey_id=sid), "quality": url_for("surveys.quality", survey_id=sid),
                "results": url_for("surveys.results", survey_id=sid), "boards": url_for("boards.index", survey_id=sid),
                "data": url_for("surveys.data", survey_id=sid)})
    return out


def tab_title(kind, key):
    """(German, English) title of a tab in this kind of survey."""
    entry = find_catalog.TABS[key]
    return find_catalog.TAB_KIND_TITLES.get((kind, key), (entry["de"], entry["en"]))


def _tabs(survey, urls):
    out = []
    for key, url in urls.items():
        entry = dict(find_catalog.TABS[key])
        entry["de"], entry["en"] = tab_title(survey.kind, key)
        out.append(_row("tab:" + key, "tab", entry, url, TAB_ICONS.get(key, "grid"), survey.title))
    return out


def blocks_of(kind):
    """{anchor: entry} of the settings page of this kind of survey, and the prefix of their keys."""
    if kind == "live":
        return find_catalog.BLOCKS_LIVE, "block:live:"
    if kind == "interview":
        return find_catalog.BLOCKS_INTERVIEW, "block:interview:"
    return {gid: find_catalog.BLOCKS[gid] for gid, _ in GROUPS_DE}, "block:"


def _blocks(survey, urls):
    found, prefix = blocks_of(survey.kind)
    where = de_en("Einstellungen", "Settings") + " · " + survey.title
    return [_row(prefix + gid, "block", entry, urls["settings"] + "#find=" + prefix + gid, "settings", where)
            for gid, entry in found.items()]


def _marks(survey, urls, role):
    out = []
    for key, entry in find_catalog.MARKS.items():
        if survey.kind not in entry["kinds"] or entry["tab"] not in urls or not _has(role, entry["need"]):
            continue
        where = de_en(*tab_title(survey.kind, entry["tab"])) + " · " + survey.title
        out.append(_row("mark:" + key, "element", entry, urls[entry["tab"]] + "#find=mark:" + key, entry["icon"], where))
    return out


def addable_types(user, survey):
    """The element types the palette of this survey offers to this person (as editor.base.palette_types, without
    the order by use): no guide question, experimental ones only where they are on, a type that needs another
    only beside it. The presets of the palette ("Bildauswahl") are found by their base type and its words."""
    present = {i.type for b in survey.blocks for i in b.items}
    out = []
    for t in items.all_types():
        if getattr(t, "interview_only", False):
            continue
        feature = getattr(t, "experimental", None)
        if feature and not experimental.enabled(feature, user=user, survey=survey):
            continue
        if getattr(t, "requires", None) and t.requires not in present:
            continue
        out.append(t)
    return out


def type_title(kind):
    """(German, English) title of an element type: its label (lang.Both), or a name the same in both languages."""
    label = getattr_static(kind, "label")
    return (label.de, label.en) if hasattr(label, "de") else (str(label), str(label))


def _type_words(kind):
    """The titles of an element type and its words (its few words and the keywords of its fact sheet), which are in
    the language of the page."""
    de, en = type_title(kind)
    words = " ".join(str(w) for w in (kind.short, kind.search_words, kind.key) if w)
    mine = "syn_en" if current() == "en" else "syn_de"
    return {"de": de, "en": en, "syn_de": "", "syn_en": "", mine: words}


def _types(user, survey, urls):
    where = de_en("Fragebogen · Element hinzufügen", "Questionnaire · Add element")
    return [_row("type:" + t.key, "element", _type_words(t), urls["editor"] + "#find=type:" + t.key,
                 t.key, where)
            for t in addable_types(user, survey)]


def _has(role, need):
    return role is not None and SurveyMember.LEVEL[role] >= SurveyMember.LEVEL[need]


def functions(user, survey=None):
    """The functions this person may use: the pages, and with an open survey its tabs, blocks and elements."""
    out = _pages(user)
    role = access.role(user, survey) if survey is not None else None
    if role is None:
        return out
    urls = tab_urls(survey)
    out += _tabs(survey, urls) + _blocks(survey, urls) + _marks(survey, urls, role)
    if survey.kind in ("survey", "diary") and _has(role, "editor"):
        out += _types(user, survey, urls)
    return out


def countable(key):
    """Whether `key` names a function the search counts: never a survey, a construct, a question or anything unknown
    (E2)."""
    group, _, name = (key or "").partition(":")
    if group == "page":
        return name in find_catalog.PAGES
    if group == "tab":
        return name in find_catalog.TABS
    if group == "block":
        kind, _, gid = name.partition(":")
        return (name in find_catalog.BLOCKS or (kind == "live" and gid in find_catalog.BLOCKS_LIVE)
                or (kind == "interview" and gid in find_catalog.BLOCKS_INTERVIEW))
    if group == "mark":
        return name in find_catalog.MARKS
    if group == "type":
        return name in items.REGISTRY
    return False


def _org(user):
    return orgs.home_id(user)


def _where_org(org_id):
    return FindCount.org_id.is_(None) if org_id is None else FindCount.org_id == org_id


def pick(user, key):
    """One more pick of `key` for the person's organisation, in one statement (E10); False for a key that is no
    function. The caller commits."""
    if not countable(key):
        return False
    org_id = _org(user)
    bump = db.update(FindCount).where(_where_org(org_id), FindCount.key == key).values(n=FindCount.n + 1)
    if db.session.execute(bump).rowcount:
        return True
    try:
        with db.session.begin_nested():
            db.session.add(FindCount(org_id=org_id, key=key, n=1))
    except IntegrityError:  # another request made the row a moment ago: count on it
        db.session.execute(bump)
    return True


def counts(user):
    """{key: picks} of the person's organisation (rows without organisation summed, should two have been made)."""
    rows = db.session.execute(db.select(FindCount.key, db.func.sum(FindCount.n)).where(_where_org(_org(user)))
                              .group_by(FindCount.key))
    return {key: int(n or 0) for key, n in rows}


def top(user, entries):
    """(keys for "Häufig gewählt", whether it is the start list) among `entries`, the functions this person sees."""
    seen = {e["k"] for e in entries}
    picked = counts(user)
    if sum(picked.values()) < START_AFTER:
        return [k for k in find_catalog.START if k in seen], True
    ranked = sorted((k for k in seen if picked.get(k)), key=lambda k: -picked[k])
    return ranked[:TOP], False


def survey_url(survey_id, kind, code, status):
    """Where a survey of the search opens: the tab its card on "Meine Befragungen" opens."""
    if kind == "live":
        return url_for("live.manage", code=code)
    if kind == "interview":
        return url_for("interview.guide", code=code)
    if status == "running":
        return url_for("surveys.field", survey_id=survey_id)
    if status == "closed":
        return url_for("surveys.results", survey_id=survey_id)
    return url_for("editor.index", survey_id=survey_id)


KIND_NAMES = {"survey": ("Fragebogen", "Questionnaire"), "live": ("Live-Abstimmung", "Live poll"),
              "interview": ("Interviewleitfaden", "Interview guide"), "diary": ("Tagebuchstudie", "Diary survey")}


def surveys(user):
    """The surveys this person may open (as "Meine Befragungen": own, shared, through a group; not archived, not
    taken out of the list), the last changed first: id, kind and title only. Never counted."""
    rows = db.session.execute(my_surveys.findable(user).limit(MAX_SURVEYS))
    out = []
    for rank, (sid, title, code, status, live, interview, diary) in enumerate(rows):
        kind = "live" if live else "interview" if interview else "diary" if diary else "survey"
        out.append({"k": f"survey:{sid}", "g": "survey", "t": title or "", "s": "", "o": "", "r": rank,
                    "u": survey_url(sid, kind, code, status), "i": KIND_ICONS[kind], "w": de_en(*KIND_NAMES[kind])})
    return out


def question_url(survey, item_id):
    page = {"live": "live.manage", "interview": "interview.guide"}.get(survey.kind)
    url = url_for(page, code=survey.code) if page else url_for("editor.index", survey_id=survey.id)
    return f"{url}#find=item:{item_id}"


def questions(user, survey):
    """The elements of `survey` with their question text (markup taken off) and variable name, in the order of the
    questionnaire, for whoever may open it; [] otherwise. Never counted."""
    if survey is None or access.role(user, survey) is None:
        return []
    lang = survey.default_language
    rows = db.session.execute(db.select(Item.id, Item.code, Item.type, Item.texts).join(Block, Block.id == Item.block_id)
                              .where(Block.survey_id == survey.id, Item.type != "page_break")
                              .order_by(Block.position, Item.position).limit(MAX_QUESTIONS))
    where = de_en(*tab_title(survey.kind, "editor")) + " · " + survey.title
    out = []
    for rank, (item_id, code, kind, texts) in enumerate(rows):
        text = plain(((texts or {}).get(lang) or {}).get("question") or "")
        text = " ".join(text.split())[:200]
        known = items.REGISTRY.get(kind)
        out.append({"k": f"item:{item_id}", "g": "question", "t": text or (known.label if known else code),
                    "s": code or "", "o": "", "r": rank, "u": question_url(survey, item_id),
                    "i": kind if known else "edit", "w": where})
    return out


def _wording(c):
    """The texts of the items of construct `c` (question, statements, options), each once; none for an instrument
    whose wording needs a permission (constructs.PERMISSION_REQUIRED): the search shows no more than its page."""
    if c.key in constructs.PERMISSION_REQUIRED:
        return []
    out = []
    for lt in ((c.spec or {}).get("texts") or {}).values():
        values = [lt.get("question", "")]
        for group in ("statements", "options", "pairs"):
            for v in (lt.get(group) or {}).values():
                values += v.values() if isinstance(v, dict) else [v]
        for v in values:
            text = " ".join(plain(str(v or "")).split())[:200]
            if text and text not in out:
                out.append(text)
    return out[:MAX_WORDING]


def construct_entries(user):
    """The constructs the Konstrukte page lists to `user` (constructs.visible and the linked elements of
    linked.palette), by name: name, short form, variable name, authors and year, and the wording of their items in
    "x". Never counted."""
    rows = list(db.session.scalars(constructs.visible(user).order_by(Construct.name).limit(MAX_CONSTRUCTS)))
    seen = {c.key for c in rows}
    rows += [c for c in linked.palette(user) if c.key not in seen]
    out = []
    for rank, c in enumerate(rows[:MAX_CONSTRUCTS]):
        code = (c.spec or {}).get("code", "")
        words = [constructs.shown_text(c, "short"), code, c.authors or "", str(c.year or "")]
        url = (url_for("constructs.linked", key=c.key) if constructs.is_linked_key(c.key)
               else url_for("constructs.detail", key=c.key))
        out.append({"k": f"construct:{c.key}", "g": "construct", "t": constructs.shown_text(c, "name"),
                    "s": " ".join(w for w in words if w), "o": "", "r": rank, "u": url, "i": "construct",
                    "w": " · ".join(w for w in (c.authors, str(c.year or "")) if w) or de_en("Konstrukte", "Constructs"),
                    "x": _wording(c)})
    return out
