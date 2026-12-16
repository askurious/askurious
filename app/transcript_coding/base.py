"""Interviews kodieren: passages of interview transcripts assigned to categories, together and without overwriting each
other (concept "Interviews kodieren", all as recommended, Ralf 2026-10-27; experimental until 2026-11-18, now open to
every researcher). Stage 1: the analyses, their category systems, members, coding links and history; the coding view
(stage 2), the overviews and merging (stage 3) and the REFI-QDA exchange (stage 4) build on it.

Analyses (E12, CodingProject): several per guide, each with a name, a research question, a category system of its own
and members of its own, all on the same transcripts (Response.interview["transcript"]). An analysis starts from the
guide (all of it or some Themenblöcke: a Themenblock becomes a main category, its Leitfragen subcategories, with the
GUIDs of app/qdc.py, so that the codebook of the guide and this system name the same category the same way), empty, or
as a copy of another analysis.

Who (E2), the actor of a request (`actor`):
- the team: "Bearbeiten" or "Admin" on the guide, everything;
- members with the role "Kodieren" (CodingMember): a person or an Askurious group (app/groups.py), signed in; they code
  and add to the category system, never change the guide;
- members with the role "Lesen" (CodingMember.READER, Ralf 2026-11-27): a person or a group the team entered to
  read along. They see what a coder sees (the coding view, the category system, the passages and overviews, the
  memos) of the same interviews, and change nothing: `_in` refuses every request of theirs that is not a GET, and
  nothing counts as theirs (their `key` is empty), so no page offers them a step. They download the coding guide
  and the diagram, nothing else;
- an interviewer link (app/interviewer.py) the team ticked in an analysis ("darf eigene Interviews kodieren", off by
  default): its holder sees only the own interviews, also after "Transkript geprüft". The interviewer link itself, its
  sessions, revisions, devices and its access to interviews stay exactly as they are: the tick is a row of this
  module, read only here;
- (a person without an account codes by an interviewer link with the right "darf kodieren" and without "darf
  Interviews führen"; the coding links of 2026-10-27 are gone, app/transcript_coding/links.py.)

Which interviews (E3): "alle sehen alle Interviews" (the default) or "jede Gruppe ihre eigenen": then a person sees the
interviews they conducted, a group those of its members, and a member or coding link also those of the interviewer
links the team assigned to it; the team always sees all.

The category system: main categories, subcategories and candidates (proposed main categories, drawn dashed). With
"Hauptkategorien festgelegt" (E4) only the team changes main categories; everyone may add candidates and propose a
new name or a sharper definition, which the team takes on or declines. Without it main categories follow the rules of
subcategories: every member adds them (the name required, definition and delimitation optional; the anchor example, a
coded passage, comes with stage 2), with author and time; the author and the team change them, everyone else
proposes. The team decides on proposals and the others see changes that carry their passages as information, unless the
analysis lets the coders decide too (`coders_decide`). A category with passages is removed by the team, or by its author
while all of them are the author's own; the passages stay stored, hidden, and come back with it ("Rückgängig"). Before a new one is made, categories with a similar name are shown first (`similar`). Every change is an
entry of the history (CodingEvent) with the state before and after, so that "Rückgängig" takes back one's own last
step as long as nobody changed that category since."""
import difflib
import uuid
from dataclasses import dataclass, field
from functools import wraps

from flask import abort, current_app, request, url_for
from flask_login import current_user

from app import qdc
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en, de_en_n
from app.models import CodingCategory, CodingEvent, CodingMember, CodingProject, InterviewerAccess, Survey, utcnow

NAME_MAX = 120
TEXT_MAX = 4000
QUESTION_MAX = 2000
SIMILAR = 0.6  # SequenceMatcher ratio from which a name counts as similar
MAX_PROJECTS = 30  # analyses per guide
MAX_CATEGORIES = 500  # live categories per analysis
MAX_DEPTH = 8  # levels of a category system: a main category and up to seven below it (Ralf 2026-10-28: 3 to 6 or more)
UNDO_KINDS = ("created", "changed", "removed", "promoted", "moved", "ordered")


# --- who asks ------------------------------------------------------------------------------------------------------


@dataclass
class Actor:
    """Who works in an analysis in this request. kind: "team", "member", "reader", "link" or "interviewer"; key: what
    their entries are marked with ("u:<user id>", "i:<interviewer link id>"; "l:<id>" on entries of the
    coding links of 2026-10-27; empty for a reader, who has no entries)."""

    kind: str
    key: str
    name: str
    user_id: int | None = None
    access: object | None = None  # the InterviewerAccess of an interviewer
    members: list = field(default_factory=list)  # the CodingMember rows that let a member in

    @property
    def team(self):
        return self.kind == "team"

    @property
    def reads(self):
        """The role "Lesen": sees, changes nothing."""
        return self.kind == "reader"


def _user_actor(kind, user, members=()):
    return Actor(kind, f"u:{user.id}", user.display_name, user_id=user.id, members=list(members))


def team_actor(user):
    """A person of the guide's team as the author of what they make (a category, an event)."""
    return _user_actor("team", user)


def team(survey, user=None):
    user = current_user if user is None else user
    return bool(getattr(user, "is_authenticated", False)) and survey.can(user, "editor")


def memberships(project, user):
    """The rows that make `user` a member of `project`: as a person or through one of their groups."""
    from app import orgs
    from app.groups import ids_of
    from app.models import WorkGroup

    if not getattr(user, "is_authenticated", False):
        return []
    rows = list(db.session.scalars(db.select(CodingMember).where(
        CodingMember.project_id == project.id,
        db.or_(db.and_(CodingMember.kind == CodingMember.PERSON, CodingMember.user_id == user.id),
               db.and_(CodingMember.kind == CodingMember.GROUP, CodingMember.group_id.in_(ids_of(user)))))))
    # a group shares only within its organisation: a group row lets in only while the group and the guide are in the
    # same one, however the group got elsewhere
    guide = db.session.get(Survey, project.survey_id)
    return [r for r in rows if r.kind != CodingMember.GROUP or _same_org(db.session.get(WorkGroup, r.group_id or 0), guide, orgs)]


def _same_org(group, guide, orgs):
    return group is not None and guide is not None and orgs.same(group, guide)


def interviewer_member(project, access):
    """The row that lets this interviewer link code in `project`, or None (the tick is off)."""
    if access is None:
        return None
    return db.session.scalar(db.select(CodingMember).filter_by(project_id=project.id, kind=CodingMember.INTERVIEWER,
                                                               access_id=access.id))


def actor(survey, project):
    """The actor of this request in `project`, or None. A signed-in person with "Bearbeiten" on the guide is the team,
    else a member if a row with the role "Kodieren" lets them in; then an interviewer link with the
    right "darf kodieren" the team assigned to this analysis; last a reader, whose rows all say "Lesen" (one row
    "Kodieren", as a person or through a group, makes a coder). Nobody but the team works in an analysis of an
    archived guide."""
    from app import interviewer

    rows = []
    if current_user.is_authenticated:
        if team(survey):
            return _user_actor("team", current_user)
        rows = [] if survey.archived else memberships(project, current_user)
        if any(r.role != CodingMember.READER for r in rows):
            return _user_actor("member", current_user, rows)
    if interviewer.any_session() and not survey.archived:
        access = interviewer.current(survey)
        if access is not None and interviewer_codes_in(project, access):
            row = interviewer_member(project, access)
            return Actor("interviewer", f"i:{access.id}", access.name, access=access, members=[row] if row else [])
    if rows:
        return Actor("reader", "", current_user.display_name, user_id=current_user.id, members=list(rows))
    return None


