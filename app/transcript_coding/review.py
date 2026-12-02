"""Interviews kodieren, stage 3: looking at the category system together and tidying it up (app/transcript_coding/base.py;
concept "Interviews kodieren", all as recommended, Ralf 2026-10-27).

Overviews, all over the interviews the actor sees in the analysis: the category system as a table (passages,
interviews, who coded, the mutual check) or as a map (a tree drawn as SVG, also to download), the passages of one
category, categories × interviews (also as CSV), the whole history.

"Unscharf": two categories whose borders blur, found three ways: passages coded with both (overlapping by at least
half of the shorter one), passages the mutual check put into the other one, and names alike. Each pair offers
"Stellen ansehen", "Abgrenzung schreiben" and "Zusammenführen"; "Passt so" hides it for the analysis
(CodingProject.settings["pairs_ok"], `set_pair_ok`), in the overview, the diagram and its downloads, until it is shown
again.

Merging takes effect at once (`merge`): the source category points to the target (merged_into), the target keeps the
source's name as a former name, and the codings keep the id they were made with, so that nothing in the interviews is
rewritten (transcript_coding.resolver). Everyone whose own passages are affected finds the change on top of the
category system (a fold, no banner) as information, with one button "Gesehen" for all ("seen", up to an entry of the
history). With "Kodierende entscheiden über Änderungen mit" (base.coders_decide) they answer each change instead:
"Passt" (for themselves), or "Meine Stellen herauslösen", which puts their own passages back into a category of their
own with the old name and leaves the others merged. The same two answers follow a rename ("Alten Namen behalten") and
the removal of a category with passages. Whoever merged, or the team, takes a merge back. Every change has a name and a
time, may have a reason and can be commented.

The mutual check ("gegenseitige Probe"): a coder gets passages others coded, without their category, and chooses one;
per category the share of the same choice is shown ("Probe"). The checks belong to the interview
(Response.interview["checks"]), like the codings. Which passages: "zufällig" (the default) from all interviews the
actor sees, or "nach Zuteilung" (Ralf 2026-11-05): the team gives a person interviews and category blocks (a main
category with everything below it), CodingProject.settings["check_plan"]; then only who has a row checks, only there,
interview by interview from the top of the text down, still choosing from all categories.

The coding guide (Kodierleitfaden, Word): research question, per category definition, delimitation, anchor example,
former names and number of passages (Kuckartz & Rädiker, 2022; Mayring, 2022)."""
import difflib
import io
import math
import random

from markupsafe import escape as _escape

from app.extensions import db
from app.lang import de_en, de_en_n
from app.models import CodingCategory, CodingEvent, utcnow
from app.transcript_coding.base import _add, _event, _key, interviews, live, numbers, resolver, tree
from app.transcript_coding.view import anchor_spots, clean_quote, codings, example_spots, has_transcript, placed


def escape(text):
    """Text for the drawing, in an element or in an attribute: also quotes are written as entities."""
    return str(_escape(text))


KUCKARTZ = ("Kuckartz, U., & Rädiker, S. (2022). Qualitative Inhaltsanalyse: Methoden, Praxis, Computerunterstützung "
            "(5. Aufl.). Beltz Juventa.")
MAYRING = "Mayring, P. (2022). Qualitative Inhaltsanalyse: Grundlagen und Techniken (13. Aufl.). Beltz."
OVERLAP = 0.5  # share of the shorter passage two codings have to share to count as the same passage
PROBE_LOW = 0.7  # below this share of agreement (with at least PROBE_MIN checks) a category counts as "unscharf"
PROBE_MIN = 3
CONTEXT = 220  # characters before and after a passage in the mutual check
ANSWERS = ("fits", "split_off", "comment", "undo")
ANSWERED = ("merged", "changed", "moved", "recoded", "removed")  # the changes whoever has passages in them sees


# --- what was coded --------------------------------------------------------------------------------------------------


def all_codings(project, who):
    """[(interview, coding with its category now as "cat" and the one it was made with as "orig")] over the interviews
    the actor sees; passages no longer to be placed are left out."""
    out = []
    for row in interviews(project, who):
        if not has_transcript(row):
            continue
        ok, _lost = placed(row, project, who)
        out.extend((row, c) for c in ok)
    return out


def stats(project, who):
    """{category id: {"n": passages, "interviews": set of ids, "coders": set of names, "own": passages coded with it
    itself}}; every category counts what stands below it too, on every level."""
    from app.transcript_coding.base import chain

    cats = {c.id: c for c in live(project)}
    out = {cid: {"n": 0, "interviews": set(), "coders": set(), "own": 0} for cid in cats}
    for row, c in all_codings(project, who):
        cat = cats.get(c["cat"])
        if cat is not None:
            out[cat.id]["own"] += 1
        for cid in ({cat.id} | {a.id for a in chain(cat, cats)} if cat is not None else set()):
            if cid in out:
                out[cid]["n"] += 1
                out[cid]["interviews"].add(row.id)
                out[cid]["coders"].add(c.get("by_name") or "")
    return out


def checks(project, who):
    """[(coding, check)] of the mutual check over the interviews the actor sees: the category the coding counts for
    now and the one the check chose, both resolved."""
    resolve = resolver(project)
    out = []
    for row in interviews(project, who):
        by_id = {c.get("id"): c for c in codings(row, project.id)}
        for chk in (row.interview or {}).get("checks") or []:
            if not isinstance(chk, dict) or chk.get("project") != project.id or chk.get("coding") not in by_id:
                continue
            coding = by_id[chk["coding"]]
            out.append(({**coding, "cat": resolve(coding.get("cat"))}, {**chk, "cat": resolve(chk.get("cat"))}))
    return out


def probe(project, who, without=()):
    """{category id: (agreeing checks, all checks)} by the category of the checked passage; `without`: pairs of
    categories whose checks of one instead of the other are left out (pairs_ok)."""
    out = {}
    for coding, chk in checks(project, who):
        cid = coding.get("cat")
        if cid is None or (without and chk.get("cat") is not None and tuple(sorted((cid, chk["cat"]))) in without):
            continue
        same, n = out.get(cid, (0, 0))
        out[cid] = (same + (chk.get("cat") == cid), n + 1)
    return out


def _overlapping(items):
    """The pairs (i, j), i < j, of passages in `items` that share at least one character, in the order the nested loop
    over all pairs would meet them (the order the pairs of fuzzy() are first counted in, which breaks ties of its
    sorting). Sorted by start and swept: only passages still open are compared, O(n log n + overlaps) instead of every
    pair (1 500 codings of an interview were 9 s per call; performance audit 2026-11-11)."""
    order = sorted(range(len(items)), key=lambda k: items[k]["start"])
    found, open_ = [], []
    for k in order:
        start = items[k]["start"]
        if items[k]["end"] <= start:
            continue  # an empty passage shares no character with any
        open_ = [o for o in open_ if items[o]["end"] > start]
        found.extend((min(o, k), max(o, k)) for o in open_)
        open_.append(k)
    found.sort()
    return found


def pairs_ok(project):
    """The pairs "Passt so" hides: {(smaller category id, larger one)}."""
    return {tuple(sorted(p)) for p in (project.settings or {}).get("pairs_ok") or [] if isinstance(p, list) and len(p) == 2}


def set_pair_ok(project, who, a, b, ok):
    """Hide the pair of categories `a` and `b` ("Passt so") or show it again; an entry of the history. Returns whether
    something changed."""
    db.session.refresh(project, with_for_update=True)  # one writer of the settings at a time
    pairs, key = pairs_ok(project), tuple(sorted((a.id, b.id)))
    if (key in pairs) == ok:
        return False
    pairs = pairs | {key} if ok else pairs - {key}
    project.settings = {**(project.settings or {}), "pairs_ok": [list(p) for p in sorted(pairs)]}
    _event(project, who, "pair_ok" if ok else "pair_open", None, {"a": a.id, "b": b.id, "a_name": a.name, "b_name": b.name})
    return True


def hidden_pairs(project):
    """[(category, category)] of the pairs hidden by "Passt so" that still stand, by name."""
    cats = {c.id: c for c in live(project)}
    return sorted(((cats[a], cats[b]) for a, b in pairs_ok(project) if a in cats and b in cats), key=lambda p: (_key(p[0].name), _key(p[1].name)))


def reasons(pair):
    """Why the two blur, in words: for the overview and the dialog of a line in the diagram."""
    out = []
    if pair["overlap"]:
        out.append(de_en_n(pair["overlap"], ("{n} Stelle mit beiden kodiert", "{n} Stellen mit beiden kodiert"),
                           ("{n} passage coded with both", "{n} passages coded with both")))
    if pair["checks"]:
        out.append(de_en_n(pair["checks"], ("{n}-mal in der Probe verwechselt", "{n}-mal in der Probe verwechselt"),
                           ("confused once in the check", "confused {n} times in the check")))
    if pair["names"]:
        out.append(de_en("Namen ähnlich", "similar names"))
    return out


def fuzzy(project, who):
    """The pairs of categories whose borders blur, without those hidden by "Passt so" (pairs_ok): [{"a", "b",
    "overlap", "checks", "names"}], strongest first."""
    hidden = pairs_ok(project)
    cats = {c.id: c for c in live(project)}
    pairs = {}

    def pair(a, b):
        key = tuple(sorted((a, b)))
        return pairs.setdefault(key, {"a": cats[key[0]], "b": cats[key[1]], "overlap": 0, "checks": 0, "names": False})

    per_row = {}
    for row, c in all_codings(project, who):
        per_row.setdefault(row.id, []).append(c)
    for items in per_row.values():
        for i, j in _overlapping(items):
            x, y = items[i], items[j]
            if x["cat"] == y["cat"] or x["cat"] not in cats or y["cat"] not in cats:
                continue
            shared = min(x["end"], y["end"]) - max(x["start"], y["start"])
            shorter = min(x["end"] - x["start"], y["end"] - y["start"])
            if shorter > 0 and shared >= OVERLAP * shorter:
                pair(x["cat"], y["cat"])["overlap"] += 1
    for coding, chk in checks(project, who):
        if coding.get("cat") in cats and chk.get("cat") in cats and coding["cat"] != chk["cat"]:
            pair(coding["cat"], chk["cat"])["checks"] += 1
    subs = [c for c in cats.values() if c.kind == CodingCategory.SUB]
    for i, x in enumerate(subs):
        for y in subs[i + 1:]:
            if difflib.SequenceMatcher(None, _key(x.name), _key(y.name)).ratio() >= 0.75:
                pair(x.id, y.id)["names"] = True
    return sorted((p for key, p in pairs.items() if key not in hidden), key=lambda p: -(p["overlap"] * 2 + p["checks"] * 2 + p["names"]))


