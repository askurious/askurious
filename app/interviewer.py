"""Interviewers without an account: a personal link per interviewer of an interview guide (concept
konzept-interviewer-zugang-2026-10-15.md, Ralf 2026-10-15: A "only the link", B one guide, C the name stays in the
interviews, D they delete only their own trial interviews, E they open an interview until its transcript is checked,
F 90 days and 3 devices, G "Bearbeiten" and "Admin" give accesses, H for everyone).

The researchers ("Bearbeiten" or "Admin" on the guide) add an interviewer on the page "Interviews" with a name and get
a link and its QR code, shown once (only the hash of its key is stored, InterviewerAccess). Whoever opens the link is
that interviewer: no account, no ORCID, no mail, no password. The key stands after "#" in the link, so that it reaches
no server or proxy log and no referrer; the opening page sends it once in the body of a POST and takes it out of the
address bar (interviewer.js).

An interviewer is no User and never signed in: the session holds {survey id: {"a" access, "r" revision, "d" device,
"t" last request}} under SESSION_KEY, and the researchers' pages see nobody signed in. The routes of one interview
(the interview view, saving, the forms, ending, recording, the recorder on a second device, the transcript) are the
researchers' routes; they ask `row_for`, which gives a researcher with the role what it gave before and an
interviewer only an interview of their own access (Response.interview["access"]) whose transcript is not yet checked
(decision E), else 404. The list of their interviews and starting one are routes of this module.

Ending an access: "Sperren", "Neuer Link" and "Geräte abmelden" give it a new revision, so every session of it ends with
its next request; it also ends with its expiry date, after IDLE minutes without a request, and when the guide is
archived. The interviews stay with the guide and keep the interviewer's name (decision C)."""
import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, current_app, flash, redirect, request, session, url_for
from flask_login import current_user

from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import CodingKey, InterviewerAccess, Response, Survey, utcnow

SESSION_KEY = "iv"
DAYS = (30, 90, 180, 365)  # how long a new access holds (decision F: 90 by default)
DEFAULT_DAYS = 90
DEFAULT_DEVICES = 3  # decision F: a tablet, a phone as recorder, a spare
MAX_DEVICES = 10
IDLE = 60  # minutes without a request after which a device has to open the link again
HINTS_VERSION = "2026-10-15"  # the "Hinweise für Interviewende"; a new version is confirmed again


def _digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def _revision():
    return secrets.token_urlsafe(18)[:24]


def link(survey, key):
    """The link of an access: the key after "#", so that it reaches no log (the configured address, as the
    recorder's QR code, security audit 2026-10-06, H3)."""
    from app import brand, hosts

    # on the interviewers' own address where the installation has one (INTERVIEWER_BASE_URL, app/hosts.py)
    return (hosts.interviewer_base() or brand.public_base()) + url_for("interviewer.start", code=survey.code) + "#" + key


def short(name):
    """The prefix of an interviewer's identifiers: the initials of the name ("Anna Becker" → "AB"), at most three."""
    letters = [w[0] for w in name.replace("-", " ").split() if w[:1].isalpha()]
    return "".join(letters[:3]).upper() or "I"


# --- the accesses, for the researchers ---------------------------------------------------------------------------


def set_rights(access, interview, record, transcribe, learning=None, see=None, code=None):
    """The rights of an interviewer link afterwards: the link stays as it is, the server reads them with the next
    request. learning, see and code: None leaves them as they are (a form of before without the field)."""
    access.may_interview = interview
    access.may_record = interview and record
    access.may_transcribe = interview and transcribe
    if learning is not None:
        access.show_learning = learning
    if see is not None:
        access.may_see = see
    if code is not None:
        access.may_code = code


def rights_for_all(survey, source):
    """The rights of the link `source` for every link of the guide."""
    for access in accesses(survey):
        access.may_interview, access.may_record = source.may_interview, source.may_record
        access.may_transcribe = source.may_transcribe
        access.show_learning = source.show_learning
        access.may_see = source.may_see
        access.may_code = source.may_code


def accesses(survey):
    return db.session.scalars(db.select(InterviewerAccess).filter_by(survey_id=survey.id)
                              .order_by(InterviewerAccess.created_at, InterviewerAccess.id)).all()


