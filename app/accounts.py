"""Accounts: the page "Konto", deleting an account (by the person or by a site admin) and blocking one.

Deleting removes the person, not the work of others. Surveys with further co-owners stay with them, groups
stay, and surveys that used a design keep their look. What belonged to this person alone goes: designs, drafts,
groups without another member. `plan` says beforehand what will happen and what must be settled first;
`delete` does exactly that, in one transaction.

SQLite does not enforce the foreign keys here, so every table that knows the person is handled explicitly.

Deleting is not a ban: who is still allowed to sign in comes back with an empty account. Keeping someone
out is "sperren" (UserLogin.status), which leaves everything as it is.
"""
import glob
import re

from flask import current_app, render_template
from flask_login import current_user

from app import storage
from app.extensions import db
from app.lang import de_en
from app.models import (
    LOCAL_PREFIX,
    AccountSupervisor,
    AiAccess,
    AiCall,
    AiUsage,
    AuthToken,
    Construct,
    ConstructCitation,
    ConstructPick,
    ConstructShare,
    ConstructSubmission,
    Contact,
    CoscineConnection,
    DeletedAccount,
    Design,
    DesignEditor,
    DesignShare,
    EditMark,
    EditStep,
    ExperimentGrant,
    Feedback,
    Item,
    LoginSession,
    OrganisationMember,
    Passkey,
    PreviewComment,
    ResearchProject,
    Response,
    SignInGrant,
    SignInOrcid,
    SiteSetting,
    Survey,
    SurveyGroup,
    SurveyHide,
    SurveyLabel,
    SurveyMember,
    SurveyPin,
    TrashedItem,
    User,
    UserLogin,
    WorkGroup,
    WorkGroupMember,
    ZenodoConnection,
    utcnow,
)

FRESH_SECONDS = 15 * 60  # deleting the own account needs a sign-in not older than this


# --- blocking -------------------------------------------------------------------------------------


def is_blocked(user):
    """Blocked by an admin, or its period ended (app/account_types.py), also before the hourly sweep marked it."""
    from app import account_types

    row = db.session.get(UserLogin, user.id)
    return row is not None and (row.status == UserLogin.BLOCKED or account_types.is_expired(row))


def blocked_said(user):
    """The message at a sign-in of a blocked account: an ended period names its end and whom to ask (N12)."""
    from app import account_types

    if account_types.expired_by_period(db.session.get(UserLogin, user.id)):
        return account_types.ended_said(user)
    from app import org_delete

    marked = org_delete.blocked_said(user)  # marked by an organisation admin: when it goes, whom to ask
    if marked:
        return marked
    return de_en("Dieses Konto ist gesperrt. Bitte wenden Sie sich an einen Admin der Plattform.",
                 "This account is blocked. Please contact a platform admin.")


def set_blocked(user, blocked, by, reason=None):
    """reason: "expired" when the period ended (account_types.expire_due, by None); an admin's block leaves it empty."""
    row = db.session.get(UserLogin, user.id)
    if row is None:
        row = UserLogin(user_id=user.id)
        db.session.add(row)
    row.status = UserLogin.BLOCKED if blocked else UserLogin.ACTIVE
    row.block_reason = reason if blocked else None
    row.status_changed_at, row.status_changed_by_id = utcnow(), by.id if by is not None else None
    if blocked:
        # every sign-in ends now, not only while the block lasts: unblocking must not bring a copied cookie back
        # to life (security audit 2026-10-06, S13)
        from app import sessions

        row.session_version = (row.session_version or 0) + 1
        sessions.end_all(user.id)
        from app import account_access

        account_access.revoke(user.id)


def local_account(key):
    """The account without ORCID that has this key, or None (also for ORCID iDs and unknown keys). Adding
    someone to a survey, a group or a design takes an ORCID iD or such a key of an existing account."""
    from app import people_keys

    if not key or not key.startswith((LOCAL_PREFIX, people_keys.ACCOUNT_PREFIX)):
        return None
    user = people_keys.account(key, create=False)
    return user if user is not None and not user.has_orcid else None


def email_free(email, user=None):
    owner = db.session.scalar(db.select(UserLogin.user_id).filter_by(email=email))
    return owner is None or (user is not None and owner == user.id)


def change_email(user, row, email):
    """An admin gives the account a new sign-in address. What was under way for the old one goes: an open
    confirmation, its mail not yet sent, and a request "Passwort vergessen?" (audit 2026-10-09, A4)."""
    from app.models import AuthToken, MailOutbox

    db.session.execute(db.delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == "email_confirm"))
    db.session.execute(db.delete(MailOutbox).where(MailOutbox.sender_id == user.id, MailOutbox.kind == "emailcheck",
                                                   MailOutbox.sent_at.is_(None)))
    row.email = email
    row.email_verified_at = None
    row.email_self_chosen = None  # entered by an admin now
    row.reset_requested_at = None