def blurred(project, who, fuzzy_pairs=None, probes=None):
    """The categories marked "unscharf": in a pair with two shared passages or a disagreeing check, or a low check."""
    hidden = pairs_ok(project)
    probes = probe(project, who, hidden) if hidden or probes is None else probes
    out = {cid for cid, (same, n) in probes.items() if n >= PROBE_MIN and same / n < PROBE_LOW}
    for p in fuzzy(project, who) if fuzzy_pairs is None else fuzzy_pairs:
        if p["overlap"] >= 2 or p["checks"]:
            out |= {p["a"].id, p["b"].id}
    return out


# --- merging and the answers to it -----------------------------------------------------------------------------------


def may_merge(project, source, target, who):
    """A subcategory into another one: every member (it takes effect at once; the others answer); a main category or a
    candidate: the team."""
    if source.id == target.id or source.project_id != project.id or target.project_id != project.id:
        return False
    from app.transcript_coding.base import subtree

    if target.id in subtree(project, source):  # not into something below itself
        return False
    if source.kind == CodingCategory.SUB and target.kind == CodingCategory.SUB:
        from app.transcript_coding.base import guarded, own_or_team

        # setting "only team and author": both categories have to be one's own (else it is proposed)
        return not guarded(project) or (own_or_team(source, who) and own_or_team(target, who))
    return who.team and target.kind == CodingCategory.MAIN and source.kind in (CodingCategory.MAIN, CodingCategory.CANDIDATE)


def may_propose_merge(project, source, target, who):
    """Setting `guarded`: two subcategories of which one is someone else's are merged by proposing it."""
    from app.transcript_coding.base import guarded, subtree

    return (guarded(project) and source.project_id == project.id and target.project_id == project.id
            and source.kind == CodingCategory.SUB and target.kind == CodingCategory.SUB
            and source.id != target.id and target.id not in subtree(project, source) and not may_merge(project, source, target, who))


def own_codings(project, key, cat_ids):
    """[(interview, coding)] of the actor `key` whose category as made is one of `cat_ids` (all interviews; None: any)."""
    from app.interview import data as interview_data
    from app.models import Survey

    survey = db.session.get(Survey, project.survey_id)
    return [(r, c) for r in interview_data.interviews(survey) for c in codings(r, project.id)
            if c.get("by") == key and (cat_ids is None or c.get("cat") in cat_ids)]


def affected(project, cat_ids, but=None):
    """{actor key: [name, number of passages]} whose own passages carry one of `cat_ids` as made."""
    from app.interview import data as interview_data
    from app.models import Survey

    survey = db.session.get(Survey, project.survey_id)
    out = {}
    for r in interview_data.interviews(survey):
        for c in codings(r, project.id):
            if c.get("cat") in cat_ids and c.get("by") and c.get("by") != but:
                out.setdefault(c["by"], [c.get("by_name") or "", 0])[1] += 1
    return out


def _merged_ids(project, cat_id, rows=None):
    """The category and all merged into it, as made. `rows`: the categories of the analysis, when already read."""
    if rows is None:
        rows = list(db.session.scalars(db.select(CodingCategory).filter_by(project_id=project.id)))
    ids, grew = {cat_id}, True
    while grew:
        grew = False
        for c in rows:
            if c.merged_into in ids and c.id not in ids:
                ids.add(c.id)
                grew = True
    return ids


UNIFY = ("name", "definition", "delimitation", "anchor", "former_names")


def _answered(project, event_id, key):
    return db.session.scalar(db.select(CodingEvent.id).filter_by(project_id=project.id, reply_to=event_id, actor_key=key)
                             .where(CodingEvent.kind.in_(("fits", "split_off"))).limit(1)) is not None


def _seen_up_to(project, key):
    """The last entry of the history the actor has seen with "Gesehen" (0: none)."""
    last = db.session.scalar(db.select(CodingEvent).filter_by(project_id=project.id, kind="seen", actor_key=key)
                             .order_by(CodingEvent.id.desc()).limit(1))
    return int((last.data or {}).get("upto") or 0) if last is not None else 0


def mark_seen(project, who, upto):
    """"Gesehen": the changes up to the entry `upto` (as the page showed them) need no more notice."""
    upto = min([upto] + [max([e.id for e, _n in notices(project, who)] or [0])])
    if upto > _seen_up_to(project, who.key):
        _event(project, who, "seen", None, {"upto": upto})


def notices(project, who):
    """The merges, renames, moves and removals by others that carry own passages of the actor, and own passages others
    moved to another category, that the actor has not seen or answered: [(event, own passages)].
    The interviews are read once and the answers in one query, not once per event: on every opening of the page of an
    analysis this ran up to 200 times over all interviews with all their passages (Ralf 2026-11-20, "Seiten öffnen
    langsam")."""
    out = []
    if not who.key:  # a reader has no passages
        return out
    events = list(db.session.scalars(db.select(CodingEvent).filter_by(project_id=project.id)
                                     .where(CodingEvent.kind.in_(ANSWERED), CodingEvent.id > _seen_up_to(project, who.key))
                                     .order_by(CodingEvent.id.desc()).limit(200)))
    events = [e for e in events if e.actor_key != who.key]
    if not events:
        return out
    answered = set(db.session.scalars(db.select(CodingEvent.reply_to).filter_by(project_id=project.id, actor_key=who.key)
                                      .where(CodingEvent.kind.in_(("fits", "split_off")),
                                             CodingEvent.reply_to.in_([e.id for e in events]))))
    own = None  # {category id as made: own passages}, read at the first event that needs it
    rows = None  # all categories of the analysis, for what was merged into what
    for e in events:
        data = e.data or {}
        if data.get("undone") or e.id in answered:
            continue
        if e.kind == "recoded":  # a passage of the actor moved to another category by someone of the team
            if data.get("author") == who.key:
                out.append((e, 1))
            continue
        if e.kind == "merged":
            if rows is None:
                rows = list(db.session.scalars(db.select(CodingCategory).filter_by(project_id=project.id)))
            ids = _merged_ids(project, data.get("source"), rows)
            if db.session.get(CodingCategory, data.get("source")).merged_into != data.get("target"):
                continue  # taken back meanwhile
        elif e.kind == "moved":
            ids = set(data.get("ids") or [e.category_id])
        elif e.kind == "removed":
            ids = set(data.get("ids") or ()) if data.get("passages") else set()
        else:
            before, after = (data.get("before") or {}).get("name"), (data.get("after") or {}).get("name")
            if not before or before == after:
                continue
            ids = {e.category_id}
        if own is None:
            own = {}
            for _r, c in own_codings(project, who.key, None):
                own[c.get("cat")] = own.get(c.get("cat"), 0) + 1
        n = sum(own.get(i, 0) for i in ids)
        if n:
            out.append((e, n))
    return out


def split_off(project, event, who):
    """"Meine Stellen herauslösen" / "Alten Namen behalten": the actor's own passages go into a category of their own
    with the old name; everyone else's stay. Returns the new category or a problem text."""
    data = event.data or {}
    if event.kind == "merged":
        old = db.session.get(CodingCategory, data.get("source"))
        ids = _merged_ids(project, old.id)
        name, definition, delimitation, parent = old.name, old.definition, old.delimitation, old.parent_id
        kind = old.kind if old.kind != CodingCategory.MAIN else CodingCategory.SUB
    elif event.kind == "moved":  # the own passages into a category of the old name at the old place
        cat = db.session.get(CodingCategory, event.category_id)
        ids = set(data.get("ids") or [cat.id])
        name, definition, delimitation = cat.name, cat.definition, cat.delimitation
        parent = (data.get("before") or {}).get("parent")
        kind = CodingCategory.SUB if parent else (CodingCategory.MAIN if who.team else CodingCategory.CANDIDATE)
    elif event.kind == "removed":  # the own passages back into a category of the old name where it stood
        cat = db.session.get(CodingCategory, event.category_id)
        ids = set(data.get("ids") or [cat.id])
        name, definition, delimitation, parent = cat.name, cat.definition, cat.delimitation, cat.parent_id
        kind = cat.kind if cat.kind != CodingCategory.MAIN else CodingCategory.SUB
    else:
        cat = db.session.get(CodingCategory, event.category_id)
        before = data.get("before") or {}
        ids = {cat.id}
        name, definition, delimitation = before.get("name") or cat.name, before.get("definition") or cat.definition, before.get("delimitation") or cat.delimitation
        parent, kind = cat.parent_id, cat.kind if cat.kind != CodingCategory.MAIN else CodingCategory.SUB
    mine = own_codings(project, who.key, ids)
    if not mine:
        return de_en("Keine eigenen Stellen darin.", "None of your passages are in it.")
    taken = {_key(c.name) for c in live(project) if c.parent_id == parent}
    base, n = name, 2
    while _key(name) in taken:
        name, n = f"{base} ({n})", n + 1
    parent_cat = db.session.get(CodingCategory, parent) if parent else None
    if kind == CodingCategory.SUB and (parent_cat is None or parent_cat.merged_into or parent_cat.removed_at):
        kind, parent_cat = CodingCategory.CANDIDATE, None
    new = _add(project, who, kind, name[:120], definition, delimitation, parent=parent_cat)
    rows = {}
    for row, c in mine:
        rows.setdefault(row.id, (row, set()))[1].add(c["id"])
    from app.transcript_coding.view import _store

    for row, coding_ids in rows.values():
        _store(row, lambda items, coding_ids=coding_ids: [{**c, "cat": new.id} if c.get("id") in coding_ids else c for c in items])
    _event(project, who, "split_off", new, {"moved": len(mine), "from": event.category_id}, reply_to=event.id)
    return new