def create(survey, name, days=DEFAULT_DAYS, devices=DEFAULT_DEVICES, may_record=True, may_transcribe=True, by=None,
           may_code=InterviewerAccess.CODE_NONE, may_interview=True, show_learning=True, may_see=InterviewerAccess.SEE_OWN):
    """A new access; returns (access, key). The caller commits; the key is shown once."""
    key = secrets.token_urlsafe(32)
    access = InterviewerAccess(survey_id=survey.id, name=" ".join(str(name).split())[:80], token_hash=_digest(key),
                               revision=_revision(), may_interview=bool(may_interview),
                               may_record=bool(may_interview and may_record), may_transcribe=bool(may_interview and may_transcribe),
                               may_code=may_code if may_code in CODE_RIGHTS else InterviewerAccess.CODE_NONE,
                               show_learning=bool(show_learning),
                               may_see=may_see if may_see in SEE_RIGHTS else InterviewerAccess.SEE_OWN,
                               max_devices=max(1, min(int(devices), MAX_DEVICES)), devices=[],
                               created_by_id=getattr(by, "id", None), created_by_name=(getattr(by, "name", "") or "")[:200],
                               expires_at=utcnow() + timedelta(days=int(days)))
    db.session.add(access)
    return access, key


CODE_RIGHTS = (InterviewerAccess.CODE_NONE, InterviewerAccess.CODE_OWN, InterviewerAccess.CODE_ALL)
SEE_RIGHTS = (InterviewerAccess.SEE_OWN, InterviewerAccess.SEE_ALL, InterviewerAccess.SEE_RESULTS)


def see_choices():
    """The choices of "sieht" in the forms, in the order of what they open."""
    return [(InterviewerAccess.SEE_OWN, de_en("nur eigene Interviews", "only own interviews")),
            (InterviewerAccess.SEE_ALL, de_en("alle Interviews (fremde nur lesen)", "all interviews (others' read only)")),
            (InterviewerAccess.SEE_RESULTS, de_en("alle Interviews und Ergebnisse", "all interviews and results"))]


def sees_all(access):
    """Whether the link reads the other interviews of the guide too."""
    return access is not None and access.may_see in (InterviewerAccess.SEE_ALL, InterviewerAccess.SEE_RESULTS)


def sees_results(access):
    return access is not None and access.may_see == InterviewerAccess.SEE_RESULTS


def new_key(access):
    """A new link: the old one opens nothing any more, and every device has to open the new one."""
    key = secrets.token_urlsafe(32)
    access.token_hash, access.revision, access.devices = _digest(key), _revision(), []
    return key


def extend(access, days):
    """A link valid `days` longer, counted from now when it has ended. The caller commits."""
    access.expires_at = max(access.expires_at, utcnow()) + timedelta(days=days)


def sign_out(access):
    access.revision, access.devices = _revision(), []


def block(access):
    """Blocked: the link opens nothing, and every session of it ends with its next request. Key, rights and
    interviews stay."""
    access.blocked = True
    sign_out(access)


def unblock(access):
    """Open again with the same key; its devices open the link anew."""
    access.blocked = False


def state(access, now=None):
    """"active" | "blocked" | "expired" | "invited" (not opened yet)."""
    if access.blocked:
        return "blocked"
    if access.expires_at <= (now or utcnow()):
        return "expired"
    return "active" if access.last_used_at else "invited"


def interview_count(survey):
    """{access id: number of interviews} of the guide."""
    from app.interview import data as interview_data

    out = {}
    for row in interview_data.interviews(survey):
        aid = (row.interview or {}).get("access")
        if aid:
            out[aid] = out.get(aid, 0) + 1
    return out


# --- who asks: a researcher or an interviewer ----------------------------------------------------------------------


def _entries():
    """The link sessions of this browser, where this address takes them (hosts.link_sessions_here: not the main
    address once the interviewers have their own and its time of transition is over)."""
    from app import hosts

    entries = session.get(SESSION_KEY)
    return entries if isinstance(entries, dict) and hosts.link_sessions_here() else {}


def stays_on_main(code):
    """For hosts._link_moved, during the transition to the interviewers' address: the page of this guide's links
    stays on the main address for a browser whose session of the guide still runs here, and while a device holds an
    offline pack it took here (it hands its interviews in under the address it took them from)."""
    from app.interview import offline as interview_offline

    survey = db.session.scalar(db.select(Survey).filter_by(code=code)) if code else None
    if survey is None or survey.interview is None:
        return False
    return isinstance(_entries().get(str(survey.id)), dict) or interview_offline.open_on_main(survey)