def signed_in_or_coder(view):
    """Instead of login_required: lets through a signed-in person and a browser holding an interviewer link; `actor`
    decides about the analysis itself (404 for everyone else)."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        from app import interviewer

        gone = interviewer.link_ended(kwargs.get("code"))
        if gone is not None:  # the link's session ended: "open the link again", not 404 or the sign-in
            return gone
        if current_user.is_authenticated or interviewer.any_session():
            return view(*args, **kwargs)
        return current_app.login_manager.unauthorized()

    wrapper.link_page = True  # the interviewers' address answers it (hosts.link_page)
    return wrapper


def guide(code):
    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.interview is None:
        abort(404)
    return survey


def project_of(survey, pid):
    project = db.session.get(CodingProject, pid)
    if project is None or project.survey_id != survey.id:
        abort(404)
    return project


def _team_survey(code):
    """The guide for a page only the team opens: "Bearbeiten"."""
    from app.interview import data as interview_data

    return interview_data.survey_of(code, need="editor")


READS = ("GET", "HEAD", "OPTIONS")  # what a reader may ask for; every other request changes something


def _in(code, pid, team_only=False, coder=False):
    """(survey, project, actor) of a request, else 404. A reader (role "Lesen") gets through only with a request
    that reads: every POST of this blueprint is refused here with 403, whatever the page shows (`coder`: a page
    that is itself a step of coding or a download kept from readers, 404 for them)."""
    survey = guide(code)
    project = project_of(survey, pid)
    who = actor(survey, project)
    if who is None:
        abort(404)
    if who.reads and request.method not in READS:
        abort(403)  # before anything else, so that no route has to remember it
    if (team_only and not who.team) or (coder and who.reads):
        abort(404)
    if who.team:
        from flask import g

        g.audit_survey = survey  # the access log (app/audit.py) names the guide of a change of members or links
    return survey, project, who


# --- analyses ------------------------------------------------------------------------------------------------------


def projects(survey):
    return list(db.session.scalars(db.select(CodingProject).filter_by(survey_id=survey.id)
                                   .order_by(CodingProject.created_at, CodingProject.id)))


def projects_for(survey, user):
    """The analyses `user` works in as a member, coding or reading (for the link to them on the results page)."""
    return [p for p in projects(survey) if memberships(p, user)]


def may_code(access):
    """Whether this interviewer link has the right "darf kodieren" (its own interviews or all)."""
    return access is not None and access.may_code in (InterviewerAccess.CODE_OWN, InterviewerAccess.CODE_ALL)


CODERS_ALL, CODERS_SELECTED = "all", "selected"


def coder_mode(project):
    """Who of the interviewer links with the right codes in `project`: "all" (the default) or "selected" (those with
    a row). An analysis of before without the setting, with links ticked, keeps exactly them (Ralf 2026-10-28)."""
    mode = (project.settings or {}).get("interviewers")
    if mode in (CODERS_ALL, CODERS_SELECTED):
        return mode
    ticked = db.session.scalar(db.select(CodingMember.id).filter_by(project_id=project.id, kind=CodingMember.INTERVIEWER).limit(1))
    return CODERS_SELECTED if ticked else CODERS_ALL


def interviewer_codes_in(project, access):
    """Whether this interviewer link codes in `project`: it has the right, and all with it code there or it is
    ticked."""
    if not may_code(access) or access.survey_id != project.survey_id:
        return False
    return coder_mode(project) == CODERS_ALL or interviewer_member(project, access) is not None


def interviewer_projects(survey, access):
    """The analyses this interviewer link codes in: it has the right and is assigned to them (or all with it are)."""
    if not may_code(access):
        return []
    ids = set(db.session.scalars(db.select(CodingMember.project_id).filter_by(kind=CodingMember.INTERVIEWER, access_id=access.id)))
    return [p for p in projects(survey) if p.id in ids or coder_mode(p) == CODERS_ALL]


def _clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def _text(value, limit=TEXT_MAX):
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


def new_guid():
    return str(uuid.uuid4()).upper()


def create_project(survey, name, question="", start="guide", blocks=None, copy_of=None, by=None):
    """A new analysis; returns (project, problem). start: "guide" (with `blocks`, the ids of the Themenblöcke to take,
    None = all), "empty" or "copy" (of the analysis `copy_of`). The caller commits."""
    name = _clean(name, NAME_MAX)
    if not name:
        return None, de_en("Bitte einen Namen angeben.", "Please enter a name.")
    if any(p.name.casefold() == name.casefold() for p in projects(survey)):
        return None, de_en("Eine Auswertung „{name}“ gibt es schon.", "There is already an analysis “{name}”.", name=name)
    if len(projects(survey)) >= MAX_PROJECTS:
        return None, de_en("Höchstens {n} Auswertungen je Leitfaden.", "At most {n} analyses per guide.", n=MAX_PROJECTS)
    source = None
    if start == "copy":
        source = db.session.get(CodingProject, copy_of) if isinstance(copy_of, int) else None
        if source is None or source.survey_id != survey.id:
            return None, de_en("Bitte die Auswertung wählen, die kopiert wird.", "Please choose the analysis to copy.")
    elif start not in ("guide", "empty"):
        return None, de_en("Bitte wählen, womit die Auswertung beginnt.", "Please choose what the analysis starts with.")
    project = CodingProject(survey_id=survey.id, name=name, question=_text(question, QUESTION_MAX),
                            visibility=source.visibility if source else CodingProject.ALL,
                            mains_fixed=source.mains_fixed if source else False,
                            created_by_id=getattr(by, "id", None), created_by_name=(getattr(by, "name", "") or "")[:200])
    db.session.add(project)
    db.session.flush()
    who = _user_actor("team", by) if by is not None and getattr(by, "id", None) else Actor("team", "", "")
    if start == "guide":
        from_guide(survey, project, blocks, who)
    elif start == "copy":
        copy_categories(source, project, who)
    return project, None


def from_guide(survey, project, block_ids, who):
    """Themenblöcke as main categories, their Leitfragen as subcategories (the narrative prompt, the definition and
    delimitation the AI assistant proposed and the researchers kept, and the content aspects as the definition), with
    the GUIDs of the guide's codebook (app/qdc.py). Unterfragen and tasks stay out: they belong to their Leitfrage."""
    from app import qdc
    from app.interview import base as interview
    from app.items.base import plain

    lang = survey.default_language
    wanted = None if block_ids is None else {int(b) for b in block_ids}
    for n, block in enumerate(interview.guide_blocks(survey)):
        if wanted is not None and block.id not in wanted:
            continue
        colour = qdc.COLOURS[n % len(qdc.COLOURS)]
        main = _add(project, who, CodingCategory.MAIN, qdc._name(block.title(lang), f"Themenblock {n + 1}"), "", "",
                    guid=qdc._guid(survey, "block", block.id), source=f"block:{block.id}", colour=colour, event=False)
        for item, leitfrage in interview.outline(block):
            if item.type != "guide_question" or leitfrage is not None:
                continue
            text = qdc.leitfrage_description(item, lang)
            aspects = [t for _rid, t in item.kind.rows(item, "aspects", lang)]
            if aspects:
                text += ("\n\n" if text else "") + de_en("Inhaltliche Aspekte: ", "Content aspects: ") + "; ".join(plain(a) for a in aspects)
            delimit = ((item.config or {}).get("category") or {}).get("delimit") or ""
            _add(project, who, CodingCategory.SUB, qdc._name(item.text("question", lang), item.code), text[:TEXT_MAX],
                 delimit[:TEXT_MAX], parent=main, guid=qdc._guid(survey, "item", item.id), source=f"item:{item.id}",
                 colour=colour, event=False)


def copy_categories(source, project, who):
    """The live categories of `source` into `project`, with their GUIDs (the same category in another analysis) and
    their authors; the history stays with `source`."""
    ids = {}
    mains, candidates = tree(source)
    for main, below in mains:
        ids[main.id] = _copy(main, project, None)
        for cat in below:  # depth first: the one above is always copied before
            if cat.parent_id in ids:
                ids[cat.id] = _copy(cat, project, ids[cat.parent_id])
    for cat in candidates:
        ids[cat.id] = _copy(cat, project, None)


def _copy(cat, project, parent_id):
    new = CodingCategory(project_id=project.id, parent_id=parent_id, kind=cat.kind, guid=cat.guid, source=cat.source,
                         name=cat.name, definition=cat.definition, delimitation=cat.delimitation, colour=cat.colour,
                         position=cat.position, author_key=cat.author_key, author_id=cat.author_id,
                         author_name=cat.author_name, created_at=cat.created_at)
    db.session.add(new)
    db.session.flush()
    return new.id


def change_settings(project, name, question, own_only, mains_fixed, switches):
    """The settings of an analysis: name, research question, whether members see only their own interviews,
    "Hauptkategorien festgelegt", and the switches a form sent (`switches`: {"guarded": bool, ...}; a form of
    before without a switch leaves it as it is)."""
    project.name = name
    project.question = question
    project.visibility = CodingProject.OWN if own_only else CodingProject.ALL
    project.mains_fixed = mains_fixed
    if switches:
        project.settings = {**(project.settings or {}), **switches}
    project.updated_at = utcnow()


def delete_project(project):
    """An analysis with its categories, history, members and memos (its codings in the interviews: stage 2)."""
    from app.models import CodingKey, CodingMemo

    for model in (CodingCategory, CodingEvent, CodingMember, CodingMemo, CodingKey):
        db.session.execute(db.delete(model).where(model.project_id == project.id))
    db.session.delete(project)