def create_local(name, email, affiliation, may_create, by, self_chosen=False):
    """An account without ORCID, made by a site admin: that is the admin's yes to this person. It signs in with
    this address once the password is set over the one-time link (app/passwords.py). may_create: "create" for every
    type (kind_access.give_create); a caller that sets the survey types afterwards passes False and raises them
    itself. self_chosen: the person typed the address on a link's page and no mail confirmed it
    (UserLogin.email_self_chosen)."""
    from sqlalchemy.exc import IntegrityError

    from app.auth import new_account_ids

    for attempt in range(2):
        # no key any more: without ORCID the column stays empty (konto-schluessel-2b-vorschlag.md, E3 A)
        user = User(orcid=None, name=name, affiliation=affiliation, setup_due=True, **new_account_ids())
        db.session.add(user)
        try:
            db.session.flush()
            break
        except IntegrityError:
            # two accounts made at the same moment (two admins, or a first ORCID sign-in): id and number are the
            # highest so far plus one, and the other insert took them. Read again once, as auth._sign_in does
            # (audit 2026-10-05, L-13)
            db.session.rollback()
            if attempt:
                raise
    db.session.add(UserLogin(user_id=user.id, email=email, status_changed_at=utcnow(),
                             status_changed_by_id=by.id if by else None, email_self_chosen=True if self_chosen else None))
    if may_create:
        from app import kind_access

        kind_access.give_create(user, by, log=False)
    return user


def _rekey(doc, old, new):
    """`doc` (JSON) with `new` in place of the key `old` in every list named "researchers" (the people a consent
    names, by key), or without it (new None). Returns (the document, whether it held the key)."""
    if isinstance(doc, list):
        rows = [_rekey(v, old, new) for v in doc]
        return [v for v, _ in rows], any(found for _, found in rows)
    if not isinstance(doc, dict):
        return doc, False
    out, found = {}, False
    for name, value in doc.items():
        if name == "researchers" and isinstance(value, list) and old in value:
            out[name], found = list(dict.fromkeys(new if o == old else o for o in value if new or o != old)), True
        else:
            out[name], inner = _rekey(value, old, new)
            found = found or inner
    return out, found


def _rekey_stored(old, new=None):
    """A consent names its researchers by key, and a consent is also kept where no author list reaches it: in the
    trash (TrashedItem.data) and in the steps other people can take back (EditStep.data), for days. Put `new`
    in place of `old` there and in the consents themselves, or take the key out (new None: the account goes)."""
    if not old:
        return  # an account made without a key (since 2b) is named by "u<id>" only, which stays
    for model, column in ((Item, Item.config), (TrashedItem, TrashedItem.data), (EditStep, EditStep.data)):
        rows = db.select(model).filter(db.cast(column, db.Text).contains(old, autoescape=True))
        for row in db.session.scalars(rows.filter(Item.type == "consent") if model is Item else rows):
            doc, found = _rekey(getattr(row, column.key), old, new)
            if found:
                setattr(row, column.key, doc)


def _rekey_projects(old_id, new_id=None, owner_id=None):
    """Person shares and comments of AInstein projects (ResearchProject.shares, comments) of the account `old_id`: with
    `new_id` (a pending account taken over by connecting its iD) they move to that account; a share already there keeps
    the higher role, and nothing stays shared with the projects of `owner_id` (the account itself). Without `new_id`
    (the account goes) the shares end and the comments keep their text without name, as PreviewComment."""
    from app.models import ResearchProject

    if not old_id:
        return
    found = [db.cast(column, db.Text).contains(f'"user_id": {old_id}', autoescape=True)
             for column in (ResearchProject.shares, ResearchProject.comments)]
    found += [db.cast(column, db.Text).contains(f'"user_id":{old_id}', autoescape=True)
              for column in (ResearchProject.shares, ResearchProject.comments)]
    for project in db.session.scalars(db.select(ResearchProject).filter(db.or_(*found))):
        shares, changed = [], False
        for share in project.shares or []:
            if share.get("kind") == "person" and share.get("user_id") == old_id:
                changed = True
                if new_id is None or project.user_id == owner_id:
                    continue
                share = {**share, "user_id": new_id}
            shares.append(share)
        if changed:
            merged = {}  # one share per person: the higher role wins
            for share in shares:
                if share.get("kind") != "person":
                    continue
                first = merged.setdefault(share.get("user_id"), share)
                if share is not first and share.get("role") == "edit":
                    first["role"] = "edit"
            project.shares = [x for x in shares if x.get("kind") != "person" or merged.get(x.get("user_id")) is x] or None
        comments = project.comments or []
        if any(c.get("user_id") == old_id for c in comments):
            project.comments = [({**c, "user_id": new_id} if new_id else {**c, "user_id": None, "name": ""})
                                if c.get("user_id") == old_id else c for c in comments]


def mark_admin(user, orcid=None):
    """A platform admin is whoever's ORCID iD the settings name (ADMIN_ORCIDS), checked anew at each sign-in. The
    caller commits."""
    user.is_admin = (orcid or user.orcid) in current_app.config["ADMIN_ORCIDS"]


def note_sign_in(user, at=None):
    """When the account last signed in. The caller commits."""
    user.last_login_at = at or utcnow()