def changed_since(project, event):
    """Whether the category of `event` was changed, moved, merged or removed after it (proposals and answers aside)."""
    if not event.category_id:
        return False
    later = db.session.scalar(db.select(CodingEvent.id).where(
        CodingEvent.project_id == project.id, CodingEvent.category_id == event.category_id, CodingEvent.id > event.id,
        CodingEvent.kind.in_(("changed", "moved", "merged", "removed", "ordered", "undone", "unmerged", "restored"))).limit(1))
    return later is not None


def may_take_back_move(project, event, who):
    """"Zurücknehmen" of a move in the history: the team, the category's author and whoever moved it (Ralf
    2026-10-29), while it is not taken back yet."""
    if event.kind != "moved" or (event.data or {}).get("undone") or who.reads:
        return False
    cat = db.session.get(CodingCategory, event.category_id) if event.category_id else None
    if cat is None or cat.removed_at is not None or cat.merged_into is not None:
        return False
    from app.transcript_coding.base import own_or_team

    return own_or_team(cat, who) or event.actor_key == who.key


def may_put_back(event, who):
    """"Zurücknehmen" of a removal with passages in the history (Ralf 2026-12-01): the team and whoever removed it,
    while the category is gone."""
    data = event.data or {}
    if event.kind != "removed" or not data.get("passages") or data.get("undone") or who.reads:
        return False
    cat = db.session.get(CodingCategory, event.category_id) if event.category_id else None
    return cat is not None and cat.removed_at is not None and bool(who.team or event.actor_key == who.key)


# --- the mutual check --------------------------------------------------------------------------------------------------


CHECK_RANDOM, CHECK_PLAN = "random", "plan"
CANDIDATES = "cand"  # the block of the candidates for new main categories


def check_mode(project):
    """"random" (the default, as before 2026-11-05) or "plan": only who has a row of the plan checks, and only there."""
    return CHECK_PLAN if (project.settings or {}).get("check_mode") == CHECK_PLAN else CHECK_RANDOM


def check_plan(project):
    """{actor key: {"name", "interviews": [interview ids] or None (all), "blocks": [main category ids, "cand"] or
    None (all)}}: who checks which interviews and which category blocks (the team, Ralf 2026-11-05)."""
    plan = (project.settings or {}).get("check_plan") or {}
    return {k: v for k, v in plan.items() if isinstance(v, dict)}


def blocks(project):
    """[(block id, name)] in the order of the category system: the main categories, then the candidates."""
    mains, candidates = tree(project)
    out = [(m.id, m.name) for m, _subs in mains]
    if candidates:
        out.append((CANDIDATES, de_en("Kandidaten", "Candidates")))
    return out


def block_of(project):
    """category id -> its block: the main category it stands under (or itself), CANDIDATES for a candidate."""
    mains, candidates = tree(project)
    out = {}
    for main, subs in mains:
        out[main.id] = main.id
        out.update({s.id: main.id for s in subs})
    out.update({c.id: CANDIDATES for c in candidates})
    return out


def _scope(project, entry):
    """(interview ids or None, a test of a coding for the blocks or None) of a row of the plan."""
    if entry is None:
        return None, None
    wanted = None if entry.get("interviews") is None else set(entry["interviews"])
    if entry.get("blocks") is None:
        return wanted, None
    kinds, resolve, block = set(entry["blocks"]), resolver(project), block_of(project)
    return wanted, lambda c: block.get(resolve(c.get("cat"))) in kinds


def _check_pool(project, key, rows, entry=None):
    """[(interview, coding)] of passages others coded that `key` has not checked yet, in the interviews `rows` (and,
    with a row of the plan, only its interviews and blocks), in the order of the interviews and the text."""
    from app.transcript_coding.double import assignment, finished

    wanted, in_blocks = _scope(project, entry)
    pool = []
    for row in rows:
        if wanted is not None and row.id not in wanted:
            continue
        dbl = assignment(project, row.id)
        if not has_transcript(row) or (dbl is not None and not finished(dbl)):
            continue  # nobody checks passages of a double coding before it is finished
        done = {c.get("coding") for c in (row.interview or {}).get("checks") or []
                if isinstance(c, dict) and c.get("by") == key and c.get("project") == project.id}
        ok, _lost = placed(row, project)
        for c in sorted(ok, key=lambda c: (c.get("start") or 0, c.get("end") or 0)):
            if c.get("by") == key or c.get("id") in done or (in_blocks is not None and not in_blocks(c)):
                continue
            pool.append((row, c))
    return pool


def _done_in(project, key, rows, entry):
    """How many checks `key` made in the interviews and blocks of its row of the plan."""
    wanted, in_blocks = _scope(project, entry)
    n = 0
    for row in rows:
        if wanted is not None and row.id not in wanted:
            continue
        by_id = {c.get("id"): c for c in codings(row, project.id)}
        for chk in (row.interview or {}).get("checks") or []:
            if not isinstance(chk, dict) or chk.get("by") != key or chk.get("project") != project.id:
                continue
            coding = by_id.get(chk.get("coding"))
            if coding is not None and (in_blocks is None or in_blocks(coding)):
                n += 1
    return n


def my_plan(project, who):
    """The row of the plan of `who` while the check goes by the plan, else None."""
    return check_plan(project).get(who.key) if check_mode(project) == CHECK_PLAN else None


def check_progress(project, who):
    """(checked, all) of the actor's row of the plan, or None."""
    entry = my_plan(project, who)
    if entry is None:
        return None
    rows = interviews(project, who)
    done = _done_in(project, who.key, rows, entry)
    return done, done + len(_check_pool(project, who.key, rows, entry))


def plan_labels(project, survey, entry):
    """(interview labels or None for all, block names or None for all) of a row of the plan."""
    from app.interview import data as interview_data

    labels = None
    if entry.get("interviews") is not None:
        names = {r.id: (r.interview or {}).get("label") or f"#{r.id}" for r in interview_data.interviews(survey, source="real")}
        labels = [names[i] for i in entry["interviews"] if i in names]
    found = None
    if entry.get("blocks") is not None:
        names = dict(blocks(project))
        found = [names[b] for b in entry["blocks"] if b in names]
    return labels, found


def plan_rows(project, survey):
    """The plan as the team sees it: [{"key", "name", "interviews", "blocks", "labels", "block_names", "done",
    "total"}], by name. The state counts over all interviews of the row (the team sees all)."""
    from app.interview import data as interview_data

    rows = list(interview_data.interviews(survey, source="real"))
    out = []
    for key, entry in check_plan(project).items():
        labels, block_names = plan_labels(project, survey, entry)
        done = _done_in(project, key, rows, entry)
        out.append({"key": key, "name": entry.get("name") or key, "interviews": entry.get("interviews"),
                    "blocks": entry.get("blocks"), "labels": labels, "block_names": block_names,
                    "done": done, "total": done + len(_check_pool(project, key, rows, entry))})
    return sorted(out, key=lambda r: r["name"].casefold())


def set_check_mode(project, mode):
    project.settings = {**(project.settings or {}), "check_mode": CHECK_PLAN if mode == CHECK_PLAN else CHECK_RANDOM}
    project.updated_at = utcnow()


def remove_plan_row(project, key):
    db.session.refresh(project, with_for_update=True)
    plan = check_plan(project)
    plan.pop(key, None)
    project.settings = {**(project.settings or {}), "check_plan": plan}
    project.updated_at = utcnow()


def next_check(project, who):
    """A passage someone else coded and the actor has not checked yet: (interview, coding) or None. By the plan only
    from the actor's interviews and blocks, in the order of the interviews and the text, and nothing without a row;
    else at random from all interviews the actor sees."""
    if check_mode(project) == CHECK_PLAN:
        entry = check_plan(project).get(who.key)
        if entry is None:
            return None
        pool = _check_pool(project, who.key, interviews(project, who), entry)
        return pool[0] if pool else None
    pool = _check_pool(project, who.key, interviews(project, who))
    if not pool:
        return None
    return random.Random(f"{who.key}:{len(pool)}").choice(pool)


# --- the map --------------------------------------------------------------------------------------------------------


def _wrap(text, room, size=13, bold=False):
    """The lines of a name in the diagram, at most `room` pixels each (Ralf 2026-11-20: names were cut off after a
    fixed number of characters). Measured with Noto Sans, which runs a little wider than the Arial of the drawing, so
    a line never runs out of its room; a word longer than a line is split with a hyphen."""
    from reportlab.pdfbase import pdfmetrics

    from app import pdf_fonts

    face = pdf_fonts.font(bold=bold)

    def fits(s):
        return pdfmetrics.stringWidth(s, face, size) <= room

    lines, line = [], ""
    for word in " ".join(str(text or "").split()).split(" "):
        while word and not fits(word):  # wider than a line: as much as fits, the rest on the next line
            if line:
                lines.append(line)
                line = ""
            cut = max([i for i in range(1, len(word)) if fits(word[:i] + "-")] or [1])
            lines.append(word[:cut] + "-")
            word = word[cut:]
        if not word:
            continue
        if fits(f"{line} {word}" if line else word):
            line = f"{line} {word}" if line else word
        else:
            lines.append(line)
            line = word
    if line or not lines:
        lines.append(line)
    return lines


def _lines(x, y, lines, step, attrs):
    """One <text> per line, the first on y (app/svg_png.py and the Word guide draw a <text> as one line)."""
    return "".join(f'<text x="{x}" y="{y + i * step:g}"{attrs}>{escape(t)}</text>' for i, t in enumerate(lines))