def forget_survey(survey_id):
    """Everything of the analyses of a guide that goes (lifecycle.delete)."""
    from app.models import CodingKey, CodingMemo

    ids = list(db.session.scalars(db.select(CodingProject.id).filter_by(survey_id=survey_id)))
    if ids:
        for model in (CodingCategory, CodingEvent, CodingMember, CodingMemo, CodingKey):
            db.session.execute(db.delete(model).where(model.project_id.in_(ids)))
        db.session.execute(db.delete(CodingProject).where(CodingProject.id.in_(ids)))


# --- which interviews ----------------------------------------------------------------------------------------------


def _group_users(group_ids):
    from app.models import WorkGroupMember

    if not group_ids:
        return set()
    return set(db.session.scalars(db.select(WorkGroupMember.user_id).where(WorkGroupMember.group_id.in_(group_ids),
                                                                           WorkGroupMember.user_id.is_not(None))))


def scope(who):
    """(user ids, interviewer link ids) whose interviews count as the actor's own."""
    users, accesses = set(), set()
    for row in who.members:
        if row.kind == CodingMember.PERSON and row.user_id:
            users.add(row.user_id)
        accesses |= {int(a) for a in (row.access_ids or []) if is_whole(str(a))}
    users |= _group_users([r.group_id for r in who.members if r.kind == CodingMember.GROUP])
    return users, accesses


def sees(project, who, row):
    """Whether the actor sees the real interview `row` of the guide in `project`: the rule of interviews() for one
    row, without loading all of them (a coding, a removed coding, a suggestion: each checked its one interview against
    the list of all, the whole project out of the database per click; performance audit 2026-11-11)."""
    if row is None or row.survey_id != project.survey_id or row.interview is None or row.is_preview             or row.source != "real":
        return False
    meta = row.interview or {}
    if who.kind == "interviewer":
        member = who.members[0] if who.members else None
        if who.access.may_code == InterviewerAccess.CODE_ALL:
            if project.visibility == CodingProject.ALL:
                return True
            mine = {who.access.id} | {int(a) for a in ((member.access_ids if member is not None else None) or [])
                                       if is_whole(str(a))}
            return meta.get("access") in mine
        return meta.get("access") == who.access.id
    if who.team or project.visibility == CodingProject.ALL:
        return True
    users, accesses = scope(who)
    return meta.get("by") in users or meta.get("access") in accesses


def anchors_hidden(project, who):
    """The ids of the categories whose anchor example stands in an interview `who` does not see (an interviewer link
    with "eigene Interviews", a member with "jede Gruppe ihre eigenen"): they read the quote, it belongs to the
    category system, but not where it stands (interview and position; Ralf 2026-11-20, audit). Nobody for the team."""
    from app.models import Response

    if who is None or who.team:
        return set()
    out = set()
    for cat in live(project):
        anchor = cat.anchor or {}
        if anchor.get("quote") and not sees(project, who, db.session.get(Response, anchor.get("interview") or 0)):
            out.add(cat.id)
    return out


def _real_interviews(survey):
    """interview_data.interviews(survey, "real"), once per GET request: the coding pages asked for it up to nine
    times per page (performance audit 2026-11-11). Not kept for a POST, which may add or change interviews."""
    from flask import g, has_request_context, request

    from app.interview import data as interview_data

    if not has_request_context() or request.method != "GET":
        return list(interview_data.interviews(survey, source="real"))
    kept = g.setdefault("_tc_interviews", {})
    if survey.id not in kept:
        kept[survey.id] = list(interview_data.interviews(survey, source="real"))
    return list(kept[survey.id])


def interviews(project, who):
    """The real interviews of the guide the actor sees in `project` (E3). An interviewer link with the right "eigene"
    sees its own ones, also after "Transkript geprüft"; with "alle" what a coding link sees: all of them, with "jede
    Gruppe ihre eigenen" its own ones (and those its row names). Read only, for coding. The team sees all
    (the rule for one row: sees)."""
    survey = db.session.get(Survey, project.survey_id)
    rows = _real_interviews(survey)
    if who.kind == "interviewer":
        row = who.members[0] if who.members else None
        if who.access.may_code == InterviewerAccess.CODE_ALL:
            if project.visibility == CodingProject.ALL:
                return rows
            mine = {who.access.id} | {int(a) for a in ((row.access_ids if row is not None else None) or []) if is_whole(str(a))}
            return [r for r in rows if (r.interview or {}).get("access") in mine]
        return [r for r in rows if (r.interview or {}).get("access") == who.access.id]
    if who.team or project.visibility == CodingProject.ALL:
        return rows
    users, accesses = scope(who)
    return [r for r in rows if (r.interview or {}).get("by") in users or (r.interview or {}).get("access") in accesses]


def has_transcript(row):
    return bool(((row.interview or {}).get("transcript") or {}).get("text"))


# --- the category system -------------------------------------------------------------------------------------------


def live(project):
    """The categories in use: not removed, not merged into another; in their order."""
    return list(db.session.scalars(db.select(CodingCategory).where(
        CodingCategory.project_id == project.id, CodingCategory.removed_at.is_(None), CodingCategory.merged_into.is_(None))
        .order_by(CodingCategory.position, CodingCategory.id)))


def tree(project):
    """[(main category, [everything below it, depth first])] and the candidates. A subcategory may stand under a main
    category or under another subcategory, down to MAX_DEPTH levels. Each category gets for the pages `level` (1: a
    main category or candidate), `path` (the names from its main category down, "A › B › C"), `rel` (the path below
    its main category), `anc` (the ids above it) and `kids` (how many stand directly below it)."""
    cats = live(project)
    below = {}
    for c in cats:
        if c.kind == CodingCategory.SUB:
            below.setdefault(c.parent_id, []).append(c)
    seen = set()

    def walk(cat, level, anc):
        out = []
        for k in below.get(cat.id, []):
            if k.id in seen:  # a loop in the data: shown once
                continue
            seen.add(k.id)
            k.level, k.path, k.anc = level, f"{cat.path} › {k.name}", anc + [cat.id]
            k.rel = k.name if level == 2 else f"{cat.rel} › {k.name}"
            k.kids = len(below.get(k.id, []))
            out.append(k)
            out.extend(walk(k, level + 1, k.anc))
        return out

    tops = [c for c in cats if c.kind != CodingCategory.SUB]
    for c in tops:
        c.level, c.path, c.rel, c.anc, c.kids = 1, c.name, "", [], len(below.get(c.id, []))
        seen.add(c.id)
    mains = [c for c in tops if c.kind == CodingCategory.MAIN]
    return [(m, walk(m, 2, [])) for m in mains], [c for c in tops if c.kind == CodingCategory.CANDIDATE]


def numbers(mains):
    """{category id: "1", "1.2", "1.2.3" ...} for the main categories of tree() and everything below them, numbered in
    their order down every level (candidates have none): the coding guide and the Excel export number alike."""
    out = {}
    for n, (main, subs) in enumerate(mains, 1):
        out[main.id] = str(n)
        count = {}
        for s in subs:
            count[s.parent_id] = count.get(s.parent_id, 0) + 1
            out[s.id] = f"{out.get(s.parent_id, out[main.id])}.{count[s.parent_id]}"
    return out


def in_order(mains, candidates):
    """Every category of tree() in the order of the category system (each main category followed by everything below
    it, depth first), then the candidates: for lists that show the whole system with numbers and indentation."""
    return [c for m, subs in mains for c in [m] + subs] + list(candidates)


def menu_groups(mains, candidates):
    """[(group label or None, [(id, label, level)])] for a drop-down of categories (Ralf 2026-11-20: flat menus mixed
    up the levels and the same name under two main categories): the whole system in its order, every category with
    its number (1, 1.2, 1.2.3) and its level for the indentation, the main categories unindented (no group heading
    of their own, which would repeat the main category's name); the candidates as a group of their own."""
    nums = numbers(mains)
    items = [(c.id, f"{nums.get(c.id, '')} {c.name}".strip(), getattr(c, "level", 1) or 1) for c in in_order(mains, [])]
    out = [(None, items)] if items else []
    if candidates:
        out.append((de_en("Kandidaten", "Candidates"), [(c.id, c.name, 1) for c in candidates]))
    return out


def branches(subs):
    """The categories below one main category as rows for the mutual check (Ralf 2026-11-20): [(head, below)], one
    row per category of the second level that has categories below it (head) with all of them (below, depth first);
    second-level categories without any below them that stand next to each other share one row (head None), so the
    page does not grow a row per single button."""
    out = []
    for s in subs:
        if s.level == 2:
            if s.kids:
                out.append((s, []))
            elif out and out[-1][0] is None:
                out[-1][1].append(s)
            else:
                out.append((None, [s]))
        elif out:
            out[-1][1].append(s)
    return out