def link_orcid(user, orcid, name=""):
    """Connect an ORCID iD to an account without one: the iD replaces the account's internal key wherever a
    person is known by key. Where the iD was already entered (someone added it to a survey or a group before
    this), the two entries become one, with the higher role. The caller made sure that no account has the iD,
    and commits. The account keeps its sign-in with e-mail and password, and may sign in as before."""
    from app import people_keys

    if name:
        user.name = name[:200]
    # the account kept for the iD since someone added it (B2): its rows are the entries made before this
    pending = db.session.scalar(db.select(User).filter_by(orcid=orcid, pending=True))
    pid = pending.id if pending is not None else None

    def merge(model, parent, better):
        """Entries of the iD (made before its first sign-in) and of the account: one per survey or group."""
        mine = {getattr(m, parent): m for m in db.session.scalars(db.select(model).filter_by(user_id=user.id))}
        for invited in list(db.session.scalars(db.select(model).filter_by(user_id=pid))) if pid else []:
            own = mine.get(getattr(invited, parent))
            if own is None:
                invited.user_id = user.id
            else:
                if better(invited.role, own.role):
                    own.role = invited.role
                db.session.delete(invited)
        db.session.flush()
        if hasattr(model, "name"):
            for m in mine.values():
                m.name = user.name

    merge(SurveyMember, "survey_id", lambda a, b: SurveyMember.LEVEL[a] > SurveyMember.LEVEL[b])
    merge(WorkGroupMember, "group_id", lambda a, b: a == "lead" and b != "lead")
    # organisations too (Ralf 2026-10-18: the row of the old key stayed, counted, in no list); the account keeps its
    # home, a home the iD was given before only counts when the account had none (at most one per person)
    had_home = db.session.scalar(db.select(OrganisationMember.id).filter_by(user_id=user.id, is_home=True)) is not None
    for invited in db.session.scalars(db.select(OrganisationMember).filter_by(user_id=pid, is_home=True)) if pid else []:
        if had_home:
            invited.is_home = False
        else:  # the home given to the iD survives when the account's row in that organisation is the one kept
            own = db.session.scalar(db.select(OrganisationMember).filter_by(user_id=user.id, org_id=invited.org_id))
            if own is not None:
                own.is_home = True
    merge(OrganisationMember, "org_id", lambda a, b: a == "admin" and b != "admin")
    db.session.flush()
    db.session.expire_all()
    for m in db.session.scalars(db.select(SurveyMember).filter_by(user_id=user.id)):
        for n, other in enumerate(m.survey.members):
            other.position = n

    # shares of designs and entries in address books: the iD's own entry (of the pending account) wins
    def of_id(model):
        return model.user_id == pid if pid else db.false()

    for model, parent in ((DesignShare, "design_id"), (DesignEditor, "design_id"), (ConstructShare, "construct_id"),
                          (Contact, "owner_id")):
        taken = {getattr(r, parent) for r in db.session.scalars(db.select(model).where(of_id(model)))}
        for row in list(db.session.scalars(db.select(model).filter_by(user_id=user.id))):
            if getattr(row, parent) in taken:
                db.session.delete(row)
        db.session.flush()
        db.session.execute(db.update(model).where(of_id(model)).values(user_id=user.id)
                           .execution_options(synchronize_session=False))
    db.session.flush()
    # nothing is shared with oneself: what others' entries of the iD pointed at may be the account's own
    own_designs = db.select(Design.id).filter_by(owner_id=user.id)
    for model in (DesignShare, DesignEditor):
        db.session.execute(db.delete(model).where(model.user_id == user.id, model.design_id.in_(own_designs)))
    db.session.execute(db.delete(Contact).where(Contact.user_id == user.id, Contact.owner_id == user.id))
    if pid:  # consents and AInstein projects that named the pending account name this account now
        _rekey_stored(f"u{pid}", f"u{user.id}")
        _rekey_projects(pid, user.id, user.id)
    # what is left of the pending account goes to this account, then it goes
    people_keys.take_over(user, pending)
    db.session.flush()
    user.orcid = orcid
    if db.session.get(SignInGrant, user.id) is None:
        # the yes is that of the site admin who made the account or last set its status (create_local)
        login = db.session.get(UserLogin, user.id)
        db.session.add(SignInGrant(user_id=user.id, granted_by_id=login.status_changed_by_id if login else None))
    db.session.flush()
    db.session.expire_all()


def unlink_orcid(user):
    """Disconnect the ORCID iD (konto-schluessel-plan.md B5): the account keeps everything and signs in with e-mail
    and password only; the key columns and the keys stored in consents and AInstein projects take a new internal key.
    The caller made sure a password is set and commits."""

    old, new = user.orcid, None  # without ORCID the column stays empty (2b, E3 A)
    del old  # consents and AInstein projects name the account by its number: nothing to change there
    user.orcid = new
    user.is_admin = False  # site admins come from ADMIN_ORCIDS, by iD (the caller refuses them)
    db.session.flush()
    db.session.expire_all()