MAP_DIRS = ("h", "v", "t")  # across (the default), in columns from the top, as a tree from the top (Ralf 2026-11-20)
MAP_COLUMNS = 5  # main categories side by side in columns from the top; more begin a new row (E4: fits A4 across)
MAP_SWITCHES = ("counts", "pairs")  # what the diagram may leave out, each on unless switched off (Ralf 2026-11-20)


def map_options(args, saved=None):
    """{"counts": bool, "pairs": bool, "by": key, "direction": one of MAP_DIRS} from the address of the page or of a
    download. The page's form sends "o=1" and a ticked box as "1"; without "o" the person's last choice in this
    analysis (`saved`, map_view; only the page passes it), else everything shown across (an old link, the Word guide).
    "by": the characteristic of the interviews the diagram is coloured by (map_groupers), "" for the colours of the
    categories; "dir": the direction (map_svg)."""
    if not args.get("o") and saved:
        return _clean_view(saved)
    by = str(args.get("by") or "")[:20]
    if not args.get("o"):
        return {**{k: True for k in MAP_SWITCHES}, "by": by, "direction": "h"}
    return _clean_view({**{k: args.get(k) == "1" for k in MAP_SWITCHES}, "by": by, "direction": args.get("dir")})


def _clean_view(view):
    d = view.get("direction")
    return {**{k: bool(view.get(k)) for k in MAP_SWITCHES}, "by": str(view.get("by") or "")[:20],
            "direction": d if d in MAP_DIRS else "h"}


def map_query(opts):
    """The address part of map_options for the downloads: nothing while all is shown across in the colours of the
    categories."""
    plain = all(opts[k] for k in MAP_SWITCHES) and opts.get("direction", "h") == "h"
    out = {} if plain else {"o": "1", **{k: "1" for k in MAP_SWITCHES if opts[k]}}
    if opts.get("direction", "h") != "h":
        out["dir"] = opts["direction"]
    return {**out, "by": opts["by"]} if opts.get("by") else out


def map_view(project, who):
    """The person's last choice for the diagram in this analysis (CodingKey.view, Ralf 2026-11-20: E3), or None."""
    from app.models import CodingKey

    if not who.key:
        return None
    row = db.session.scalar(db.select(CodingKey).filter_by(project_id=project.id, actor_key=who.key))
    return row.view if row is not None and isinstance(row.view, dict) else None


def save_map_view(project, who, opts):
    """Keeps `opts` (map_options) as the person's choice in this analysis; nothing when it is already kept."""
    from app.models import CodingKey

    if not who.key or map_view(project, who) == opts:
        return
    row = db.session.scalar(db.select(CodingKey).filter_by(project_id=project.id, actor_key=who.key))
    if row is None:
        row = CodingKey(project_id=project.id, actor_key=who.key)
        db.session.add(row)
    row.view, row.updated_at = dict(opts), utcnow()
    db.session.commit()


# the colours of the groups when the diagram is coloured by a characteristic (Ralf 2026-11-20, E8): Okabe & Ito (2008),
# told apart also with red-green colour blindness, in the order of the answers; "keine Angabe" grey
GROUP_COLOURS = ("#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#8A4B14", "#1F6B2A")
NO_ANSWER_COLOUR = "#9A978F"


def _tint(colour, share):
    """`colour` mixed with white, as a solid colour (app/svg_png.py draws no transparency)."""
    c = (colour or "").lstrip("#")
    if len(c) != 6:
        return "#ffffff"
    try:
        rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return "#ffffff"
    return "#" + "".join(f"{round(255 - (255 - v) * share):02x}" for v in rgb)


def map_groupers(survey):
    """What the diagram can be coloured by (Ralf 2026-11-20, E2): the single choice questions and the federal state of
    the Kurzfragebogen and the Postskript, the interview form and who interviewed. [{"key", "label", "part",
    "order": answers in their order, "of": function interview -> answer text}]."""
    from app.interview import base as interview
    from app.interview.results import answer_text
    from app.items.base import plain
    from app.lang import english

    lang = survey.default_language
    out = []
    for part, part_name in (("short", de_en("Kurzfragebogen", "Short questionnaire")), ("post", de_en("Postskript", "Postscript"))):
        form = interview.shown_form(survey, part)
        for item in (form.items if form is not None else []):
            if item.type not in ("single_choice", "federal_state"):
                continue
            text = " ".join(plain(item.text("question", lang)).split())
            label = (text[:60].rstrip() + "…" if len(text) > 61 else text) or item.code
            try:
                order = [o["label"] for o in item.kind.options(item, lang)] if item.type == "single_choice" else []
            except Exception:  # an option list it cannot read: the answers then stand in the order of the alphabet
                order = []
            out.append({"key": f"i{item.id}", "label": label, "part": part_name, "order": order,
                        "of": lambda r, item=item: answer_text(item, (r.answers or {}).get(str(item.id)), lang)})
    modes = interview.MODES_EN if english() else interview.MODES
    meta = de_en("Interview", "Interview")
    out.append({"key": "form", "label": de_en("Interviewform", "Interview mode"), "part": meta, "order": list(modes.values()),
                "of": lambda r: modes.get((r.interview or {}).get("mode"), "")})
    out.append({"key": "von", "label": de_en("interviewt von", "interviewed by"), "part": meta, "order": [],
                "of": lambda r: (r.interview or {}).get("by_name", "")})
    return out


def map_grouping(project, who, survey, key):
    """The groups of the interviews by the characteristic `key` and, per category, the passages from each group (with
    what stands below it, as stats() counts): {"label", "part", "groups": [(answer, colour)], "of": {category id:
    {answer: passages}}}, or None for an unknown key. Only the interviews the actor sees count (Ralf 2026-11-20)."""
    from app.transcript_coding.base import chain

    grouper = next((g for g in map_groupers(survey) if g["key"] == key), None)
    if grouper is None:
        return None
    missing = de_en("keine Angabe", "no answer")
    label = {r.id: (grouper["of"](r) or missing) for r in interviews(project, who) if has_transcript(r)}
    order = grouper["order"]
    names = sorted(set(label.values()), key=lambda n: (n == missing, order.index(n) if n in order else len(order), n.lower()))
    colours, i = {}, 0
    for n in names:
        if n == missing:
            colours[n] = NO_ANSWER_COLOUR
        else:
            colours[n] = GROUP_COLOURS[i % len(GROUP_COLOURS)]
            i += 1
    cats = {c.id: c for c in live(project)}
    of = {}
    for row, c in all_codings(project, who):
        cat = cats.get(c["cat"])
        if cat is None:
            continue
        g = label.get(row.id, missing)
        for cid in {cat.id} | {a.id for a in chain(cat, cats)}:
            here = of.setdefault(cid, {})
            here[g] = here.get(g, 0) + 1
    return {"label": grouper["label"], "part": grouper["part"], "groups": [(n, colours[n]) for n in names], "of": of}


def _groups_text(groups, n_groups):
    """"nur Klinik", "Klinik und Altenheim", "keine Stelle": what a row's colour says, for the tooltip and screen readers."""
    if not groups:
        return de_en("keine Stelle", "no passage")
    if len(groups) == 1:
        return de_en("nur {g}", "only {g}", g=groups[0]) if n_groups > 1 else groups[0]
    return de_en("{a} und {b}", "{a} and {b}", a=", ".join(groups[:-1]), b=groups[-1])