def chain(cat, by_id):
    """The categories above `cat`, its main category last (empty for a main category or a candidate)."""
    out, seen = [], {cat.id}
    while cat.parent_id and cat.parent_id in by_id and cat.parent_id not in seen:
        cat = by_id[cat.parent_id]
        seen.add(cat.id)
        out.append(cat)
    return out


def top_of(cat, by_id):
    """The main category (or candidate) `cat` stands under, or itself."""
    above = chain(cat, by_id)
    return above[-1] if above else cat


def level_of(cat, by_id):
    return len(chain(cat, by_id)) + 1


def subtree(project, cat):
    """The ids of `cat` and of everything below it."""
    below = {}
    for c in live(project):
        if c.parent_id:
            below.setdefault(c.parent_id, []).append(c.id)
    out, todo = set(), [cat.id]
    while todo:
        cid = todo.pop()
        if cid in out:
            continue
        out.add(cid)
        todo.extend(below.get(cid, []))
    return out


def height(project, cat):
    """How many levels `cat` spans with everything below it (1: nothing below)."""
    below = {}
    for c in live(project):
        if c.parent_id:
            below.setdefault(c.parent_id, []).append(c.id)

    def h(cid, seen):
        kids = [k for k in below.get(cid, []) if k not in seen]
        return 1 + max([h(k, seen | {k}) for k in kids] or [0])

    return h(cat.id, {cat.id})


def _key(name):
    return " ".join(name.casefold().split())


def similar(project, name, limit=5):
    """Categories whose name (or a former name) is like `name`, most alike first: [(category, score)]."""
    wanted = _key(name)
    if len(wanted) < 2:
        return []
    found = []
    for cat in live(project):
        best = 0.0
        for other in [cat.name] + list(cat.former_names or []):
            other = _key(other)
            score = difflib.SequenceMatcher(None, wanted, other).ratio()
            if wanted in other or other in wanted:
                score = max(score, 0.8)
            if set(wanted.split()) & set(other.split()):
                score = max(score, 0.65)
            best = max(best, score)
        if best >= SIMILAR:
            found.append((cat, best))
    return sorted(found, key=lambda f: -f[1])[:limit]


def guarded(project):
    """"Fremde Kategorien verschieben und zusammenführen nur Team und Autor" (a setting of the analysis, off by
    default; Ralf 2026-10-29): then the others propose moving and merging, as they propose changes."""
    return bool((project.settings or {}).get("guarded"))


def coders_decide(project):
    """"Kodierende entscheiden über Änderungen mit" (a setting of the analysis, off by default; Ralf 2026-12-01): then
    the author of a category decides on proposals for it, and whoever has passages in a changed one answers "Passt" or
    takes them out. Off: the team decides, the others see what changed as information."""
    return bool((project.settings or {}).get("coders_decide"))


def coder_exports(project):
    """"Interviewende dürfen auch Excel, CSV, .qdc und .qdpx herunterladen" (a setting of the analysis, off by default;
    Ralf 2026-11-19): then interviewer links with the right to code get the downloads the team has, holding only the
    interviews and passages they see on the page."""
    return bool((project.settings or {}).get("coder_exports"))


def coder_names_hidden(project):
    """"Namen der Kodierenden in diesen Downloads ausblenden" (on by default): the interviewers' downloads then name
    "Kodierende 1, 2, …" instead of the people who coded."""
    return (project.settings or {}).get("coder_names_hidden", True) is not False


def may_export(project, who):
    """Whether `who` downloads Excel, CSV, .qdc and .qdpx of the analysis: the team, an interviewer link with the
    setting coder_exports. Never a reader: the coding guide and the diagram only."""
    return who.team or (who.kind == "interviewer" and coder_exports(project))


def own_or_team(cat, who):
    return who.team or (bool(cat.author_key) and cat.author_key == who.key)


def may_create_main(project, who):
    return who.team or not (project.mains_fixed or who.reads)


def may_edit(project, cat, who):
    """Change or remove directly: the team always; with "Hauptkategorien festgelegt" no one else a main category;
    otherwise the author of the entry. Never a reader."""
    if who.team:
        return True
    if who.reads:
        return False
    if cat.kind == CodingCategory.MAIN and project.mains_fixed:
        return False
    return bool(cat.author_key) and cat.author_key == who.key


def may_decide(project, cat, who, event):
    """Whether `who` takes on or declines the proposal `event`: the team; with `coders_decide` also whoever may change
    the category, but not its removal with the passages of others, which is the team's."""
    return who.team or (coders_decide(project) and may_edit(project, cat, who) and not (event.data or {}).get("remove"))


def resolver(project):
    """category id -> the live category its codings count for now: itself, or, after merging, the category it was
    merged into (followed along a chain); None for a removed one. The codings keep the id they were made with
    (Response.interview["codings"]), so that undoing a merge and taking one's passages out need no rewrite of
    every interview."""
    rows = {c.id: c for c in db.session.scalars(db.select(CodingCategory).filter_by(project_id=project.id))}

    def resolve(cat_id):
        seen = set()
        while cat_id in rows and cat_id not in seen:
            seen.add(cat_id)
            cat = rows[cat_id]
            if cat.merged_into is None:
                return None if cat.removed_at is not None else cat_id
            cat_id = cat.merged_into
        return None

    return resolve


def passages_in(project, cat_id, key=""):
    """(coded passages that count for the category, of them by someone else than the actor `key`), over all interviews
    (Response.interview["codings"]), merged ones included."""
    survey = db.session.get(Survey, project.survey_id)
    from app.interview import data as interview_data

    resolve = resolver(project)
    by = [c.get("by") for r in interview_data.interviews(survey) for c in ((r.interview or {}).get("codings") or [])
          if c.get("project") == project.id and resolve(c.get("cat")) == cat_id]
    return len(by), sum(1 for b in by if not key or b != key)


def uses(project, cat_id):
    return passages_in(project, cat_id)[0]


def _state(cat):
    return {"name": cat.name, "definition": cat.definition, "delimitation": cat.delimitation, "kind": cat.kind,
            "colour": cat.colour or "", "removed": cat.removed_at is not None}


def _event(project, who, kind, cat=None, data=None, reason="", status="", reply_to=None, merge=None):
    event = CodingEvent(project_id=project.id, category_id=getattr(cat, "id", None), kind=kind, data=data,
                        reason=_text(reason, 1000), status=status, reply_to=reply_to, actor_key=who.key,
                        actor_id=who.user_id, actor_name=who.name[:200], merge=merge)
    db.session.add(event)
    project.updated_at = utcnow()
    return event


def siblings_of(project, parent_id, sub):
    """The categories directly under `parent_id` (None: the main categories and candidates), in their order; `sub`
    says whether subcategories are meant (the same sibling groups as reorder)."""
    return [c for c in live(project) if c.parent_id == parent_id and (c.kind == CodingCategory.SUB) == sub]


def sibling_lists(project):
    """For "Einordnen nach …" in the dialog "Neue Kategorie": {"main": [[id, name]], "candidate": [...], "<id>": [...]
    the subcategories directly under that category}, each in its order."""
    out = {"main": [], "candidate": []}
    for c in live(project):
        out.setdefault(str(c.parent_id) if c.kind == CodingCategory.SUB else c.kind, []).append([c.id, c.name])
    return out


def after_value(raw):
    """"Einordnen nach …" as the dialogs send it: "start", the id of a sibling, or None for the end."""
    raw = str(raw if raw is not None else "").strip()
    return "start" if raw == "start" else int(raw) if is_whole(raw) else None


def _place(project, cat, after):
    """Put a new `cat` among its siblings: directly after the sibling `after` (an id), at the start ("start") or at the
    end (None; also for an id that is no sibling, e.g. from a list that changed meanwhile). The siblings keep their
    positions in the new order, as reorder does (Ralf 2026-10-30)."""
    if after is None:
        return
    group = siblings_of(project, cat.parent_id, cat.kind == CodingCategory.SUB)
    rest = [c for c in group if c.id != cat.id]
    if after == "start":
        at = 0
    else:
        at = next((n + 1 for n, c in enumerate(rest) if c.id == after), len(rest))
    slots = sorted(c.position for c in group)
    for c, p in zip(rest[:at] + [cat] + rest[at:], slots):
        c.position = p