def managed_by_config(user):
    """Site admins come from ADMIN_ORCIDS in the server's configuration: no other admin blocks or deletes them."""
    return user.orcid in current_app.config["ADMIN_ORCIDS"]


# --- what deleting would do -------------------------------------------------------------------------


def _real_count(survey):
    return db.session.scalar(db.select(db.func.count(Response.id)).filter(
        Response.survey_id == survey.id, Response.source == "real", Response.not_live_extra()))


def plan(user):
    """Everything deleting this account touches, sorted by what happens to it.

    Surveys (each entry: survey, member = the person's author entry, real = number of real participations):
      leave      another admin exists: the person leaves
      successor  further co-owners, but no other admin: one of `candidates` becomes admin
      drafts     nobody else, no real participation, not running: deleted
      data       nobody else, real participations, not running: deleted (own account) or taken over (admin)
      running    nobody else, running (with or without participations): must be ended first (own account) or taken over
    In surveys with real participations that stay, the name stays as an author entry without account.
    Candidates are the co-owners whose accounts can take over (S20: signed in before, not blocked); only if none
    can, all of them, and the entry says so (`unproven`).
    Groups: group_leave, group_successor (the only lead, with `candidates`), group_delete (the only member).
    linked: the linked elements the person made, each {"element", "left": uses outside the drafts that go,
    "left_all": also outside the surveys with data (which go when the person deletes the own account)}; those
    without a use left go too, the others stay without maker. live_contact: live votes that stay and name the
    e-mail of this account on their privacy page (no address of their own); live_contact_taken: the same among
    those a site admin takes over.
    """
    p = {"leave": [], "successor": [], "drafts": [], "data": [], "running": [],
         "group_leave": [], "group_successor": [], "group_delete": []}
    rows = db.session.scalars(db.select(SurveyMember).filter_by(user_id=user.id)).all()
    for m in sorted(rows, key=lambda m: (m.survey.title.lower(), m.survey_id)):
        s = m.survey
        others = [o for o in s.members if o is not m and not o.is_former]
        entry = {"survey": s, "member": m, "real": _real_count(s)}
        if not others:
            # a running survey never goes mid-field, also without a stored participation yet: people may be reading
            # its first page (nothing is stored before the first submit), and declines are only counted
            key = "running" if s.status == Survey.RUNNING else "data" if entry["real"] else "drafts"
        elif m.role != "admin" or any(o.role == "admin" for o in others):
            key = "leave"
        else:
            able = [o for o in others if _can_take_over(o)]
            key, entry["candidates"], entry["unproven"] = "successor", able or others, not able
        p[key].append(entry)
    rows = db.session.scalars(db.select(WorkGroupMember).filter_by(user_id=user.id)).all()
    for m in sorted(rows, key=lambda m: (m.group.name.lower(), m.group_id)):
        others = [o for o in m.group.members if o is not m]
        entry = {"group": m.group, "member": m}
        if not others:
            key = "group_delete"
        elif m.role != "lead" or any(o.role == "lead" for o in others):
            key = "group_leave"
        else:  # longest in the group first; accounts that can take over first of all (S20)
            key, entry["candidates"] = "group_successor", sorted(others, key=lambda o: (not _can_take_over(o), o.id))
        p[key].append(entry)
    p["designs"] = list(db.session.scalars(db.select(Design).filter_by(owner_id=user.id).order_by(Design.name)))
    p["designs_shared"] = sum(1 for d in p["designs"] if d.shares or d.group_shares)
    p["zenodo"] = list(db.session.scalars(db.select(ZenodoConnection).filter_by(user_id=user.id)))
    p["coscine"] = db.session.scalar(db.select(CoscineConnection).filter_by(user_id=user.id)) is not None
    p["ai_access"] = db.session.get(AiAccess, user.id) is not None
    p["contacts"] = db.session.scalar(db.select(db.func.count(Contact.id)).filter_by(owner_id=user.id))
    p["data_total"] = sum(e["real"] for e in p["data"])
    from app import linked, live

    drafts = {e["survey"].id for e in p["drafts"]}
    data = {e["survey"].id for e in p["data"]}
    p["linked"] = []
    for c in db.session.scalars(db.select(Construct).filter_by(created_by_id=user.id, status=linked.STATUS)
                                .order_by(Construct.name)):
        ids = [s.id for _, s in linked.uses(c)]
        p["linked"].append({"element": c, "left": sum(1 for i in ids if i not in drafts),
                            "left_all": sum(1 for i in ids if i not in drafts and i not in data)})
    login = db.session.get(UserLogin, user.id)

    def contact(entries):
        return [e["survey"] for e in entries if login is not None and login.email and e["survey"].live is not None
                and e["survey"].created_by_id == user.id and not live.state(e["survey"]).get("contact_email")]

    p["live_contact"], p["live_contact_taken"] = contact(p["leave"] + p["successor"]), contact(p["data"] + p["running"])
    return p