def _dot(cx, cy, colours, r=6):
    """The dot of a row: one colour, or split into equal wedges, one per group (closed paths of straight lines, which
    app/svg_png.py fills too)."""
    if len(colours) == 1:
        return f'<circle cx="{cx}" cy="{cy:g}" r="{r}" fill="{escape(colours[0])}"/>'
    out, n, steps = [], len(colours), 24
    for i, colour in enumerate(colours):
        a0, a1 = -math.pi / 2 + 2 * math.pi * i / n, -math.pi / 2 + 2 * math.pi * (i + 1) / n
        k = max(2, steps // n)
        pts = " ".join(f"L{cx + r * math.cos(a0 + (a1 - a0) * j / k):.2f} {cy + r * math.sin(a0 + (a1 - a0) * j / k):.2f}"
                       for j in range(k + 1))
        out.append(f'<path d="M{cx} {cy:g} {pts} Z" fill="{escape(colour)}"/>')
    return "".join(out)


def map_svg(project, who, survey, interactive=False, counts=True, pairs=True, by="", direction="h"):
    """The category system as a tree: the research question, then the main categories and what stands below them;
    every subcategory with a bar of its passages (with what stands below it); blurring pairs joined by a dashed line.
    Plain SVG with its own colours, to download as it is; it scrolls in its own box on the page.
    `direction` (Ralf 2026-11-20): "h" across, one column per level, the drawing grows to the right with the levels;
    "v" from the top, the question above, the main categories side by side below it (at most MAP_COLUMNS, then a new
    row reached by a rail on the left), each with its subcategories indented below it, so the drawing grows to the
    right only with the main categories; "t" a tree from the top, every level a row and every category above what
    stands below it, as wide as the categories without subcategories.
    All lines go under the rows, every row on a white ground of its own, and they leave a row to the right of its
    number, so no line covers a name, a bar or a number (Ralf 2026-11-10). Long names wrap within their row instead
    of being cut off; only such a row grows, by one text line per further line (Ralf 2026-11-20). `counts` False leaves
    out bars and numbers (the names then take their room), `pairs` False the dashed lines (Ralf 2026-11-20).
    Colours (Ralf 2026-11-20): each subcategory's dot and a tint of its row in its colour (its own or that of the
    nearest category above with one), a main category's frame in its colour. `by` colours by a characteristic of the
    interviews instead (map_groupers): a row only one group has passages in is tinted in that group's colour, a row
    of several groups stays white with its dot split into their colours, the bar is split by the passages of each
    group, a main category whose passages all come from one group is framed in its colour; a legend names the groups.
    Lines are only straight segments and cubic curves (M, L, C), which app/svg_png.py draws for PNG, PDF and Word.

    Drawn in steps by _Map: the layout of the direction (_Map.across, _Map.columns, _Map.tree_down), the legend, the
    frame with the research question, the rows, the lines of the pairs and the legend."""
    drawing = _Map(project, who, survey, interactive, counts, pairs, by, direction)
    _MAP_LAYOUTS[drawing.direction](drawing)
    drawing.place_legend()
    return drawing.svg()


class _Map:
    """The state of one drawing of map_svg: the categories with their names wrapped, where each row stands, the lines
    and rows drawn so far."""

    row_h, x0, col, box, step = 34, 20, 310, 250, 15
    end = 268  # a subcategory's row: dot, name, bar and number end here; its lines start right of it
    indent = 20  # from the top in columns: each level below the first subcategories one step further in

    def __init__(self, project, who, survey, interactive, counts, pairs, by, direction):
        self.project, self.who, self.survey = project, who, survey
        self.interactive, self.counts = interactive, counts
        self.direction = direction if direction in MAP_DIRS else "h"
        self.clickable = interactive and not who.reads  # the lines of the pairs
        self.mains, self.candidates = tree(project)
        self.grouping = map_grouping(project, who, survey, by) if by else None
        self.every = {c.id: c for m, ss in self.mains for c in [m] + ss}  # for the colour of what stands above
        self.st = stats(project, who)
        pairs = [p for p in fuzzy(project, who) if p["overlap"] or p["checks"]] if pairs else []
        self.subs = subs = [s for _m, ss in self.mains for s in ss]
        self.biggest = max([self.st[s.id]["n"] for s in subs] + [1])
        self.depth = max([s.level for s in subs] + [1])
        self.colw = 14 + self.indent * max(self.depth - 2, 0) + 270  # a column there: as wide as its deepest row
        self.names = self._names()
        self.below = {}
        for s in subs:
            self.below.setdefault(s.parent_id, []).append(s)
        self.pos, self.y = {}, 20
        self.levels = {s.id: s.level for s in subs}
        self.pairs = [p for p in pairs if p["a"].id in self.levels and p["b"].id in self.levels]  # only these get a line
        self.lines, self.nodes = [], []  # lines first, the rows on top of them
        # ("main", main, x, top, w, h, number y) and ("sub", sub, x, y) in the order of the tree; connectors as point lists
        self.drawn, self.edges = [], []
        self.root_w = 250
        self.anchors, self.col_of = {}, {}
        self.n_groups = len(self.grouping["groups"]) if self.grouping else 0
        self.group_colour = dict(self.grouping["groups"]) if self.grouping else {}

    def _names(self):
        """A main category's name runs from its left edge to its number, a subcategory's from its dot to its bar; in
        columns the main category takes the width of its column."""
        main_ids = {m.id for m, _ss in self.mains}
        main_room = ((self.colw - 20 - (40 if self.counts else 0)) if self.direction == "v"
                     else (196 + (0 if self.counts else 30)))
        return {c.id: _wrap(c.name, main_room if c.id in main_ids else 146 + (0 if self.counts else 96),
                            bold=c.id in main_ids)
                for c in [m for m, _ss in self.mains] + self.subs}

    def tall(self, cat):
        return self.row_h + (len(self.names[cat.id]) - 1) * self.step

    def root_text(self, room):
        """The name of the analysis and its research question, wrapped, and the height of their box."""
        head = _wrap(self.project.name, room, bold=True)
        question = _wrap(self.project.question or self.project.name, room, size=11)
        return head, question, 24 + len(head) * self.step + len(question) * 13

    # --- across ---------------------------------------------------------------------------------------------------

    def x_of(self, level):
        return self.x0 + 250 + 50 + (level - 1) * self.col

    def across(self):
        """"h": one column per level, every category in the middle of what stands below it."""
        for main, _ss in self.mains:
            self._place(main)
            self.y += 14
        self.width = self.x0 + 250 + 50 + self.depth * self.col + 140
        for main, ss in self.mains:
            my, extra = self.pos[main.id], (len(self.names[main.id]) - 1) * self.step
            self.drawn.append(("main", main, self.x_of(1), my - 15 - extra / 2, self.box, 30 + extra, my + 5))
            for s in ss:
                self.drawn.append(("sub", s, self.x_of(s.level), self.pos[s.id]))
        self.anchors = {s.id: (self.x_of(self.levels[s.id]) + self.end + 4, self.pos[s.id]) for s in self.subs}
        self.head, self.question, self.root_h = self.root_text(226)

    def _shift(self, cat, by):
        self.pos[cat.id] += by
        for k in self.below.get(cat.id, []):
            self._shift(k, by)

    def _place(self, cat):
        """Leaves one row each, a category in the middle of what stands below it."""
        kids = self.below.get(cat.id, [])
        if not kids:
            self.pos[cat.id] = self.y + self.tall(cat) / 2 - 3
            self.y += self.tall(cat)
            return self.pos[cat.id]
        start = self.y
        ys = [self._place(k) for k in kids]
        self.pos[cat.id] = (ys[0] + ys[-1]) / 2
        gap = self.tall(cat) - (self.y - start)
        if gap > 0:  # a long name over few rows: they move down, so that it does not reach into its neighbours
            for k in kids:
                self._shift(k, gap / 2)
            self.pos[cat.id] += gap / 2
            self.y = start + self.tall(cat)
        return self.pos[cat.id]

    # --- in columns from the top ----------------------------------------------------------------------------------

    def columns(self):
        """"v": the main categories side by side below the question, each with its subcategories indented below it."""
        x0, colw, gap_x = self.x0, self.colw, 40
        chunks = [self.mains[i:i + MAP_COLUMNS] for i in range(0, len(self.mains), MAP_COLUMNS)] or [[]]
        n_cols = max(len(c) for c in chunks)
        self.width = max(2 * x0 + n_cols * colw + max(n_cols - 1, 0) * gap_x, 2 * x0 + 270)
        self.root_w = min(420, self.width - 2 * x0)
        self.head, self.question, self.root_h = self.root_text(self.root_w - 24)
        self.root_x = (self.width - self.root_w) / 2
        self.y = 20 + self.root_h + 40
        for r, chunk in enumerate(chunks):
            if chunk:
                self._column_row(r, chunk, [x0 + i * (colw + gap_x) for i in range(len(chunk))])
        self.y -= 32

    def _column_row(self, r, chunk, xs):
        """One row of up to MAP_COLUMNS main categories, joined to the question by a bus (and a rail on the left)."""
        colw, y, root_mid, root_bottom = self.colw, self.y, self.root_x + self.root_w / 2, 20 + self.root_h
        head_h = 30 + (max(len(self.names[m.id]) for m, _ss in chunk) - 1) * self.step  # one height in a row (E5)
        bus = y - 20
        if r == 0:
            self.edges.append([(root_mid, root_bottom), (root_mid, bus)])
        else:  # a rail on the left from the question down to every further row
            self.edges.append([(root_mid, root_bottom), (root_mid, root_bottom + 20),
                               (self.x0 - 10, root_bottom + 20), (self.x0 - 10, bus), (xs[0] + colw / 2, bus)])
        self.edges.append([(xs[0] + colw / 2, bus), (xs[-1] + colw / 2, bus)])
        bottom = y
        for (main, _ss), x in zip(chunk, xs):
            self.edges.append([(x + colw / 2, bus), (x + colw / 2, y)])
            self.drawn.append(("main", main, x, y, colw, head_h, y + 20))
            self.cy = y + head_h + 12
            self._stack(main, x + 8, y + head_h, x)
            bottom = max(bottom, self.cy)
        self.y = bottom + 46

    def _stack(self, cat, px, py, x):
        """What stands below `cat` in its column, each level one step further in."""
        for k in self.below.get(cat.id, []):
            kx, sy = x + 14 + self.indent * (k.level - 2), self.cy + self.tall(k) / 2
            self.edges.append([(px, py), (px, sy), (kx - 4, sy)])
            self.drawn.append(("sub", k, kx, sy))
            self.col_of[k.id] = (x, x + self.colw)
            self.pos[k.id] = sy
            self.cy += self.tall(k)
            self._stack(k, kx + 6, sy + 5, x)

    # --- as a tree from the top -----------------------------------------------------------------------------------

    def tree_down(self):
        """"t": every level a row, every category above what stands below it."""
        x0, slot = self.x0, 290
        self.leaves, self.left = [], {}
        for main, _ss in self.mains:
            self._lay(main, slot)
        self.width = max(2 * x0 + len(self.leaves) * slot - 20, 2 * x0 + 270)
        self.centre = {c: self.left[c] + 135 for c in self.left}
        mid = ((self.centre[self.mains[0][0].id] + self.centre[self.mains[-1][0].id]) / 2 if self.mains
               else self.width / 2)
        self.root_w = min(420, self.width - 2 * x0)
        self.head, self.question, self.root_h = self.root_text(self.root_w - 24)
        self.root_x = min(max(mid - self.root_w / 2, x0), self.width - x0 - self.root_w)
        band, top = self._bands()
        self.bottom_of = {}
        for main, ss in self.mains:
            self._tree_main(main, ss, band, top)
        self.y = top[self.depth] + band.get(self.depth, self.row_h) + 14

    def _lay(self, cat, slot):
        """The left edge of a category's place, in the middle of what stands below it."""
        kids = self.below.get(cat.id, [])
        if not kids:
            self.left[cat.id] = self.x0 + len(self.leaves) * slot
            self.leaves.append(cat.id)
        else:
            xs = [self._lay(k, slot) for k in kids]
            self.left[cat.id] = (xs[0] + xs[-1]) / 2
        return self.left[cat.id]

    def _bands(self):
        """The height of each level's row and where it starts."""
        band = {1: 30 + (max([len(self.names[m.id]) for m, _ss in self.mains] + [1]) - 1) * self.step}
        for s in self.subs:
            band[s.level] = max(band.get(s.level, 0), self.tall(s))
        top = {1: 20 + self.root_h + 40}
        for lv in range(2, self.depth + 1):
            top[lv] = top[lv - 1] + band.get(lv - 1, self.row_h) + 46
        return band, top

    def _tree_main(self, main, ss, band, top):
        """A main category under the question and its subcategories, each joined to what it stands below."""
        centre, root_mid, root_bottom = self.centre, self.root_x + self.root_w / 2, 20 + self.root_h
        self.drawn.append(("main", main, self.left[main.id] + 10, top[1], self.box, band[1], top[1] + 20))
        self.bottom_of[main.id] = top[1] + band[1]
        self.edges.append([(root_mid, root_bottom), (root_mid, top[1] - 20),
                           (centre[main.id], top[1] - 20), (centre[main.id], top[1])])
        for s in ss:
            sy = top[s.level] + 3 + self.tall(s) / 2
            self.drawn.append(("sub", s, self.left[s.id] + 4, sy))
            self.pos[s.id] = sy
            self.bottom_of[s.id] = sy + self.tall(s) / 2 - 3
            mid_y = top[s.level] - 23
            self.edges.append([(centre[s.parent_id], self.bottom_of[s.parent_id]), (centre[s.parent_id], mid_y),
                               (centre[s.id], mid_y), (centre[s.id], sy - self.tall(s) / 2 + 3)])

    # --- legend and frame -----------------------------------------------------------------------------------------

    def place_legend(self):
        """The legend under the drawing for what is shown of bars and lines, so a download explains itself (Ralf
        2026-11-20); from the top no wider than a page, also under a wide tree. Then the height of the drawing and
        where the box of the research question stands."""
        x0 = self.x0
        room = (self.width - 2 * x0 - 34) if self.direction == "h" else min(self.width - 2 * x0 - 34, 1060)
        self.rest = (_wrap(de_en("Kandidaten: ", "Candidates: ") + ", ".join(c.name for c in self.candidates), room + 34,
                           size=11) if self.candidates else [])
        legend = self._legend_lines(room)
        if self.grouping is not None:  # the groups first, so that the colours are explained at once (E9)
            legend = self._legend_groups(room) + legend
        self.legend = legend
        self.legend_h = sum(6 + 13 * len(t) + (2 if k == "group" else 0) for k, t, _x in legend) + (10 if legend else 0)
        extra = max(len(self.rest) - 1, 0) * 13 + self.legend_h
        if self.direction == "h":
            # the box of the research question in the middle of the tree, not of tree and legend, so that a long
            # legend never runs into it (Ralf 2026-11-20)
            tree_h = max(self.y, self.root_h + 40)
            self.height = max(tree_h + 30 + extra, 120)
            self.mid = (tree_h + 6) / 2 if legend else self.height / 2
            self.root_x, self.root_top = x0, self.mid - self.root_h / 2
        else:
            self.height = max(self.y + 30 + extra, 120)
            self.root_top = 20

    def _legend_lines(self, room):
        """The entries for the bars and the dashed lines."""
        bar_text = de_en("Balken und Zahl: Stellen der Kategorie mit allem darunter; der längste Balken hat die meisten "
                         "Stellen.", "Bar and number: passages of the category with everything below it; the longest bar "
                         "has the most passages.")
        if self.grouping is not None:
            bar_text += de_en(" Die Farben teilen den Balken nach den Gruppen.", " The colours split the bar by the groups.")
        out = [("bar", _wrap(bar_text, room, size=11), None)] if self.counts and self.subs else []
        if self.pairs:
            out.append(("pair", _wrap(de_en("Gestrichelt: unscharfes Paar, also zwei Unterkategorien, mit denen dieselben "
                                            "Stellen kodiert sind, oder mit einer Probe, die die eine statt der anderen "
                                            "wählt.", "Dashed: blurring pair, two subcategories that code the same "
                                            "passages, or with a check that chose one instead of the other.")
                                      + (de_en(" Ein Klick auf die Linie nennt den Grund.", " A click on the line gives "
                                               "the reason.") if self.clickable else ""), room, size=11), None))
        return out

    def _legend_groups(self, room):
        """The entries for the colours by a characteristic of the interviews."""
        grouping, n_groups = self.grouping, self.n_groups
        groups = grouping["groups"]
        entries = [("head", _wrap(de_en("Farben nach „{label}“ ({part}); getönte Zeile: Stellen nur aus dieser Gruppe.",
                                        "Colours by “{label}” ({part}); tinted row: passages only from this group.",
                                        label=grouping["label"], part=grouping["part"]), room + 34, size=11, bold=True), None)]
        entries += [("group", _wrap(_groups_text([g], n_groups), room, size=11), [colour]) for g, colour in groups]
        if n_groups > 1:
            several = (de_en("Stellen aus beiden Gruppen: Zeile weiß, Punkt geteilt", "passages from both groups: row white, "
                             "dot split") if n_groups == 2 else
                       de_en("Stellen aus mehreren Gruppen: Zeile weiß, Punkt geteilt in deren Farben", "passages from "
                             "several groups: row white, dot split into their colours"))
            entries.append(("group", _wrap(several, room, size=11), [c for _g, c in groups[:3]]))
        if any(s.id not in grouping["of"] for s in self.subs):
            entries.append(("group", _wrap(de_en("keine Stelle", "no passage"), room, size=11), []))
        if not groups:
            entries.append(("note", _wrap(de_en("Noch keine Interviews mit Transkript.", "No interviews with a transcript yet."),
                                          room + 34, size=11), None))
        return entries

    # --- the drawing ----------------------------------------------------------------------------------------------

    def svg(self):
        width, height = self.width, int(self.height)
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height}" viewBox="0 0 {width:g} {height}" '
                 f'font-family="Arial, sans-serif" font-size="13" role="img" aria-label="{escape(de_en("Kategoriensystem als Diagramm", "Category system as a diagram"))}">',
                 '<rect width="100%" height="100%" fill="#ffffff"/>',
                 ('<g class="tc-map-root" data-tc-drop-main>' if self.interactive else "<g>"),
                 f'<rect x="{self.root_x:g}" y="{self.root_top:g}" width="{self.root_w:g}" height="{self.root_h}" rx="10" fill="#fbf3ef" stroke="#a8401c" stroke-width="2"/>',
                 _lines(self.root_x + 12, self.root_top + 22, self.head, self.step, ' font-weight="bold" fill="#1c1c1a"'),
                 _lines(self.root_x + 12, self.root_top + 22 + len(self.head) * self.step + 2, self.question, 13,
                        ' fill="#5f5e59" font-size="11"'), "</g>"]
        self._links()
        for points in self.edges:  # from the top: straight segments with right angles
            self.lines.append(f'<path d="M{points[0][0]:g} {points[0][1]:g} ' + " ".join(f"L{px:g} {py:g}" for px, py in points[1:])
                              + '" fill="none" stroke="#cfcdc5" stroke-width="1.5"/>')
        for d in self.drawn:
            (self.main_node if d[0] == "main" else self.sub_node)(*d[1:])
        self._pair_lines()
        parts.extend(self.lines + self.nodes)
        if self.rest:
            parts.append(_lines(self.x0, self.height - 12 - self.legend_h - (len(self.rest) - 1) * 13, self.rest, 13,
                                ' fill="#5f5e59" font-size="11"'))
        parts += self._legend_svg()
        parts.append("</svg>")
        return "".join(parts)

    def _links(self):
        """Across: curves from the question to the main categories and from each category to what stands below it."""
        if self.direction != "h":
            return
        for main, ss in self.mains:
            my = self.pos[main.id]
            self._link(self.x0 + 250, self.mid, self.x_of(1), my)
            for s in ss:
                self._link(self.x_of(s.level - 1) + (self.box if s.parent_id == main.id else self.end),
                           self.pos.get(s.parent_id, my), self.x_of(s.level) - 4, self.pos[s.id])

    def _link(self, xa, ya, xb, yb):
        self.lines.append(f'<path d="M{xa} {ya} C {xb - 25} {ya}, {xb - 25} {yb}, {xb} {yb}" fill="none" stroke="#cfcdc5" stroke-width="1.5"/>')

    def node(self, cat, note=""):
        """On the page: a node to drag where the person may move it (app/static/transcript_coding.js). `note`: what its
        colour says by groups, also in a download."""
        from flask import url_for

        from app.transcript_coding.base import may_move, may_propose_move

        if not self.interactive:
            return f"<g><title>{escape(cat.path + ': ' + note)}</title>" if note else "<g>"
        project, survey, who = self.project, self.survey, self.who
        grab = (f' data-tc-grab="{cat.id}" data-tc-move-url="{escape(url_for("transcript_coding.move_category", code=survey.code, pid=project.id, cid=cat.id))}"'
                if may_move(project, cat, who) or may_propose_move(project, cat, who) else "")
        # a click (without dragging) opens the dialog with its passages (Ralf 2026-11-18), also with Enter
        show = escape(url_for("transcript_coding.category_passages_json", code=survey.code, pid=project.id, cid=cat.id))
        return (f'<g class="tc-map-node" data-tc-cat="{cat.id}" data-tc-anc-of="{" ".join(str(a) for a in cat.anc)}"{grab} '
                f'data-tc-passages="{show}" tabindex="0" role="button">'
                f'<title>{escape(cat.path + (": " + note if note else ""))}</title>')

    def groups_of(self, cat):
        """The groups with passages in it, in the order of the legend."""
        here = self.grouping["of"].get(cat.id, {})
        return [g for g, _c in self.grouping["groups"] if here.get(g)]

    def main_node(self, main, x1, top, w, h, number_y):
        if self.grouping is not None:
            gs = self.groups_of(main)
            frame = (self.group_colour[gs[0]], 2) if len(gs) == 1 and self.n_groups > 1 else ("#706e68", 1)
            self.nodes.append(self.node(main, _groups_text(gs, self.n_groups)))
        else:
            frame = (main.colour, 2) if main.colour else ("#706e68", 1)
            self.nodes.append(self.node(main))
        self.nodes.append(f'<rect x="{x1:g}" y="{top:g}" width="{w:g}" height="{h:g}" rx="8" fill="#f8f8f5" '
                          f'stroke="{escape(frame[0])}" stroke-width="{frame[1]}"/>')
        self.nodes.append(_lines(x1 + 10, top + 20, self.names[main.id], self.step, ' font-weight="bold" fill="#1c1c1a"'))
        if self.counts:
            self.nodes.append(f'<text x="{x1 + w - 10:g}" y="{number_y:g}" text-anchor="end" fill="#5f5e59">{self.st[main.id]["n"]}</text>')
        self.nodes.append("</g>")

    def _sub_look(self, s, xs, sy):
        """(ground, dot, groups) of a subcategory's row: by the groups, or in the colour of the category."""
        from app.transcript_coding.base import colour_of

        if self.grouping is None:
            colour = colour_of(self.project, s, self.every) or "#2957A4"
            self.nodes.append(self.node(s))
            return _tint(colour, 0.12), f'<circle cx="{xs + 6}" cy="{sy:g}" r="5" fill="{escape(colour)}"/>', []
        gs = self.groups_of(s)
        ground = _tint(self.group_colour[gs[0]], 0.18) if len(gs) == 1 and self.n_groups > 1 else "#ffffff"
        dot = (_dot(xs + 6, sy, [self.group_colour[g] for g in gs]) if gs else
               f'<circle cx="{xs + 6}" cy="{sy:g}" r="5" fill="#ffffff" stroke="{NO_ANSWER_COLOUR}"/>')
        self.nodes.append(self.node(s, _groups_text(gs, self.n_groups)))
        return ground, dot, gs

    def sub_node(self, s, xs, sy):
        extra = (len(self.names[s.id]) - 1) * self.step
        ground, dot, gs = self._sub_look(s, xs, sy)
        # the row's ground, so that lines passing behind it never cover it; on the page also the whole row to grab
        # and to drop onto, not only the small dot
        hit = ' class="tc-hit"' if self.interactive else ""
        self.nodes.append(f'<rect{hit} x="{xs - 4}" y="{sy - 14 - extra / 2:g}" width="{self.end + 2}" height="{28 + extra}" rx="6" fill="{ground}" stroke="none"/>')
        self.nodes.append(dot)
        self.nodes.append(_lines(xs + 18, sy + 4 - extra / 2, self.names[s.id], self.step, ' fill="#1c1c1a"'))
        if self.counts:
            self._sub_bar(s, xs, sy, gs)
        self.nodes.append("</g>")

    def _sub_bar(self, s, xs, sy, gs):
        """The bar of a subcategory's passages, split by the groups when coloured by them, and its number."""
        bar = int(60 * self.st[s.id]["n"] / self.biggest)
        self.nodes.append(f'<rect x="{xs + 170}" y="{sy - 5:g}" width="60" height="10" rx="2" fill="#efeee9"/>')
        if bar and self.grouping is not None:  # split by the passages of each group, the widths summed up
            here, done, left = self.grouping["of"].get(s.id, {}), 0, 0
            total = sum(here.get(g, 0) for g in gs) or 1
            for g in gs:
                done += here[g]
                right = round(bar * done / total)
                if right > left:
                    self.nodes.append(f'<rect x="{xs + 170 + left}" y="{sy - 5:g}" width="{right - left}" height="10" fill="{escape(self.group_colour[g])}"/>')
                left = right
        elif bar:
            self.nodes.append(f'<rect x="{xs + 170}" y="{sy - 5:g}" width="{bar}" height="10" rx="2" fill="#378ccf"/>')
        self.nodes.append(f'<text x="{xs + 262}" y="{sy + 4:g}" text-anchor="end" fill="#5f5e59">{self.st[s.id]["n"]}</text>')

    def _pair_lines(self):
        """The dashed lines of the blurring pairs, around the rows so that they cover none."""
        by_id = {d[1].id: (d[2], d[3]) for d in self.drawn if d[0] == "sub"}
        for p in self.pairs:
            a, b = p["a"].id, p["b"].id
            if a not in by_id or b not in by_id:
                continue
            if self.direction == "h":
                (xa, ya), (xb, yb) = self.anchors[a], self.anchors[b]
                bend = max(xa, xb) + min(self.col - self.end - 10, 8 + abs(ya - yb) / 4)
                self._pair_line(p, xa, ya, bend, ya, bend, yb, xb, yb)
            else:
                self._pair_line(p, *self._pair_points(p, by_id[a], by_id[b]))

    def _pair_points(self, p, first, second):
        """The points of a pair's curve from the top: a bow to the right in one column, below two rows side by side,
        else from the right end of the one on the left to the left end of the other."""
        (xa, ya), (xb, yb) = first, second
        end = self.end
        if self.direction == "v" and self.col_of[p["a"].id] == self.col_of[p["b"].id]:  # in one column: into the gap
            bend = self.col_of[p["a"].id][1] + min(32, 8 + abs(ya - yb) / 4)
            return xa + end - 2, ya, bend, ya, bend, yb, xb + end - 2, yb
        if self.direction == "t" and ya == yb:  # side by side in a tree: a bow below them
            low = ya + max(self.tall(p["a"]), self.tall(p["b"])) / 2 + 8 + min(abs(xa - xb) / 12, 20)
            return xa + 131, ya, xa + 131, low, xb + 131, low, xb + 131, yb
        if xb < xa:
            (xa, ya), (xb, yb) = (xb, yb), (xa, ya)
        xa, xb = xa + end - 2, xb - 4
        reach = max(40, (xb - xa) / 2)
        return xa, ya, xa + reach, ya, xb - reach, yb, xb, yb

    def _pair_line(self, p, *points):
        self.lines.append(_pair_path(*points, pair=p if self.clickable else None))

    def _legend_svg(self):
        """The legend's entries, each with its sign on the left."""
        x0, parts = self.x0, []
        ly = self.height - self.legend_h + 10
        for kind, text, colours in self.legend:
            if kind in ("head", "note"):
                parts.append(_lines(x0, ly, text, 13, ' fill="#1c1c1a" font-size="11"' + (' font-weight="bold"' if kind == "head" else "")))
                ly += 6 + 13 * len(text)
                continue
            parts.append(self._legend_sign(kind, colours, ly))
            parts.append(_lines(x0 + 34, ly, text, 13, ' fill="#5f5e59" font-size="11"'))
            ly += 6 + 13 * len(text) + (2 if kind == "group" else 0)
        return parts

    def _legend_sign(self, kind, colours, ly):
        x0, grouping = self.x0, self.grouping
        if kind == "bar" and grouping is not None and grouping["groups"]:
            first, second = (grouping["groups"] * 2)[:2]
            return (f'<rect x="{x0}" y="{ly - 9:g}" width="24" height="10" rx="2" fill="#efeee9"/>'
                    f'<rect x="{x0}" y="{ly - 9:g}" width="10" height="10" fill="{escape(first[1])}"/>'
                    f'<rect x="{x0 + 10}" y="{ly - 9:g}" width="7" height="10" fill="{escape(second[1])}"/>')
        if kind == "bar":
            return (f'<rect x="{x0}" y="{ly - 9:g}" width="24" height="10" rx="2" fill="#efeee9"/>'
                    f'<rect x="{x0}" y="{ly - 9:g}" width="16" height="10" rx="2" fill="#378ccf"/>')
        if kind == "group":
            ground = _tint(colours[0], 0.18) if len(colours) == 1 and self.n_groups > 1 else "#ffffff"
            return (f'<rect x="{x0}" y="{ly - 12:g}" width="24" height="16" rx="4" fill="{ground}" stroke="#cfcdc5"/>'
                    + (_dot(x0 + 12, ly - 4, colours) if colours else
                       f'<circle cx="{x0 + 12}" cy="{ly - 4:g}" r="5" fill="#ffffff" stroke="{NO_ANSWER_COLOUR}"/>'))
        return f'<line x1="{x0}" y1="{ly - 4:g}" x2="{x0 + 24}" y2="{ly - 4:g}" stroke="#b35c00" stroke-width="1.5" stroke-dasharray="6 5"/>'