def _add(project, who, kind, name, definition, delimitation, parent=None, guid=None, source=None, colour="", event=True,
         after=None):
    position = (db.session.scalar(db.select(db.func.max(CodingCategory.position)).filter_by(project_id=project.id)) or 0) + 1
    cat = CodingCategory(project_id=project.id, parent_id=getattr(parent, "id", None), kind=kind, guid=guid or new_guid(),
                         source=source, name=name, definition=definition, delimitation=delimitation,
                         colour=colour or getattr(parent, "colour", "") or "", position=position, author_key=who.key,
                         author_id=who.user_id, author_name=who.name[:200])
    db.session.add(cat)
    db.session.flush()
    _place(project, cat, after)
    if event:
        _event(project, who, "created", cat, {"after": _state(cat)})
    return cat


def add_category(project, who, kind, name, definition, parent=None, guid=None, colour=""):
    """A category read from a file (app/transcript_coding/qdc_import.py), without an event of its own: the analysis
    is new. The caller commits."""
    return _add(project, who, kind, name, definition, "", parent=parent, guid=guid, colour=colour, event=False)


def create(project, who, kind, name, definition="", delimitation="", parent_id=None, after=None):
    """A new category; returns (category, problem). Whoever may not add a main category adds a candidate instead.
    `after` places it among its siblings ("Einordnen nach …", _place); "Rückgängig" takes it out again, and the others
    keep their order."""
    name, definition, delimitation = _clean(name, NAME_MAX), _text(definition), _text(delimitation)
    if kind not in (CodingCategory.MAIN, CodingCategory.SUB, CodingCategory.CANDIDATE):
        abort(400)
    if kind == CodingCategory.MAIN and not may_create_main(project, who):
        kind = CodingCategory.CANDIDATE
    if not name:
        return None, de_en("Bitte einen Namen angeben.", "Please enter a name.")
    parent = None
    if kind == CodingCategory.SUB:
        parent = db.session.get(CodingCategory, parent_id) if isinstance(parent_id, int) else None
        if (parent is None or parent.project_id != project.id or parent.kind not in (CodingCategory.MAIN, CodingCategory.SUB)
                or parent.removed_at is not None or parent.merged_into is not None):
            return None, de_en("Bitte die übergeordnete Kategorie wählen.", "Please choose the category above.")
        if level_of(parent, {c.id: c for c in live(project)}) >= MAX_DEPTH:
            return None, de_en("Tiefer als {n} Ebenen geht es nicht.", "It does not go deeper than {n} levels.", n=MAX_DEPTH)
    siblings = [c for c in live(project) if (c.parent_id == getattr(parent, "id", None)) and
                (c.kind == CodingCategory.SUB) == (kind == CodingCategory.SUB)]
    if any(_key(c.name) == _key(name) for c in siblings):
        return None, de_en("„{name}“ gibt es hier schon.", "“{name}” already exists here.", name=name)
    if len(live(project)) >= MAX_CATEGORIES:
        return None, de_en("Höchstens {n} Kategorien je Auswertung.", "At most {n} categories per analysis.", n=MAX_CATEGORIES)
    return _add(project, who, kind, name, definition, delimitation, parent=parent, after=after), None


FIELDS = ("name", "definition", "delimitation")
# the colours to pick for a category in "Bearbeiten" (Ralf 2026-11-20): those of the Themenblöcke (app/qdc.py) and
# three more; "" for a subcategory means "wie darüber" (it takes the colour of what stands above it)
CAT_COLOURS = qdc.COLOURS + ("#E69F00", "#CC79A7", "#5F5E59")
CAT_COLOUR_NAMES = {"#8A4B14": ("Braun", "Brown"), "#2957A4": ("Blau", "Blue"), "#1F6B2A": ("Grün", "Green"),
                    "#7A3FD1": ("Violett", "Violet"), "#B3261E": ("Rot", "Red"), "#0B6E86": ("Petrol", "Teal"),
                    "#7A5B00": ("Ocker", "Ochre"), "#E69F00": ("Orange", "Orange"), "#CC79A7": ("Rosa", "Pink"),
                    "#5F5E59": ("Grau", "Grey")}


def colour_name(colour):
    pair = CAT_COLOUR_NAMES.get((colour or "").upper())
    return de_en(*pair) if pair else colour


def _values(form):
    out = {"name": _clean(form.get("name"), NAME_MAX), "definition": _text(form.get("definition")),
           "delimitation": _text(form.get("delimitation"))}
    if "colour" in form:  # only the form of "Bearbeiten" has it; a proposal does not
        out["colour"] = (form.get("colour") or "").upper()
    return out


def change(project, cat, who, values, merge=None):
    """Name, definition and delimitation of a category the actor may edit; returns a problem or None. The saves of one
    visit to a field are one entry of the history (`merge`)."""
    if not may_edit(project, cat, who):
        return de_en("Diese Kategorie ändern nur {who}; Sie können eine Änderung vorschlagen.",
                     "Only {who} change this category; you can propose a change.",
                     who=de_en("die Forschenden des Leitfadens", "the researchers of the guide") if cat.kind == CodingCategory.MAIN and project.mains_fixed
                     else de_en("die Person, die sie angelegt hat, und die Forschenden", "the person who created it and the researchers"))
    values = {k: v for k, v in values.items() if k in FIELDS + ("colour",)}
    if "colour" in values and values["colour"] not in CAT_COLOURS + (cat.colour.upper() if cat.colour else "",) + (
            ("",) if cat.kind == CodingCategory.SUB else ()):
        return de_en("Diese Farbe gibt es nicht.", "There is no such colour.")
    if "name" in values and not values["name"]:
        return de_en("Bitte einen Namen angeben.", "Please enter a name.")
    if "name" in values and _key(values["name"]) != _key(cat.name):
        siblings = [c for c in live(project) if c.id != cat.id and c.parent_id == cat.parent_id
                    and (c.kind == CodingCategory.SUB) == (cat.kind == CodingCategory.SUB)]
        if any(_key(c.name) == _key(values["name"]) for c in siblings):
            return de_en("„{name}“ gibt es hier schon.", "“{name}” already exists here.", name=values["name"])
    before = _state(cat)
    old = colour_of(project, cat)
    for k, v in values.items():
        setattr(cat, k, v)
    if _state(cat) == before:
        return None
    # what stands below and had the old colour (taken over when it was made) follows the new one; "Rückgängig" gives
    # them their old colour back with this category's (Ralf 2026-11-20)
    below = subtree(project, cat) - {cat.id} if before["colour"] != (cat.colour or "") and old else set()
    kids = [c for c in live(project) if c.id in below and (c.colour or "").upper() == old.upper()]
    for c in kids:
        c.colour = ""
    if _key(before["name"]) != _key(cat.name) and before["name"] not in (cat.former_names or []):
        cat.former_names = (cat.former_names or []) + [before["name"]]  # found again under its old name (similar)
    cat.updated_at = utcnow()
    last = _last(project, cat.id)
    if merge and last is not None and last.kind == "changed" and last.merge == merge and last.actor_key == who.key:
        last.data = {**(last.data or {}), "after": _state(cat),
                     "kids": {**((last.data or {}).get("kids") or {}), **{str(c.id): old for c in kids}}}
        last.at = utcnow()
    else:
        _event(project, who, "changed", cat, {"before": before, "after": _state(cat), "kids": {str(c.id): old for c in kids}},
               merge=merge)
    return None


def colour_of(project, cat, cats=None):
    """The colour a category is drawn in: its own, else that of the nearest category above it with one."""
    cats = cats if cats is not None else {c.id: c for c in live(project)}
    seen = set()
    while cat is not None and cat.id not in seen:
        if cat.colour:
            return cat.colour
        seen.add(cat.id)
        cat = cats.get(cat.parent_id)
    return ""


def _last(project, cat_id):
    # the answers to a proposal change nothing themselves, nor do "Passt", a comment, a passage moved to the category
    # or new limits of a passage
    return db.session.scalar(db.select(CodingEvent).filter_by(project_id=project.id, category_id=cat_id)
                             .where(CodingEvent.kind.not_in(("proposal", "accepted", "declined", "recoded", "resized", "fits", "comment")))
                             .order_by(CodingEvent.id.desc()).limit(1))


def _has_kids(project, cat):
    return any(c.parent_id == cat.id for c in live(project))


def _kids_first():
    return de_en("Erst die Unterkategorien entfernen oder verschieben.", "Remove or move the subcategories first.")