def _can_take_over(member):
    """An account that can be the next admin (or lead): signed in at least once and neither blocked nor waiting for
    approval (S20 of the audit 2026-10-01). Entries of people who never signed in have a pending account only."""
    user = member.account
    if user is None or user.last_login_at is None:
        return False
    login = db.session.get(UserLogin, user.id)
    return login is None or login.status == UserLogin.ACTIVE


# --- deleting -----------------------------------------------------------------------------------------


class DeleteError(Exception):
    pass


def leave_survey(survey, m):
    """An author entry leaves the survey (removed by an admin or leaving): the same rule as deleting the account,
    so the consent participants gave keeps naming the person (decisions.md)."""
    _leave_survey({"survey": survey, "member": m, "real": survey.has_real_responses()}, m.user)


def _leave_survey(entry, user):
    """The person's author entry: removed, or (survey with real participations) kept as a name without account,
    because participants consented under this name. The consent's list of responsible researchers follows. An
    automatic upload to Coscine that runs with the person's token goes off (audit 2026-10-05, L-9)."""
    survey, m = entry["survey"], entry["member"]
    if user is not None:
        from app import invites

        invites.revoke_by(user.id, survey_id=survey.id)
    if user is not None:
        from app import coscine

        coscine.stop_auto(survey, user.id)
    if not entry["real"]:
        survey.members.remove(m)
        for n, other in enumerate(survey.members):
            other.position = n
        return
    # the consent names the account's key (rule of this stage: JSON keeps account keys); the entry gets a key "x-…"
    ref = f"u{m.user_id}" if m.user_id else None  # items/consent.member_ref; the entry is "m<id>" from now on
    m.user_id, m.role, m.name = None, "viewer", (user and user.name) or m.name
    from app import orgs

    m.affiliation = m.affiliation or orgs.affiliation_of(user) or ""
    for item in survey.elements("consent"):
        chosen = (item.config or {}).get("researchers") or []
        if ref and ref in chosen:
            item.config = {**item.config, "researchers": list(dict.fromkeys(f"m{m.id}" if o == ref else o for o in chosen))}


def _chosen(candidates, value):
    """The candidate with this id, else the first one (the proposal the page shows)."""
    return next((c for c in candidates if str(c.id) == str(value)), candidates[0])


def _may_delete_self(user, p, choices):
    """The checks before an account deletes itself (raises DeleteError): not a site admin named in the configuration,
    no running survey of its own, and the surveys with real participations confirmed."""
    if managed_by_config(user):
        # a site admin named in ADMIN_ORCIDS: the next ORCID sign-in would make a new admin account without its
        # second factor; it goes once the server's configuration no longer names it (security check 2026-12-13)
        raise DeleteError(de_en("Dieses Konto ist in der Serverkonfiguration als Site-Admin eingetragen (ADMIN_ORCIDS) "
                              "und kann sich nicht selbst löschen. Lassen Sie die ORCID iD dort zuerst austragen.",
                              "This account is set as a site admin in the server's configuration (ADMIN_ORCIDS) and "
                              "cannot delete itself. Have the ORCID iD removed there first."))
    if p["running"]:
        raise DeleteError(de_en("Bitte beenden Sie zuerst die laufenden Befragungen, die nur Ihnen gehören.",
                              "Please first end the running surveys that belong to you alone."))
    if p["data"] and choices.get("confirm_data") != "1":
        raise DeleteError(de_en("Bitte bestätigen Sie, dass die Befragungen mit echten Teilnahmen gelöscht werden "
                              "sollen.", "Please confirm that the surveys with real participations are to be "
                              "deleted."))


