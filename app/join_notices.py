"""A short notice on the next page when someone else added this person to a group or a survey (E1, E4-E6 of the
concept "Hinweis bei Aufnahme", Ralf 2026-12-02, all as recommended).

Shown once, as a message of the page that leaves by itself (category "info"), never as a banner. The mail of
app/invites.py (`notice`) stays as it is; this is the same news inside Askurious for whoever has mail off or reads it
later.

What counts (E5): a membership someone else made (`invited_by_id` set and not the person). Coming in by oneself does
not: a join link of a group (`via` "link" or "leadlink") and accepting an invitation (invites.join notes the target in
`OWN`, since its row names the inviter as well). A whole list a lead adds (`via` "list") counts.

No table of its own (E6): `User.display` keeps the moment of the last look (`SEEN`, ISO in UTC). Memberships made
after it are shown, then it moves to now. An account without the key (every account from before) gets it set to now
and sees nothing; a new account starts with "" (app/models/users.py: the column's default), and an account kept for
an iD someone added (pending, app/people_keys.py) gets "" at its first sign-in (auth._sign_in, `first_sign_in`), so
it sees once what others added it to before.

No request in here (tests/platform/test_web_access.py): app/join_notices_web.py asks this module on a page and shows
the message.
"""
from datetime import datetime, timedelta

from flask import url_for
from markupsafe import Markup

from app import models
from app.extensions import db
from app.lang import de_en
from app.models import Survey, SurveyMember, User, WorkGroup, WorkGroupMember

RESET = "reset_by_org"  # in User.display: an admin of an organisation made a one-time link for the password (below)
SEEN = "joins_seen"     # in User.display: the last look, ISO in UTC; "" = from the beginning (a new account)
OWN = "joins_own"       # in User.display: targets the person joined by accepting an invitation ("s12", "g5")
SELF_VIA = ("link", "leadlink")  # WorkGroupMember.via of coming in by a join link
MAX_SHOWN = 3           # more than this: "Außerdem n weitere."
RESET_DAYS = 14         # the notice of reset_by_org stays this long, shown once at every sign-in


def start(display):
    """The column's default for a new account: show everything once (the key empty)."""
    return dict(display or {}, **{SEEN: ""})


def first_sign_in(user):
    """An account kept since someone added its iD (pending) signs in for the first time: if it has no mark yet (made
    before this notice existed), what others added it to is shown once."""
    display = user.display if isinstance(user.display, dict) else {}
    if SEEN not in display:
        user.display = start(display)


def own(user, kind, target_id):
    """The person joined `kind` ("survey" or "group") by accepting an invitation: no notice for it."""
    if user is None:
        return
    display = user.display if isinstance(user.display, dict) else {}
    key = ("s" if kind == "survey" else "g") + str(target_id)
    mine = [k for k in display.get(OWN, []) if isinstance(k, str)]
    if key not in mine:
        user.display = dict(display, **{OWN: (mine + [key])[-20:]})