def remove(project, cat, who, passages=False):
    """Remove a category without subcategories; one with coded passages only with `passages` (the dialog asks first).
    The passages stay stored with the category's id, hidden (resolver), and come back with it. With passages of others
    only the team removes; the author proposes it (propose_remove). Returns a problem or None."""
    if not may_edit(project, cat, who):
        return de_en("Diese Kategorie entfernen nur die Forschenden oder wer sie angelegt hat.",
                     "Only the researchers or whoever created it remove this category.")
    if _has_kids(project, cat):
        return _kids_first()
    n, others = passages_in(project, cat.id, who.key)
    if n and not passages:
        return de_en("Mit „{name}“ sind Stellen kodiert: erst zusammenführen oder verschieben.",
                     "Passages are coded with “{name}”: merge or move them first.", name=cat.name)
    if others and not who.team:
        return de_en("Darin stehen Stellen anderer: Nur das Team entfernt sie.",
                     "It holds passages of others: only the team removes it.")
    from app.transcript_coding.review import _merged_ids

    ids = _merged_ids(project, cat.id)  # before it is removed: the category and all merged into it, as made
    before = _state(cat)
    cat.removed_at = cat.updated_at = utcnow()
    _event(project, who, "removed", cat, {"before": before, "after": _state(cat), "ids": sorted(ids), "passages": n})
    return None


def propose_remove(project, cat, who, reason=""):
    """The author of a category with passages of others proposes to remove it; the team decides."""
    if who.team or not may_edit(project, cat, who):
        abort(403)
    if _has_kids(project, cat):
        return _kids_first()
    if open_proposals(project, cat.id, who.key):
        return de_en("Sie haben hier schon einen offenen Vorschlag.", "You already have an open proposal here.")
    _event(project, who, "proposal", cat, {"remove": True}, reason=" ".join(str(reason or "").split()), status="open")
    return None


def beside(project, cat):
    """The id to show once `cat` is gone: the sibling before it, else the category above it, else None."""
    ids = [c.id for c in siblings_of(project, cat.parent_id, cat.kind == CodingCategory.SUB)]
    at = ids.index(cat.id) if cat.id in ids else 0
    return ids[at - 1] if at else cat.parent_id


def may_move(project, cat, who):
    """Moving: a subcategory anyone in the analysis may hang elsewhere, also under another main category; the main
    level (making something a main category, putting a main category below another) is the team's while the main
    categories are fixed, else also the author's (Ralf 2026-10-28)."""
    if who.reads:
        return False
    if cat.kind == CodingCategory.SUB:
        return not guarded(project) or own_or_team(cat, who)
    return who.team or (not project.mains_fixed and may_edit(project, cat, who))


def may_propose_move(project, cat, who):
    """With the setting `guarded`: someone else's subcategory is moved by proposing it."""
    return cat.kind == CodingCategory.SUB and guarded(project) and not who.reads and not own_or_team(cat, who)


def drop_data(project, who, mains, candidates):
    """What the page's script needs to offer "unterhängen" and "zusammenführen" after a drop, with the rules of move()
    and may_merge(): the categories with kind, level, what stands above, may_move, and the texts for the dialog."""
    from app.transcript_coding.review import stats

    st = stats(project, who)
    cats = {}
    for c in [c for m, below in mains for c in [m] + below] + list(candidates):
        cats[str(c.id)] = {"id": c.id, "name": c.name, "kind": c.kind, "level": c.level, "anc": c.anc, "parent": c.parent_id,
                           "definition": c.definition, "delimitation": c.delimitation,
                           "anchor": (c.anchor or {}).get("quote", ""), "n": st.get(c.id, {}).get("n", 0),
                           "move": may_move(project, c, who) or may_propose_move(project, c, who),
                           "propose": may_propose_move(project, c, who), "author": bool(c.author_key) and c.author_key == who.key}
    return {"cats": cats, "team": who.team, "fixed": bool(project.mains_fixed), "max": MAX_DEPTH,
            "may_main": may_create_main(project, who), "guarded": guarded(project)}


def move_targets(project, cat, who, mains):
    """[(id, path)] where `cat` may be hung: not under itself or what stands below it, not deeper than MAX_DEPTH,
    not where it stands; (None, …) first for "as a main category" where allowed. `mains` from tree()."""
    flat = [c for m, below in mains for c in [m] + below]
    mine = [c for c in flat if c.id == cat.id or cat.id in c.anc]
    span = (max(c.level for c in mine) - getattr(cat, "level", 1) + 1) if mine else 1
    out = []
    if cat.kind != CodingCategory.MAIN and may_create_main(project, who):
        out.append((None, de_en("— als Hauptkategorie —", "— as a main category —")))
    for c in flat:
        if c.id == cat.id or cat.id in c.anc or c.id == cat.parent_id or c.level + span > MAX_DEPTH:
            continue
        out.append((c.id, c.path))
    return out


def move(project, cat, who, parent_id):
    """Hang `cat` with everything below it under the category `parent_id` (None: as a main category). One step in the
    history ("moved"), to be taken back; whoever has passages in it sees it (review.notices).
    Returns a problem or None."""
    cats = {c.id: c for c in live(project)}
    if cat.id not in cats:
        abort(404)
    parent = cats.get(parent_id) if parent_id is not None else None
    if parent_id is not None and (parent is None or parent.kind == CodingCategory.CANDIDATE):
        return de_en("Bitte die Kategorie wählen, unter die sie kommt.", "Please choose the category to put it under.")
    if parent is None and cat.kind == CodingCategory.MAIN:
        return de_en("„{name}“ ist schon eine Hauptkategorie.", "“{name}” is already a main category.", name=cat.name)
    if parent is not None and parent.id == cat.parent_id:
        return de_en("„{name}“ steht schon dort.", "“{name}” already stands there.", name=cat.name)
    if not may_move(project, cat, who) or (parent is None and not may_create_main(project, who)):
        return de_en("Hauptkategorien ändern nur die Forschenden.", "Only the researchers change main categories.")
    below = subtree(project, cat)
    if parent is not None and parent.id in below:
        return de_en("Nicht unter sich selbst oder etwas, das darunter steht.", "Not under itself or something below it.")
    if parent is not None and level_of(parent, cats) + height(project, cat) > MAX_DEPTH:
        return de_en("Dann stünde etwas tiefer als {n} Ebenen.", "Something would then stand deeper than {n} levels.", n=MAX_DEPTH)
    new_kind = CodingCategory.SUB if parent is not None else CodingCategory.MAIN
    siblings = [c for c in cats.values() if c.id != cat.id and c.parent_id == getattr(parent, "id", None) and
                (c.kind == CodingCategory.SUB) == (new_kind == CodingCategory.SUB)]
    if any(_key(c.name) == _key(cat.name) for c in siblings):
        return de_en("Dort gibt es „{name}“ schon.", "“{name}” already exists there.", name=cat.name)
    tree(project)  # paths for the history
    old = cats.get(cat.parent_id)
    before = {"parent": cat.parent_id, "kind": cat.kind, "name": cat.name, "where": getattr(old, "path", "") if old else ""}
    cat.parent_id, cat.kind = getattr(parent, "id", None), new_kind
    cat.updated_at = utcnow()
    from app.transcript_coding.review import affected

    _event(project, who, "moved", cat, {"before": before, "after": {"parent": cat.parent_id, "kind": cat.kind, "name": cat.name,
                                                                    "where": getattr(parent, "path", "") if parent else ""},
                                        "ids": sorted(below), "affected": affected(project, below, but=who.key)})
    return None


def _order_group(project, cat):
    """The categories `cat` is ordered among (reorder): those under the same one, or the main categories and candidates."""
    return [c for c in live(project) if c.parent_id == cat.parent_id and
            (c.kind == CodingCategory.SUB) == (cat.kind == CodingCategory.SUB)]


def before_for(project, cat, after):
    """"Einordnen" in the fold "Bearbeiten" of a category (after_value: "start", the id of a sibling, None for the end)
    as reorder() takes it: the sibling `cat` then stands before, None for the end. An id that is no sibling (a list
    that changed meanwhile) means the end, as in _place."""
    rest = [c for c in _order_group(project, cat) if c.id != cat.id]
    if after == "start":
        return rest[0].id if rest else None
    at = next((n + 1 for n, c in enumerate(rest) if c.id == after), len(rest))
    return rest[at].id if at < len(rest) else None