def delete(user, by, choices=None, admin=None, heirs=None):
    """Delete the account. by: "self" | "admin" | "org". choices (form values):
      survey_<id>   id of the co-owner who becomes admin        (successor; default: next in author order)
      group_<id>    id of the member who becomes lead, or "delete" (group_successor; default: longest member)
      data_<id>     "delete" instead of taking the survey over   (admin only, not for running surveys)
      confirm_data  "1": surveys with real participations go too (own account, if there are any)
    admin: the site admin who deletes (takes over surveys that belong to nobody else).
    heirs (by "org", app/org_delete.py): {("s", survey id) | ("d", design id): User who takes it over, or None to
    delete}; what belongs to the person alone and is not named goes. Commits."""
    from app import designs, groups, lifecycle
    from app.media import upload_folder

    choices = choices or {}
    p = plan(user)
    if by == "self":
        _may_delete_self(user, p, choices)
    uid = user.id

    # Comments from test runs keep who wrote and who handled them as a name (PreviewComment). In the surveys of
    # others the name goes with the account: the lists and comments.csv then show "Testperson" and "?". By the
    # account (author_id, handled_by_id), whatever its name was then; rows from before those columns by the
    # current name: names are not unique, so only in surveys this person could open (looked up before the author
    # entries go), and only comments from the editor preview (on the phone link anyone types any name).
    from app import access

    db.session.execute(db.update(PreviewComment).where(PreviewComment.author_id == uid)
                       .values(author="", author_id=None).execution_options(synchronize_session=False))
    db.session.execute(db.update(PreviewComment).where(PreviewComment.handled_by_id == uid)
                       .values(handled_by="", handled_by_id=None).execution_options(synchronize_session=False))
    name, could_open = user.name, PreviewComment.survey_id.in_(access.survey_ids(user, every_kind=True))
    if name:  # an account without a name wrote as "ORCID user", like every other one without
        db.session.execute(db.update(PreviewComment).where(could_open, PreviewComment.via == "editor",
                                                           PreviewComment.author_id.is_(None),
                                                           PreviewComment.author == name.strip()[:120])
                           .values(author="").execution_options(synchronize_session=False))
        db.session.execute(db.update(PreviewComment).where(could_open, PreviewComment.handled_by_id.is_(None),
                                                           PreviewComment.handled_by == name[:120])
                           .values(handled_by="").execution_options(synchronize_session=False))

    # an automatic upload to Coscine with the person's token goes off with its name, also in surveys the person had
    # left before that rule (L-11); the names in the lists of uploads and versions stay, like the author list
    from app import coscine

    for survey in db.session.scalars(db.select(Survey).filter(Survey.coscine.is_not(None))):
        coscine.stop_auto(survey, uid)

    # interviews of an interview guide (app/interview/data.py) keep who held them as a name, not as an account
    # only the interviews this person held, not every interview of the platform (code review 2026-10-15, H10)
    for row in db.session.scalars(db.select(Response).filter(Response.interview.is_not(None),
                                                             Response.interview["by"].as_integer() == uid)):
        if (row.interview or {}).get("by") == uid:
            row.interview = {**row.interview, "by": None}

    for entry in p["leave"]:
        _leave_survey(entry, user)
    for entry in p["successor"]:
        _chosen(entry["candidates"], choices.get(f"survey_{entry['survey'].id}")).role = "admin"
        _leave_survey(entry, user)
    heirs = heirs or {}
    for entry in p["data"] + p["running"] + (p["drafts"] if by == "org" else []):
        survey = entry["survey"]
        heir = heirs.get(("s", survey.id)) if by == "org" else None
        if heir is not None:  # an organisation admin chose who takes it over (never himself: he sees no answers)
            mine = survey.member_of(heir)
            if mine is None:
                mine = SurveyMember(user=heir, name=heir.name, affiliation=_org_of(heir),
                                    position=len(survey.members))
                survey.members.append(mine)
            mine.role = "admin"
            _leave_survey(entry, user)
        elif by == "admin" and not (survey.status != Survey.RUNNING and choices.get(f"data_{survey.id}") == "delete"):
            # nobody deletes research data of others in passing: the admin takes the survey over
            mine = survey.member_of(admin)
            if mine is None:
                mine = SurveyMember(user=admin, name=admin.name, affiliation=_org_of(admin),
                                    position=len(survey.members))
                survey.members.append(mine)
            mine.role = "admin"
            if survey.status != Survey.RUNNING:
                survey.archived = True
            _leave_survey(entry, user)
        else:
            lifecycle.delete(survey, force=True, hide_title=True)  # nor its title with a seal chain (S7)
    for entry in p["drafts"] if by != "org" else []:
        lifecycle.delete(entry["survey"], force=True, hide_title=True)
    from app import linked

    db.session.flush()
    for entry in p["linked"]:  # an element no survey uses any more would belong to nobody and reach nobody
        if not linked.uses(entry["element"]):
            linked.dissolve(entry["element"])

    folders = []
    for design in p["designs"]:  # surveys that used a design keep their copy
        if heirs.get(("d", design.id)) is not None:  # passes on with its files (app/org_delete.py)
            design.owner_id = heirs[("d", design.id)].id
            continue
        folders.append(upload_folder(designs.folder_uid(design)))
        db.session.delete(design)
    for entry in p["group_delete"]:
        groups.remove(entry["group"])
    for entry in p["group_successor"]:
        choice = choices.get(f"group_{entry['group'].id}")
        if choice == "delete":
            groups.remove(entry["group"])
            continue
        _chosen(entry["candidates"], choice).role = "lead"
        groups.end_shares_of_user(entry["group"], user)  # as when leaving the group
        entry["group"].members.remove(entry["member"])
    for entry in p["group_leave"]:
        groups.end_shares_of_user(entry["group"], user)
        entry["group"].members.remove(entry["member"])
    db.session.flush()
    # the key in consents of surveys that stay (an author entry that was removed), in their trash and in the steps
    # of others; where the entry stays as a name without account, _leave_survey gave the consent its new key
    _rekey_stored(f"u{uid}")  # the reference by account (items/consent.member_ref)
    _rekey_projects(uid)  # AInstein projects of others shared with the person; their comments there lose the name

    # everything else that knows the person
    db.session.execute(db.delete(DesignShare).where(DesignShare.user_id == uid))
    db.session.execute(db.delete(DesignEditor).where(DesignEditor.user_id == uid))
    db.session.execute(db.delete(ConstructShare).where(ConstructShare.user_id == uid))  # linked elements shared with them
    db.session.execute(db.delete(Contact).where(Contact.user_id == uid))  # the cached name in address books of others
    # supervising and supervised (several since 2026-10-18; the foreign keys cascade only where the database enforces them)
    db.session.execute(db.delete(AccountSupervisor).where(db.or_(AccountSupervisor.user_id == uid,
                                                                 AccountSupervisor.supervisor_id == uid)))
    # memberships and the home in organisations: the iD went on standing there and was counted (Ralf 2026-10-18)
    db.session.execute(db.delete(OrganisationMember).where(OrganisationMember.user_id == uid))
    from app.models import OrgAlias

    db.session.execute(db.delete(OrgAlias).where(OrgAlias.user_id == uid))  # the number of the alias (app/names.py)
    from app.models import (
        ApiToken,
        BlogPost,
        CodingCategory,
        CodingEvent,
        CodingMember,
        CodingProject,
        InterviewerAccess,
        MailOutbox,
        MemberInvite,
        OAuthCode,
        OrgDeletion,
    )

    # coding transcripts (app/transcript_coding/base.py): the person leaves the analyses; the categories and the history
    # keep the name the entries were made with, as the interviews keep the interviewer's name, but no account id
    db.session.execute(db.delete(CodingMember).where(CodingMember.kind == CodingMember.PERSON, CodingMember.user_id == uid))
    db.session.execute(db.update(CodingCategory).where(CodingCategory.author_key == f"u:{uid}").values(author_key=""))
    db.session.execute(db.update(CodingEvent).where(CodingEvent.actor_key == f"u:{uid}").values(actor_key=""))
    # the name shown beside an analysis goes with the account (security check 2026-12-13)
    db.session.execute(db.update(CodingProject).where(CodingProject.created_by_id == uid).values(created_by_name=""))
    from app.models import CodingMemo

    # memos are the person's own free text: they go with the account (app/transcript_coding/memos.py)
    db.session.execute(db.delete(CodingMemo).where(db.or_(CodingMemo.author_id == uid, CodingMemo.author_key == f"u:{uid}")))
    from app.models import CodingKey

    db.session.execute(db.delete(CodingKey).where(CodingKey.actor_key == f"u:{uid}"))  # the person's keys 1 to 9

    # mails it queued and that wait still go with it, address and text (audit 2026-10-09b, E10); sent rows keep no
    # address and only lose the sender
    db.session.execute(db.delete(MailOutbox).where(MailOutbox.sender_id == uid, MailOutbox.sent_at.is_(None)))
    db.session.execute(db.update(MailOutbox).where(MailOutbox.sender_id == uid).values(sender_id=None))
    # invitations by e-mail the person sent, and those waiting for the address they signed in with (app/invites.py)
    login = db.session.get(UserLogin, uid)
    db.session.execute(db.delete(MemberInvite).where(MemberInvite.created_by_id == uid))
    from app.models import GroupJoinLink

    db.session.execute(db.delete(GroupJoinLink).where(GroupJoinLink.created_by_id == uid))  # join links it made
    from app.models import PaperPage, PaperRun, PaperSheet

    if login is not None and login.email:
        db.session.execute(db.delete(MemberInvite).where(MemberInvite.email == login.email))
    for model in (ZenodoConnection, CoscineConnection, AiAccess, AiUsage, SurveyPin, SurveyHide, EditMark, EditStep, UserLogin, AuthToken, SignInGrant, LoginSession, Passkey,
                  ConstructPick, ResearchProject, ExperimentGrant,
                  ApiToken,  # tokens of the program access (app/api_tokens.py)
                  OAuthCode,  # codes of OAuth 2.1 not yet exchanged (app/oauth.py)
                  OrgDeletion):  # a mark of an organisation admin (app/org_delete.py)
        db.session.execute(db.delete(model).where(model.user_id == uid))
    # the images on its feedback go at once, the texts stay without the account (app/feedback_shots.py, E5)
    feedback_shots_gone = [shot for shot in db.session.scalars(db.select(Feedback.shot).where(
        Feedback.user_id == uid, Feedback.shot.is_not(None)))]
    db.session.execute(db.update(Feedback).where(Feedback.user_id == uid, Feedback.shot.is_not(None)).values(
        shot=None, shot_w=None, shot_h=None))
    for column in (Feedback.user_id, Survey.created_by_id, SurveyMember.invited_by_id, SurveyMember.user_id,
                   WorkGroup.created_by_id, WorkGroupMember.invited_by_id, WorkGroupMember.user_id,
                   SurveyGroup.added_by_id, SurveyLabel.created_by_id,
                   Construct.created_by_id, UserLogin.status_changed_by_id, AuthToken.created_by_id,
                   SignInGrant.granted_by_id, ConstructSubmission.user_id, ConstructCitation.added_by_id,
                   ExperimentGrant.created_by_id, SignInOrcid.added_by_id, SiteSetting.changed_by_id,
                   BlogPost.created_by_id, BlogPost.updated_by_id, AiCall.user_id,  # AiCall: "KI-Nutzung" (E6)
                   PaperRun.created_by, PaperSheet.checked_by, PaperPage.uploaded_by,  # paper questionnaires
                   InterviewerAccess.created_by_id, OrgDeletion.requested_by_id,
                   CodingProject.created_by_id, CodingCategory.author_id, CodingEvent.actor_id, CodingMember.added_by_id):  # interviewer links stay with the guide (app/interviewer.py)
        db.session.execute(db.update(column.class_).where(column == uid).values({column.key: None}))
    db.session.add(DeletedAccount(user_id=uid, number=user.number, by=by))
    db.session.expire_all()
    db.session.delete(db.session.get(User, uid))  # own contacts go with it
    db.session.commit()

    for folder in folders:
        storage.rmtree(folder, ignore_errors=True)
    from app import feedback_shots

    for shot in feedback_shots_gone:
        feedback_shots.remove(shot)
    for path in glob.glob(storage.uploads("progress", f"{uid}_*.json")):
        try:
            storage.remove(path)
        except OSError:
            pass
    from app import transfer

    transfer.sweep_pending(user_id=uid)  # a survey file put aside for an import
    from app.panel import entry as panel

    panel.sweep_pastes(user_id=uid)  # a pasted panel link list