def usable(access, survey, now=None):
    """Whether the access opens anything now: not blocked, not expired, the guide there and not archived."""
    return (access is not None and survey is not None and access.survey_id == survey.id and survey.interview is not None
            and not survey.archived and not access.blocked and access.expires_at > (now or utcnow()))


def current(survey):
    """The interviewer of this guide in this browser (InterviewerAccess), or None. Checks at every request what
    can end it: revision, device, expiry, blocking, archiving, idle time."""
    if survey is None:
        return None
    entry = _entries().get(str(survey.id))
    if not isinstance(entry, dict):
        return None
    now = utcnow()
    access = db.session.get(InterviewerAccess, entry.get("a")) if isinstance(entry.get("a"), int) else None
    try:
        last = datetime.fromisoformat(entry.get("t", ""))
    except (TypeError, ValueError):
        last = None
    devices = {d.get("id"): d for d in (access.devices or [])} if access is not None else {}
    valid = usable(access, survey, now) and entry.get("r") == access.revision and entry.get("d") in devices
    if not valid or last is None or last <= now - timedelta(minutes=IDLE):
        if valid:  # idle: the device leaves the list, so that opening the link again does not count it twice
            _drop_device(access, entry["d"])
        _forget(survey)
        return None
    _touch(survey, entry, access, devices[entry["d"]], now)
    from flask import g

    g.interviewer_learning = bool(access.show_learning)  # the learning aids of this request (app/learning.py, on)
    return access


def _touch(survey, entry, access, device, now):
    """Note the request: in the session at once (the idle time), on the access and the device at most once a
    minute (the device's own "last", so that a second device in use does not look idle, see _stale)."""
    entries = dict(_entries())
    entries[str(survey.id)] = {**entry, "t": now.isoformat(timespec="seconds")}
    session[SESSION_KEY] = entries
    if (access.last_used_at is None or access.last_used_at <= now - timedelta(minutes=1)
            or _stale(device, now, minutes=1)):
        access.last_used_at = now
        access.devices = [{**d, "last": now.isoformat(timespec="seconds")} if d.get("id") == device.get("id") else d
                          for d in (access.devices or [])]
        db.session.commit()


def _stale(device, now, minutes=IDLE + 1):
    """Whether the device's last request lies `minutes` back. After IDLE minutes (and one more, as "last" is noted at
    most once a minute) its session has ended: it no longer counts towards max_devices (code review 2026-10-15, K1:
    every opening after an idle hour added a device, and on the third or fourth day the tablet was refused)."""
    try:
        last = datetime.fromisoformat(device.get("last") or "")
    except (TypeError, ValueError):
        return True
    return last <= now - timedelta(minutes=minutes)


def _drop_device(access, device_id):
    access.devices = [d for d in (access.devices or []) if d.get("id") != device_id]
    db.session.commit()


def _forget(survey):
    entries = dict(_entries())
    if entries.pop(str(survey.id), None) is not None:
        session[SESSION_KEY] = entries
        # remembered, so that the next page of this guide says "open the link again" instead of 404 or the sign-in of
        # the researchers (feedback 2026-11-06: reloading looked like being signed out of something unknown)
        session[ENDED_KEY] = ([s for s in session.get(ENDED_KEY, []) if s != survey.id] + [survey.id])[-5:]


ENDED_KEY = "iv_end"


def ended(survey):
    """Whether this browser held a link of this guide whose session has ended since."""
    return survey is not None and survey.id in (session.get(ENDED_KEY) or [])


def open_again(survey):
    """The answer for a page of a guide whose link session has ended: for a script 401 with "link", else the page of
    the link with "Bitte den Link erneut öffnen"."""
    if request.headers.get("X-Requested-With") == "fetch":
        from flask import jsonify, make_response

        return make_response(jsonify(ok=False, error="link"), 401)
    flash(de_en("Ihre Sitzung ist beendet. Bitte den Link erneut öffnen, den Sie von den Forschenden bekommen haben.",
                "Your session has ended. Please open the link you got from the researchers again."), "warning")
    return redirect(url_for("interviewer.start", code=survey.code))


def link_ended(code):
    """For the routes that let a link in (interviewer_or_signed_in, transcript_coding.signed_in_or_coder): the answer
    when nobody is signed in and the link of this guide has ended in this browser, else None."""
    if current_user.is_authenticated or not code:
        return None
    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.interview is None:
        return None
    if any_session() and current(survey) is not None:
        return None
    return open_again(survey) if ended(survey) else None