def reorder(project, cat, who, before_id):
    """Put `cat` among the categories under the same one (or the main categories) before `before_id`, at the end for
    None (dragging between siblings, Ralf 2026-10-28). One step in the history, to take back. Returns a problem or None."""
    if not may_move(project, cat, who):
        return de_en("Hauptkategorien ändern nur die Forschenden.", "Only the researchers change main categories.")
    siblings = _order_group(project, cat)
    if before_id is not None and before_id not in {c.id for c in siblings}:
        return de_en("Nur zwischen Kategorien derselben Ebene.", "Only between categories of the same level.")
    before = {c.id: c.position for c in siblings}
    rest = [c for c in siblings if c.id != cat.id]
    at = next((n for n, c in enumerate(rest) if c.id == before_id), len(rest))
    ordered = rest[:at] + [cat] + rest[at:]
    slots = sorted(c.position for c in siblings)  # the same positions, in the new order (others keep theirs)
    for c, p in zip(ordered, slots):
        c.position = p
    if all(before[c.id] == c.position for c in siblings):
        return None
    _event(project, who, "ordered", cat, {"before": {str(k): v for k, v in before.items()}, "after": {"name": cat.name}})
    return None


def propose(project, cat, who, values, reason=""):
    """A proposed change of name, definition or delimitation by someone who may not change the category directly."""
    values = {k: v for k, v in values.items() if k in FIELDS and v and v != getattr(cat, k)}
    if not values:
        return de_en("Der Vorschlag ändert nichts.", "The proposal changes nothing.")
    if open_proposals(project, cat.id, who.key):
        return de_en("Sie haben hier schon einen offenen Vorschlag.", "You already have an open proposal here.")
    _event(project, who, "proposal", cat, {"proposed": values, "before": {k: getattr(cat, k) for k in values}},
           reason=reason, status="open")
    return None


def propose_move(project, cat, who, parent_id, reason=""):
    """A proposed move of someone else's subcategory (setting `guarded`); the checks of move() first, so that only
    what could be done is proposed."""
    if open_proposals(project, cat.id, who.key):
        return de_en("Sie haben hier schon einen offenen Vorschlag.", "You already have an open proposal here.")
    cats = {c.id: c for c in live(project)}
    parent = cats.get(parent_id) if parent_id is not None else None
    if parent is None or parent.kind == CodingCategory.CANDIDATE or parent.id == cat.parent_id:
        return de_en("Bitte die Kategorie wählen, unter die sie kommt.", "Please choose the category to put it under.")
    if parent.id in subtree(project, cat):
        return de_en("Nicht unter sich selbst oder etwas, das darunter steht.", "Not under itself or something below it.")
    if level_of(parent, cats) + height(project, cat) > MAX_DEPTH:
        return de_en("Dann stünde etwas tiefer als {n} Ebenen.", "Something would then stand deeper than {n} levels.", n=MAX_DEPTH)
    tree(project)
    _event(project, who, "proposal", cat, {"move": {"parent": parent.id, "where": getattr(parent, "path", parent.name)}},
           reason=reason, status="open")
    return None


def propose_merge(project, source, target, who, reason="", values=None):
    """A proposed merge of someone else's subcategory into another one (setting `guarded`); the reason is optional."""
    if open_proposals(project, source.id, who.key):
        return de_en("Sie haben hier schon einen offenen Vorschlag.", "You already have an open proposal here.")
    keep = {k: str(v)[:4000] for k, v in (values or {}).items() if k in ("name", "definition", "delimitation", "anchor") and v}
    _event(project, who, "proposal", source, {"merge": {"target": target.id, "target_name": target.name, "values": keep}},
           reason=" ".join(str(reason or "").split())[:1000], status="open")
    return None


def move_ids(project, cat, who, mains, main=True):
    """move_targets() as the ids for data-tc-targets ("main": as a main category, left out without `main`); the page
    lists the categories once (template data-tc-move-options) and tc_picker.js fills each list from it."""
    return " ".join("main" if t is None else str(t) for t, _path in move_targets(project, cat, who, mains)
                    if t is not None or main)


def may_merge_some(cat, who, mains):
    """Whether "Zusammenführen mit …" has a target for `cat`: another subcategory not below it, or, for the team,
    another main category (which ones says the page's script, transcript_coding_drop.js; review.may_merge decides)."""
    if who.reads:
        return False
    if cat.kind == CodingCategory.SUB:
        return any(s.id != cat.id and cat.id not in s.anc for _m, subs in mains for s in subs)
    return who.team and any(m.id != cat.id for m, _subs in mains)


def open_proposals(project, cat_id=None, actor_key=None):
    query = db.select(CodingEvent).filter_by(project_id=project.id, kind="proposal", status="open")
    if cat_id is not None:
        query = query.filter_by(category_id=cat_id)
    if actor_key is not None:
        query = query.filter_by(actor_key=actor_key)
    return list(db.session.scalars(query.order_by(CodingEvent.id)))


def undoable(project, who):
    """The own last step that can still be taken back: one of UNDO_KINDS not taken back, after which nobody changed
    that category."""
    if not who.key:  # a reader has no steps
        return None
    for event in db.session.scalars(db.select(CodingEvent).filter_by(project_id=project.id, actor_key=who.key)
                                    .where(CodingEvent.kind.in_(UNDO_KINDS)).order_by(CodingEvent.id.desc()).limit(20)):
        if (event.data or {}).get("undone"):
            continue
        last = _last(project, event.category_id)
        return event if last is not None and last.id == event.id else None
    return None


def undo(project, who, event_id=None):
    """Take back the own last step (`undoable`; with `event_id` only if that is the one meant); returns a problem or
    None."""
    event = undoable(project, who)
    if event is not None and event_id is not None and event.id != event_id:
        return de_en("Seither gab es einen weiteren Schritt.", "There was another step since.")
    cat = db.session.get(CodingCategory, event.category_id) if event is not None and event.category_id else None
    if cat is None:
        return de_en("Nichts zum Zurücknehmen.", "Nothing to take back.")
    before = (event.data or {}).get("before")
    if event.kind == "ordered":  # the order of before among its siblings
        if not may_move(project, cat, who):
            return de_en("Hauptkategorien ändern inzwischen nur die Forschenden.", "Only the researchers change main categories now.")
        for cid, pos in (before or {}).items():
            c = db.session.get(CodingCategory, int(cid))
            if c is not None and c.project_id == project.id:
                c.position = pos
        event.data = {**(event.data or {}), "undone": True}
        _event(project, who, "undone", cat, {"after": _state(cat)}, reply_to=event.id)
        return None
    if event.kind == "moved":  # back where it stood, if that still works
        back = before.get("parent")
        cats = {c.id: c for c in live(project)}
        if before.get("kind") == CodingCategory.MAIN and not may_create_main(project, who) or not may_move(project, cat, who):
            return de_en("Hauptkategorien ändern inzwischen nur die Forschenden.", "Only the researchers change main categories now.")
        if back is not None and (back not in cats or back in subtree(project, cat)
                                 or level_of(cats[back], cats) + height(project, cat) > MAX_DEPTH):
            return de_en("Der alte Platz ist nicht mehr frei.", "The old place is no longer free.")
        cat.parent_id, cat.kind = back, before.get("kind")
        cat.updated_at = utcnow()
        event.data = {**(event.data or {}), "undone": True}
        _event(project, who, "undone", cat, {"after": _state(cat)}, reply_to=event.id)
        return None
    if not may_edit(project, cat, who):  # e.g. the main categories were fixed since
        return de_en("Diese Kategorie ändern inzwischen nur die Forschenden.", "Only the researchers change this category now.")
    if event.kind == "created":
        if uses(project, cat.id) or any(c.parent_id == cat.id for c in live(project)):
            return de_en("Die Kategorie wird schon genutzt.", "The category is already in use.")
        cat.removed_at = utcnow()
    elif event.kind == "removed":
        problem = put_back(project, cat)
        if problem:
            return problem
    else:
        for k in FIELDS + ("kind", "colour"):
            if k in before:  # entries from before 2026-11-20 have no colour
                setattr(cat, k, before[k])
        for cid, colour in ((event.data or {}).get("kids") or {}).items():
            kid = db.session.get(CodingCategory, int(cid))
            if kid is not None and kid.project_id == project.id and not kid.colour:
                kid.colour = colour
        cat.removed_at = utcnow() if before.get("removed") else None
    cat.updated_at = utcnow()
    event.data = {**(event.data or {}), "undone": True}
    _event(project, who, "undone", cat, {"after": _state(cat)}, reply_to=event.id)
    return None


def put_back(project, cat):
    """A removed category back where it stood, with its passages, under what its place was merged into meanwhile.
    Removing changed nothing but that it is gone, so it keeps what it holds now (a merge into it may have been taken
    back since). Returns a problem or None."""
    above = resolver(project)(cat.parent_id) if cat.parent_id else None
    parent = db.session.get(CodingCategory, above) if above else None
    if cat.parent_id and (parent is None or parent.kind == CodingCategory.CANDIDATE
                          or level_of(parent, {c.id: c for c in live(project)}) >= MAX_DEPTH):
        return de_en("Der alte Platz ist nicht mehr frei.", "The old place is no longer free.")
    if any(_key(c.name) == _key(cat.name) for c in siblings_of(project, above, cat.kind == CodingCategory.SUB)):
        return de_en("„{name}“ gibt es hier schon.", "“{name}” already exists here.", name=cat.name)
    cat.parent_id = above
    cat.removed_at = None
    cat.updated_at = utcnow()
    return None