def _since(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _rows(user, since):
    """(created_at, kind, member row, target, by) of the memberships others made since `since`."""
    out = []
    surveys = db.select(SurveyMember, Survey, User).join(Survey, Survey.id == SurveyMember.survey_id).join(
        User, User.id == SurveyMember.invited_by_id).where(
        SurveyMember.user_id == user.id, SurveyMember.invited_by_id != user.id)
    groups = db.select(WorkGroupMember, WorkGroup, User).join(WorkGroup, WorkGroup.id == WorkGroupMember.group_id).join(
        User, User.id == WorkGroupMember.invited_by_id).where(
        WorkGroupMember.user_id == user.id, WorkGroupMember.invited_by_id != user.id,
        db.or_(WorkGroupMember.via.is_(None), WorkGroupMember.via.not_in(SELF_VIA)))
    if since is not None:
        surveys = surveys.where(SurveyMember.created_at > since)
        groups = groups.where(WorkGroupMember.created_at > since)
    for member, survey, by in db.session.execute(surveys):
        out.append((member.created_at, "survey", member, survey, by))
    for member, group, by in db.session.execute(groups):
        out.append((member.created_at, "group", member, group, by))
    return sorted(out, key=lambda r: r[0] or datetime.min)


def take(user, now=None):
    """The memberships to tell `user` about now, as [{kind, id, title, role, who}], oldest first; marks them as told
    in `user.display` (the caller commits). [] when there is nothing; then the display is changed only for an account
    without the key."""
    from app.models import utcnow

    now = now or utcnow()
    display = user.display if isinstance(user.display, dict) else {}
    if SEEN not in display:
        user.display = dict(display, **{SEEN: now.isoformat()})
        return []
    rows = _rows(user, _since(display.get(SEEN)))
    if not rows:
        return []
    mine = set(display.get(OWN) or [])
    items = []
    for _, kind, member, target, by in rows:
        if ("s" if kind == "survey" else "g") + str(target.id) in mine:
            continue
        from app import names

        if kind == "survey":
            role = SurveyMember.roles_for(target).get(member.role, ("", ""))[0]
            title = target.title or de_en("(ohne Titel)", "(untitled)")
        else:
            role = WorkGroupMember.roles().get(member.role, ("", ""))[0]
            title = target.name
        items.append({"kind": kind, "id": target.id, "title": title, "role": role,
                      "who": names.shown(by, by.name or "ORCID user", viewer=user)})
    kept = {k: v for k, v in display.items() if k != OWN}
    user.display = dict(kept, **{SEEN: now.isoformat()})
    return items


def _sentence(item):
    if item["kind"] == "survey":
        link = Markup('<a href="{}">{}</a>').format(url_for("surveys.detail", survey_id=item["id"]), item["title"])
        return de_en("{who} hat Sie an der Befragung „{t}“ beteiligt (Rolle „{r}“).",
                     "{who} has involved you in the survey “{t}” (role “{r}”).", html=True,
                     who=item["who"], t=link, r=item["role"])
    link = Markup('<a href="{}">{}</a>').format(url_for("groups.detail", group_id=item["id"]), item["title"])
    return de_en("{who} hat Sie in die Gruppe „{t}“ aufgenommen (Rolle „{r}“).",
                 "{who} has added you to the group “{t}” (role “{r}”).", html=True,
                 who=item["who"], t=link, r=item["role"])


def message(items):
    """One message for all of them: a sentence each, at most MAX_SHOWN, then how many more."""
    if not items:
        return None
    parts = [_sentence(i) for i in items[:MAX_SHOWN]]
    if len(items) > MAX_SHOWN:
        parts.append(Markup.escape(de_en("Außerdem {n} weitere.", "And {n} more.", n=len(items) - MAX_SHOWN)))
    return Markup(" ").join(parts)


def reset_by_org(user, org_name, by_name, now=None):
    """An admin of the organisation made a one-time link for the password of this account (its own request "Passwort
    vergessen?", mail off; formerly link_way "request" of app/org_admin.py, since 2026-12-15 no longer offered: links
    to accounts with a password come only from the admins of the platform; notices already made still show): the
    person reads it after every sign-in for RESET_DAYS, whoever used the link, so a link used by someone else does not go unseen (Ralf 2026-12-06). Whoever
    signed in with the link sees it too, but cannot take it away before the person sees it."""
    display = user.display if isinstance(user.display, dict) else {}
    at = (now or models.utcnow()).replace(microsecond=0).isoformat()
    user.display = dict(display, **{RESET: {"org": str(org_name)[:200], "by": str(by_name)[:200], "at": at}})


def reset_notice(user, shown=None, now=None):
    """(sentence of reset_by_org, its mark) while the mark is younger than RESET_DAYS; (None, mark) when `shown` is
    that mark already (this sign-in saw it); (None, None) without one. A mark past its days goes from User.display."""
    display = user.display if isinstance(user.display, dict) else {}
    noted = display.get(RESET)
    if not noted:
        return None, None
    try:
        at = datetime.fromisoformat(str(noted.get("at"))) if isinstance(noted, dict) else None
    except ValueError:
        at = None
    if at is None or at + timedelta(days=RESET_DAYS) < (now or models.utcnow()):
        user.display = {k: v for k, v in display.items() if k != RESET}
        return None, None
    key = str(noted.get("at"))
    if shown == key:
        return None, key
    return de_en("{by} (Admin von {org}) hat am {at} einen Einmal-Link für dein Passwort erzeugt, weil „Passwort "
                 "vergessen?“ angefragt wurde. Warst du das nicht, ändere bitte dein Passwort und wende dich an die "
                 "Admins der Plattform.",
                 "{by} (admin of {org}) created a one-time link for your password on {at} after a request “Forgot "
                 "your password?”. If this was not you, please change your password and contact the platform admins.",
                 by=noted.get("by", ""), org=noted.get("org", ""), at=str(noted.get("at", ""))[:10]), key