def any_session():
    return bool(_entries())


def interviewer_or_signed_in(view):
    """Instead of login_required on the routes of one interview: lets through a researcher who is signed in and a
    browser that holds an interviewer's session; `row_for` decides about the interview itself."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        gone = link_ended(kwargs.get("code"))
        if gone is not None:
            return gone
        if current_user.is_authenticated or any_session():
            return view(*args, **kwargs)
        # a request of a script (the interview view saving, a piece of the recording): 401 instead of the sign-in
        # page, so the page can say "sign in again" and keeps everything until then (Ralf 2026-10-22, offline I)
        if request.headers.get("X-Requested-With") == "fetch":
            from flask import jsonify, make_response

            abort(make_response(jsonify(ok=False, error="signin"), 401))
        return current_app.login_manager.unauthorized()

    wrapper.link_page = True  # the interviewers' address answers it (hosts.link_page)
    return wrapper


def guide(code):
    survey = db.session.scalar(db.select(Survey).filter_by(code=code))
    if survey is None or survey.interview is None:
        abort(404)
    return survey


def visible(row):
    """Whether an interviewer still opens this interview: until its transcript is checked (decision E)."""
    return not ((row.interview or {}).get("transcript") or {}).get("checked")


def mine(access, row):
    return row is not None and (row.interview or {}).get("access") == access.id and visible(row)


def actor(survey):
    """The interviewer asking about this guide, or None when a researcher (or nobody) asks. A researcher with a
    role on the guide is always the researcher, also in a browser that holds an interviewer's session."""
    if current_user.is_authenticated and survey.can(current_user, "viewer"):
        return None
    return current(survey)


def row_for(code, rid, need="editor", right=None):
    """(survey, interview) for a route of one interview. A researcher: as before (`need` on the guide, else the
    usual refusal). An interviewer: only an interview of their own access that they still open, and for `right`
    ("record", "transcribe") only when the access allows it; else 404, so that numbers tell nothing. What only admins
    of the guide may do (need="admin", deleting recordings) no interviewer may: a session as interviewer next to an
    account without that role deleted the recordings of real interviews (audit 2026-10-22, B-02)."""
    from app.interview import data as interview_data
    from app.interview import data_web as interview_data_web

    survey = guide(code)
    if current_user.is_authenticated and survey.can(current_user, need):
        return survey, interview_data_web.interview_row(survey, rid)
    access = current(survey) if need != "admin" else None
    if access is None:
        if current_user.is_authenticated:
            survey = interview_data.survey_of(code, need=need)  # the refusal a researcher got before
            return survey, interview_data_web.interview_row(survey, rid)
        abort(404)
    row = db.session.get(Response, rid)
    if (row is None or row.survey_id != survey.id or row.interview is None or not mine(access, row) or not access.may_interview
            or (right == "record" and not access.may_record) or (right == "transcribe" and not access.may_transcribe)):
        abort(404)
    return survey, row


def list_url(survey, rid=None):
    """Where the pages of one interview lead back to: the interviewer's list, or the researchers' page "Interviews";
    with `rid` (an action on a row) at that row, with the filters and order the form sent along (back_url)."""
    if actor(survey) is not None:
        return url_for("interviewer.home", code=survey.code)
    if rid:
        from app.interview.data_web import back_url

        return back_url(survey, rid)
    return url_for("interview_data.index", code=survey.code)


# --- the researchers' part (page "Interviews", section "Interviewende") ------------------------------------------


def _manage(code):
    from app.interview import data as interview_data

    return interview_data.survey_of(code, need="editor")  # decision G: "Bearbeiten" and "Admin"


MAX_BATCH = 50  # accesses made at once (a seminar), Ralf 2026-10-15: "direkt x Interviewer hinzufügen"
BATCH_KEY = "iv_batch"  # the last forms sent, so that sending one again (reload) makes nothing twice


def batch_token():
    """A token for one form "Interviewende hinzufügen": sending the same form again makes nothing a second time."""
    return secrets.token_urlsafe(9)