# --- pages ------------------------------------------------------------------------------------------------


PROOF_GONE = ("Die Bestätigung mit Passkey gilt nicht mehr. Bitte erneut bestätigen.",
              "The confirmation with the passkey no longer holds. Please confirm again.")


REFILL_KEY = "fresh_refill"  # in the session, encrypted: the entries of a form sent without a fresh sign-in
RESUME_KEY = "resume_post"  # a sent form waiting for the proof it was stopped for (accounts_web.hold)
REFILL_MAX = 2000           # characters of the kept entries; a longer form is not kept (the session is a cookie)
NOT_KEPT = re.compile(r"csrf|password|passwort|code|token|secret|key", re.I)  # never in the cookie, never refilled


def _name_matches(user, typed):
    return " ".join((typed or "").split()).casefold() == " ".join(user.display_name.split()).casefold()


def connections_page(new_api_token=None):
    """The page "Verbindungen": everything with a stored key or token (the program access, Zenodo, Coscine, the own
    AI access, the AI agent interface). new_api_token: a token of the program access just made, shown this once
    (api_tokens_page.create)."""
    from app import ai_access, api_tokens, coscine, zenodo_auth

    # the targets of this server, connected or not (a connection left from a target no longer set up still shows)
    zenodo = [(target, label, zenodo_auth.connection(current_user, target) is not None)
              for target, label in (("zenodo", "Zenodo"), ("sandbox", "Zenodo-Sandbox (Test)"))]
    zenodo = [z for z in zenodo if z[2] or zenodo_auth.available(z[0])]
    agent_on = True  # the agent interface is open to everyone since 2026-12-02 (MCP concept E14)
    if new_api_token:
        new_api_token["setup"] = api_tokens.setup(new_api_token["value"], new_api_token.get("agent"),
                                                   new_api_token.get("monitoring", False))
    ai_row = ai_access.row(current_user)
    offered = api_tokens.offered(current_user)
    return render_template("accounts/connections.html", zenodo=zenodo,
                           api_tokens=api_tokens.listing(current_user), new_api_token=new_api_token,
                           api_matrix=api_tokens.matrix(offered, ticked=(api_tokens.READ,)),
                           api_extras=api_tokens.extras(offered),
                           api_surveys=api_tokens.choosable(current_user), api_mod=api_tokens,
                           api_off=api_tokens.org_off(current_user),
                           agent_on=agent_on, agent_url=api_tokens.endpoint_url() if agent_on else "",
                           ai_access=ai_row, ai_access_days=ai_access.days_left(ai_row), ai_mod=ai_access,
                           coscine=coscine.connection(current_user),
                           # asked first: an end Coscine lists differently replaces the stored one (K7)
                           coscine_check=coscine.checked(current_user),
                           coscine_days=coscine.days_left(coscine.connection(current_user)), coscine_docs=coscine.DOCS,
                           coscine_tokens=coscine.TOKEN_PAGE)


# for site admins (app/admin/base.py registers the routes under /admin, behind its admins-only check)


def name_matches(user, typed):
    return _name_matches(user, typed)


def _org_of(user):
    from app import orgs

    return orgs.affiliation_of(user)


# What "Konto" changes of the account itself (tests/platform/test_route_content.py). The caller commits.

def rename(user, name):
    """The name under which the person appears in the lists of people involved."""
    user.name = name


def set_learning_aids(user, on):
    user.learning_aids = on


def set_display(user, **values):
    """Settings kept in User.display beside the look (mail notices, language of the interface)."""
    user.display = dict(user.display or {}, **values)


def set_look(user, display):
    """The look as a whole (display.kept)."""
    user.display = display


def end_sessions(login):
    """Every session of the account ends at its next request (UserLogin.session_version)."""
    login.session_version = (login.session_version or 0) + 1


def setup_done(user):
    """The first steps after a new account are done. The caller commits."""
    user.setup_due = False