def undo_label(event):
    if event is None:
        return ""
    name = ((event.data or {}).get("after") or {}).get("name") or ""
    return {"created": de_en("„{name}“ angelegt", "“{name}” created", name=name),
            "changed": de_en("„{name}“ geändert", "“{name}” changed", name=name),
            "removed": de_en("„{name}“ entfernt", "“{name}” removed", name=name),
            "promoted": de_en("„{name}“ übernommen", "“{name}” taken on", name=name),
            "moved": de_en("„{name}“ umgehängt", "“{name}” moved", name=name),
            "ordered": de_en("„{name}“ umsortiert", "“{name}” reordered", name=name)}.get(event.kind, "")


def history(project, limit=30):
    # "seen" only says what a person has read of the changes: nothing of the category system
    return list(db.session.scalars(db.select(CodingEvent).filter_by(project_id=project.id).where(CodingEvent.kind != "seen")
                                   .order_by(CodingEvent.id.desc()).limit(limit)))


def event_text(event, names):
    """One line of the history in words."""
    data = event.data or {}
    name = (data.get("after") or data.get("before") or {}).get("name") or names.get(event.category_id, "")
    return {"created": de_en("legt „{name}“ an", "creates “{name}”", name=name),
            "changed": de_en("ändert „{name}“", "changes “{name}”", name=name),
            "removed": (de_en_n(data["passages"], ("entfernt „{name}“ mit {n} Stelle", "entfernt „{name}“ mit {n} Stellen"),
                                ("removes “{name}” with {n} passage", "removes “{name}” with {n} passages"), name=name)
                        if data.get("passages") else de_en("entfernt „{name}“", "removes “{name}”", name=name))
            + (" (" + de_en("zurückgenommen", "taken back") + ")" if data.get("undone") else ""),
            "pair_ok": de_en("lässt „{a}“ und „{b}“ nebeneinander stehen („Passt so“)", "keeps “{a}” and “{b}” side by side (“Fine as is”)",
                             a=data.get("a_name") or "", b=data.get("b_name") or ""),
            "pair_open": de_en("zeigt „{a}“ und „{b}“ wieder als unscharfes Paar", "shows “{a}” and “{b}” as a blurring pair again",
                               a=data.get("a_name") or "", b=data.get("b_name") or ""),
            "restored": de_en("holt „{name}“ zurück", "restores “{name}”", name=name),
            "promoted": de_en("übernimmt „{name}“ als Hauptkategorie", "takes “{name}” on as a main category", name=name),
            "proposal": (de_en("schlägt vor, „{name}“ unter „{where}“ zu hängen", "proposes to put “{name}” under “{where}”",
                               name=name, where=(data.get("move") or {}).get("where", "")) if data.get("move") else
                         de_en("schlägt vor, „{name}“ mit „{target}“ zusammenzuführen", "proposes to merge “{name}” with “{target}”",
                               name=name, target=(data.get("merge") or {}).get("target_name", "")) if data.get("merge") else
                         de_en("schlägt vor, „{name}“ mit Stellen zu entfernen", "proposes to remove “{name}” with its passages", name=name)
                         if data.get("remove") else
                         de_en("schlägt eine Änderung an „{name}“ vor", "proposes a change to “{name}”", name=name)),
            "accepted": de_en("übernimmt den Vorschlag zu „{name}“", "takes on the proposal for “{name}”", name=name),
            "declined": de_en("lehnt den Vorschlag zu „{name}“ ab", "declines the proposal for “{name}”", name=name),
            "undone": de_en("nimmt den letzten Schritt an „{name}“ zurück", "takes back the last step on “{name}”", name=name),
            "ordered": de_en("sortiert „{name}“ um", "reorders “{name}”", name=name),
            "recoded": de_en("verschiebt eine Stelle ({where}) von „{a}“ nach „{b}“", "moves a passage ({where}) from “{a}” to “{b}”",
                             where=data.get("where") or "", a=data.get("from_name") or "", b=data.get("to_name") or "")
            + (" (" + de_en("zurückgenommen", "taken back") + ")" if data.get("undone") else ""),
            "resized": de_en("ändert die Grenzen einer Stelle ({where}) in „{name}“", "changes the limits of a passage ({where}) in “{name}”",
                             where=data.get("where") or "", name=data.get("name") or name)
            + (" (" + de_en("zurückgenommen", "taken back") + ")" if data.get("undone") else ""),
            "summarised": de_en("fasst {label} zu „{name}“ zusammen", "summarises {label} on “{name}”",
                                label=data.get("label") or "", name=name),
            "moved": (de_en("hängt „{name}“ unter „{where}“", "puts “{name}” under “{where}”", name=name, where=(data.get("after") or {}).get("where"))
                      if (data.get("after") or {}).get("where") else
                      de_en("macht „{name}“ zur Hauptkategorie", "makes “{name}” a main category", name=name)),
            }.get(event.kind, event.kind)


# --- members -------------------------------------------------------------------------------------------------------


def members(project):
    return list(db.session.scalars(db.select(CodingMember).filter_by(project_id=project.id).order_by(CodingMember.id)))


def set_member_role(row, role):
    """"Kodieren" or "Lesen" for a member. The caller commits."""
    row.role = role


def remove_member(row):
    """A member leaves the team; what they coded stays. The caller commits."""
    db.session.delete(row)


def set_member_accesses(row, ids):
    """The interviewer links whose interviews count as this member's own. The caller commits."""
    row.access_ids = sorted(set(ids))


def set_coders(project, mode, accesses, wanted):
    """Which interviewer links code in the analysis: the mode ("alle" or the selected ones) and, with the selected
    ones, the links of `accesses` not in `wanted` leave. Adding the wanted ones is the caller's. The caller commits."""
    project.settings = {**(project.settings or {}), "interviewers": mode}
    if mode != CODERS_SELECTED:  # with "alle" the ticks stay as they are, for switching back
        return
    for row in [m for m in members(project) if m.kind == CodingMember.INTERVIEWER]:
        if row.access_id in accesses and row.access_id not in wanted:
            db.session.delete(row)


def member_name(row):
    from app.models import InterviewerAccess, User, WorkGroup

    if row.kind == CodingMember.PERSON:
        user = db.session.get(User, row.user_id) if row.user_id else None
        return user.display_name if user is not None else de_en("gelöschtes Konto", "deleted account")
    if row.kind == CodingMember.GROUP:
        group = db.session.get(WorkGroup, row.group_id) if row.group_id else None
        return group.name if group is not None else de_en("gelöschte Gruppe", "deleted group")
    access = db.session.get(InterviewerAccess, row.access_id) if row.access_id else None
    return access.name if access is not None else de_en("gelöschter Interviewlink", "deleted interviewer link")


ROLES = (CodingMember.CODER, CodingMember.READER)  # of a person or a group; an interviewer link always codes


# --- the pages -----------------------------------------------------------------------------------------------------


VIEWS = ("interviews", "categories", "settings")  # the views of the page of an analysis; overview and check have routes
SETTINGS_ANCHORS = ("einstellungen", "mitglieder", "kodierlinks")


def view_of(anchor):
    """The view of the page an anchor of before belongs to (the page had all of them on one page until 2026-10-28)."""
    if anchor in SETTINGS_ANCHORS:
        return "settings"
    if anchor == "kategorien" or (anchor[:1] == "k" and anchor[1:].isdigit()):
        return "categories"
    return "interviews"


def _project_url(survey, project, anchor="", view=None):
    view = view or view_of(anchor)
    return (url_for("transcript_coding.project", code=survey.code, pid=project.id, view=None if view == "interviews" else view)
            + (f"#{anchor}" if anchor else ""))


def interviews_all(survey):
    from app.interview import data as interview_data

    return interview_data.interviews(survey, source="real")


def _ai_mask(project):
    from app.transcript_coding import ai as transcript_coding_ai

    return transcript_coding_ai.mask_terms(project)


def _ai_on():
    from app import ai_access

    return ai_access.ai_on()


def is_member(project, user):
    """Whether `user` is a member of the coding project as a person (not through a group)."""
    return db.session.scalar(db.select(CodingMember.id).filter_by(
        project_id=project.id, kind=CodingMember.PERSON, user_id=user.id)) is not None