def _names(survey, form):
    """The names to add, as the links for persons on the survey side (surveys.add_value_links): one per line of
    "names" (or the single field "name"), or only a number ("Person 1", "Person 2", … after the highest one there).
    Returns (names, skipped names that already have an access, error)."""
    taken = {a.name.casefold() for a in accesses(survey)}
    lines = (form.get("names") or form.get("name") or "").splitlines()
    names, skipped, seen = [], [], set()
    for line in lines:
        name = " ".join(line.split())[:80]
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        (skipped if name.casefold() in taken else names).append(name)
    if not lines or not (names or skipped):
        try:
            count = int(form.get("count") or 0)
        except (TypeError, ValueError):
            count = 0
        if count <= 0:
            return [], [], de_en("Bitte einen Namen je Zeile oder eine Anzahl angeben.", "Please enter one name per line or a number.")
        if count > MAX_BATCH:
            return [], [], de_en("Höchstens {n} auf einmal.", "At most {n} at once.", n=MAX_BATCH)
        numbers = [int(n[7:]) for n in taken if n.startswith("person ") and is_whole(n[7:])]
        first = max(numbers, default=0) + 1
        return [f"Person {first + i}" for i in range(count)], [], None
    if len(names) > MAX_BATCH:
        return [], [], de_en("Höchstens {n} auf einmal, hier sind es {m}.", "At most {n} at once, here there are {m}.", n=MAX_BATCH, m=len(names))
    return names, skipped, None


def show_once(survey):
    """The link of an access just made or renewed, once: {"access", "url", "qr" (a data: address of the SVG)} or None."""
    import base64
    import hmac

    from app import secrets_box
    from app.links import qr

    new = session.pop("iv_new", None)
    if not isinstance(new, dict):
        return None
    key = secrets_box.decrypt(str(new.get("k") or ""))
    access = db.session.get(InterviewerAccess, new.get("a")) if isinstance(new.get("a"), int) else None
    if not key or access is None or access.survey_id != survey.id \
            or not hmac.compare_digest(access.token_hash, _digest(key)):
        return None
    url = link(survey, key)
    return {"access": access, "url": url, "qr": "data:image/svg+xml;base64," + base64.b64encode(qr(url)).decode()}


ACTIONS = ("link", "block", "unblock", "signout", "extend", "delete")


# --- the interviewers' part ----------------------------------------------------------------------------------------


def _guide_for_interviewer(code):
    return guide(code)


DEVICE_KINDS = (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android"), ("Windows", "Windows"),
                ("Macintosh", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux"))


def device_kind(agent):
    agent = agent or ""
    return next((name for needle, name in DEVICE_KINDS if needle in agent), de_en("Gerät", "Device"))


def _mine(code):
    survey = _guide_for_interviewer(code)
    return survey, current(survey)


def own_interviews(survey, access):
    """All interviews of the access, the ones handed over (transcript checked) included, which show without content."""
    from app.interview import data as interview_data

    return [r for r in interview_data.interviews(survey) if (r.interview or {}).get("access") == access.id]


def other_interviews(survey, access):
    """The interviews a link with "alle Interviews" reads but does not open: those of other people and of the
    researchers, and its own ones handed over (transcript checked); none for "eigene Interviews"."""
    from app.interview import data as interview_data

    if not sees_all(access):
        return []
    return [r for r in interview_data.interviews(survey) if (r.interview or {}).get("access") != access.id]


def next_label(survey, access):
    from app.interview import data as interview_data

    prefix = short(access.name)
    from app.interview import offline as interview_offline

    taken = {(r.interview or {}).get("label") for r in interview_data.interviews(survey)} | interview_offline.reserved_labels(survey)
    n = 1
    while f"{prefix}-{n:02d}" in taken:
        n += 1
    return f"{prefix}-{n:02d}"


def transcribe_on(access):
    """The transcription button follows the switch "Generative KI nutzen" of the researcher who made the access."""
    from app import ai_access
    from app.models import User

    by = db.session.get(User, access.created_by_id) if access.created_by_id else None
    return ai_access.ai_on(by) if by is not None else True


def access_of_key(key):
    """The interviewer access of a link's key, or None."""
    if not key:
        return None
    return db.session.scalar(db.select(InterviewerAccess).filter_by(token_hash=_digest(key)))


def delete_access(access):
    """Delete an interviewer access with its keys 1 to 9; the interviews stay, with the name (decision C).
    The caller commits."""
    db.session.execute(db.delete(CodingKey).where(CodingKey.actor_key == f"i:{access.id}"))
    db.session.delete(access)