# the layout of each direction of map_svg
_MAP_LAYOUTS = {"h": _Map.across, "v": _Map.columns, "t": _Map.tree_down}


def _pair_path(xa, ya, c1x, c1y, c2x, c2y, xb, yb, pair=None):
    """The dashed line of a blurring pair, one cubic curve. With `pair` (only on the page) it opens the dialog with the
    reason (app/static/transcript_coding.js), by a click on a wider line nobody sees or with Enter."""
    d = f"M{xa:g} {ya:g} C {c1x:g} {c1y:g}, {c2x:g} {c2y:g}, {xb:g} {yb:g}"
    line = f'<path d="{d}" fill="none" stroke="#b35c00" stroke-width="1.5" stroke-dasharray="6 5"/>'
    if pair is None:
        return line
    label = de_en("Unscharfes Paar: „{a}“ und „{b}“ ({why})", "Blurring pair: “{a}” and “{b}” ({why})", a=pair["a"].name,
                  b=pair["b"].name, why="; ".join(reasons(pair)))
    return (f'<g class="tc-map-pair" data-tc-pair="{pair["a"].id},{pair["b"].id}" data-a-name="{escape(pair["a"].name)}" '
            f'data-b-name="{escape(pair["b"].name)}" data-why="{escape("|".join(reasons(pair)))}" tabindex="0" role="button" '
            f'aria-label="{escape(label)}"><title>{escape(label)}</title>{line}'
            f'<path class="tc-map-pair-hit" d="{d}" fill="none" stroke="transparent" stroke-width="14"/></g>')


# --- the coding guide ------------------------------------------------------------------------------------------------


def _guide_diagram(doc, project, who, survey):
    """The diagram of the category system in the coding guide (Ralf 2026-10-29): as wide as the text, never taller
    than the page; one more than 2.2 times as wide as high on a page of its own across, then back upright."""
    from docx.enum.section import WD_ORIENT, WD_SECTION
    from docx.shared import Cm
    from PIL import Image

    mains, candidates = tree(project)
    if not mains and not candidates:
        return
    page = doc.sections[-1]
    upright = (page.page_width - page.left_margin - page.right_margin,
               page.page_height - page.top_margin - page.bottom_margin - Cm(3))
    sideways = (page.page_height - page.top_margin - page.bottom_margin,
                page.page_width - page.left_margin - page.right_margin - Cm(3))

    def fit(direction):  # (shown width, png, across): the drawing as large as the page allows
        png = map_png(project, who, survey, scale=2.5, direction=direction)
        w, h = Image.open(io.BytesIO(png)).size
        across = w / max(h, 1) > 2.2
        room_w, room_h = sideways if across else upright
        return min(room_w, int(room_h * w / max(h, 1))), w, png, across

    # across or from the top in columns, whichever comes out larger on the page (Ralf 2026-11-20, E7)
    width, _w, png, across = max((fit(d) for d in ("h", "v")), key=lambda f: f[0] / max(f[1], 1))

    def turn(section):
        section.orientation = WD_ORIENT.LANDSCAPE if section.orientation == WD_ORIENT.PORTRAIT else WD_ORIENT.PORTRAIT
        section.page_width, section.page_height = section.page_height, section.page_width

    if across:
        turn(doc.add_section(WD_SECTION.NEW_PAGE))
    p = doc.add_paragraph()
    p.add_run(de_en("Kategoriensystem", "Category system")).bold = True
    doc.add_picture(io.BytesIO(png), width=width)
    if across:
        turn(doc.add_section(WD_SECTION.NEW_PAGE))


def guide_docx(project, survey, who):
    from app.interview.docx import _document, _head, _note
    from app.lang import english

    ui = "en" if english() else "de"
    doc = _document()
    _head(doc, survey, de_en("Kodierleitfaden: {name}", "Coding guide: {name}", name=project.name), ui)
    if project.question:
        p = doc.add_paragraph()
        p.add_run(de_en("Forschungsfrage: ", "Research question: ")).bold = True
        p.add_run(project.question)
    _guide_diagram(doc, project, who, survey)
    st = stats(project, who)
    mains, candidates = tree(project)
    from app.transcript_coding.ai import taken_from_ai

    from_ai = taken_from_ai(project, interviews(project, who))
    spots = anchor_spots(project, who)  # "(B03, Pos. 12, 00:14:32)": where the anchor stands; "" where `who` does not see it
    more = example_spots(project, all_codings(project, who))  # up to two further examples

    def entry(cat, level, number=""):
        doc.add_heading(f"{number} {cat.name}".strip(), level=min(level, 9))
        lines = [(de_en("Definition", "Definition"), cat.definition), (de_en("Abgrenzung", "Delimitation"), cat.delimitation),
                 (de_en("Ankerbeispiel", "Anchor example"), (f"„{clean_quote((cat.anchor or {}).get('quote'))}“"
                                                             + (f" ({spots[cat.id]})" if spots.get(cat.id) else "")
                                                             if (cat.anchor or {}).get("quote") else "")),
                 (de_en("Weitere Beispiele", "Further examples"), "; ".join(f"„{q}“ ({w})" for q, w in more.get(cat.id, []))),
                 (de_en("Früher auch", "Formerly also"), ", ".join(cat.former_names or [])),
                 (de_en("Stellen", "Passages"), str(st.get(cat.id, {}).get("n", 0))
                  + (de_en(", davon {n} aus KI-Vorschlägen übernommen", ", of them {n} accepted from AI suggestions", n=from_ai[cat.id])
                     if from_ai.get(cat.id) else ""))]
        for label, text in lines:
            if text:
                p = doc.add_paragraph()
                p.add_run(label + ": ").bold = True
                p.add_run(text)
        p = doc.add_paragraph()
        p.add_run(de_en("angelegt von {who}", "created by {who}", who=cat.author_name or "–")).italic = True

    number = numbers(mains)  # 1, 1.1, 1.1.1 … down every level
    for main, subs in mains:
        entry(main, 1, number[main.id])
        for s in subs:
            entry(s, s.level, number[s.id])
    for c in candidates:
        entry(c, 2)
    from app.transcript_coding import double as double

    agree = double.agreement(project, interviews(project, who))
    if agree["_pairs"]:
        doc.add_heading(de_en("Übereinstimmung", "Agreement"), level=1)
        doc.add_paragraph(de_en("{n} abgeschlossene Doppelkodierungen; Wortebene mit Cohens κ (Cohen, 1960; Lesart nach Landis "
                                "& Koch, 1977), Stellenebene bei mindestens {t} % Überlappung.",
                                "{n} finished double codings; word level with Cohen's κ (Cohen, 1960; reading after Landis & "
                                "Koch, 1977), passage level at an overlap of at least {t}%.", n=agree["_pairs"], t=round(double.OVERLAP * 100)))
        names = {c.id: c.name for c in live(project)}
        sums = [(f"sum:{cid}", de_en("{name} mit allem darunter", "{name} with all below it", name=names[cid]))
                for cid in names if f"sum:{cid}" in agree]
        for key, label in [("all", de_en("Alle Kategorien", "All categories"))] + list(names.items()) + sums:
            f = agree[key]
            if not f["enough"]:
                continue
            kappa = f"{f['kappa']:.2f} ({double.reading(f['kappa'])})" if f["kappa"] is not None else "–"
            doc.add_paragraph(f"{label}: " + de_en("Wörter {p} %, κ = {k}; Stellen {m} von {n}", "words {p}%, κ = {k}; passages {m} of {n}",
                                                   p=round(100 * f["p_o"], 1), k=kappa, m=f["passages"][0], n=f["passages"][1]))
    _note(doc, de_en("Inhaltlich strukturierende qualitative Inhaltsanalyse nach ", "Content-structuring qualitative content analysis after ")
          + KUCKARTZ + " " + MAYRING)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# --- the pages -------------------------------------------------------------------------------------------------------


def _context(survey, project, who):
    names = {c.id: c.name for c in db.session.scalars(db.select(CodingCategory).filter_by(project_id=project.id))}
    from app.transcript_coding.base import event_text

    return dict(survey=survey, project=project, who=who, event_text=lambda e: event_text(e, names),
                move_back=lambda e: may_take_back_move(project, e, who), changed_since=lambda e: changed_since(project, e),
                put_back=lambda e: may_put_back(e, who))


def map_pdf(project, who, survey, **opts):
    """The diagram as a PDF page with reportlab, A4 across when the diagram is wide, scaled to fit. The picture is the
    PNG of app/svg_png.py at print resolution: the vector way of the results report (results_pdf.svg_drawing) redraws
    figures in its own grey APA style and would lose the colours of the categories and the boxes."""
    from PIL import Image as PILImage
    from reportlab.lib.pagesizes import A0, A1, A2, A3, A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, SimpleDocTemplate, Spacer

    from app import pdf_fonts

    png = map_png(project, who, survey, scale=3.0, **opts)
    w, h = PILImage.open(io.BytesIO(png)).size
    margin = 15 * mm
    # a tree from the top grows wide with every category: the page then grows too (up to A0), until its names come out
    # at 60 % of their size on screen or more (Ralf 2026-11-20: the tree mainly for the export)
    for paper in ((A4, A3, A2, A1, A0) if opts.get("direction") == "t" else (A4,)):
        size = landscape(paper) if w > h else paper
        room_w, room_h = size[0] - 2 * margin, size[1] - 2 * margin - 22 * mm
        factor = min(room_w / w, room_h / h)
        if factor >= 0.6 * 0.75 / 3.0:  # 0.75 pt per pixel of the drawing, which the PNG draws three times as large
            break
    pdf_fonts.register()
    sample = getSampleStyleSheet()
    styles = {"Heading2": ParagraphStyle("h2", parent=sample["Heading2"], fontName=pdf_fonts.BOLD),
              "Normal": ParagraphStyle("n", parent=sample["Normal"], fontName=pdf_fonts.REGULAR)}
    buf = io.BytesIO()
    title = de_en("Kategoriensystem: {name}", "Category system: {name}", name=project.name)
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin,
                            title=title)
    head = [pdf_fonts.paragraph(pdf_fonts.markup(title), styles["Heading2"])]
    if project.question:
        head.append(pdf_fonts.paragraph(pdf_fonts.markup(project.question), styles["Normal"]))
    doc.build(head + [Spacer(1, 4 * mm), Image(io.BytesIO(png), width=w * factor, height=h * factor)])
    return buf.getvalue()


def map_png(project, who, survey, scale=2.0, **opts):
    """The diagram as PNG (app/svg_png.py, Pillow; no outside renderer)."""
    from app import svg_png

    return svg_png.render(map_svg(project, who, survey, **opts), scale=scale)


PASSAGE_SIZES = (10, 20, 50)  # rows per page of the dialog of a category in the diagram


def category_passages(project, who, cat_id):
    """[(interview, coding)] of the category and of everything below it, on every level (as the diagram counts it,
    `stats`), over the interviews the actor sees; in the order of the category system, then interview and place."""
    from app.transcript_coding.base import chain

    mains, _candidates = tree(project)
    order = {c.id: i for i, c in enumerate(c for m, ss in mains for c in [m] + ss)}
    cats = {c.id: c for c in live(project)}
    wanted = {cid for cid, c in cats.items() if cid == cat_id or cat_id in {a.id for a in chain(c, cats)}}
    rows = [(r, c) for r, c in all_codings(project, who) if c["cat"] in wanted]
    rows.sort(key=lambda rc: (order.get(rc[1]["cat"], len(order)), (rc[0].interview or {}).get("label", ""), rc[0].id,
                              rc[1].get("start") or 0))
    return rows


def _matrix(project, who):
    mains, candidates = tree(project)
    cats = [s for _m, subs in mains for s in subs] + list(candidates)  # in the order of the category system
    rows = [r for r in interviews(project, who) if has_transcript(r)]
    cells = {}
    for r, c in all_codings(project, who):
        cells[(c["cat"], r.id)] = cells.get((c["cat"], r.id), 0) + 1
    return cats, rows, cells


def _block_id(raw):
    return CANDIDATES if raw == CANDIDATES else int(raw)
