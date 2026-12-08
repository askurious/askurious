"""Feedback: researchers report bugs and suggestions via the bug icon in the header; the
operator (admins) reads and closes them on /feedback/. Suggestions for new scales come from
the Konstrukte page and are filed with the tag "Scale suggestion"."""
import re
from datetime import time as clock
from datetime import timedelta

from app import lang, mail
from app.extensions import db
from app.lang import de_en
from app.models import Feedback, UserLogin, utcnow
from app.timeutil import fmt, local_to_utc, local_today, to_local

PER_DAY = 50  # per person; the list is read by people


def _safe_page(value):
    from app.links import local_path

    return local_path((value or "").strip()[:500])


def _attach(item, upload):
    """The image sent along (one per feedback, E2) onto `item`; the message why not, else None. A refused image never
    stops the text (E5): it is saved without."""
    from app import feedback_shots

    if upload is None or not upload.filename:
        return None
    try:
        item.shot, item.shot_w, item.shot_h = feedback_shots.store(upload)
    except ValueError as e:
        return str(e)
    return None


DOI_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)\Z", re.I)
SCALE_FIELDS = (("title", "Titel"), ("description", "Beschreibung"), ("justification", "Begründung"),
                ("reference", "Quelle"))
SCALE_FIELDS_EN = {"title": "Title", "description": "Description", "justification": "Justification", "reference": "Source"}


# what the operators did about a complaint (Art. 17(3) DSA asks for the measure and its reasons; copyright audit
# 2026-10-16, U11): key -> (German, English)
MEASURES = {
    "none": ("keine Maßnahme", "no measure"),
    "removed": ("Inhalt entfernt oder gesperrt", "content removed or disabled"),
    "survey": ("Befragung gesperrt", "survey suspended"),
    "account": ("Konto gesperrt", "account suspended"),
}
_ADDRESS = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")


def open_count():
    return db.session.scalar(db.select(db.func.count(Feedback.id)).filter(Feedback.status == "new")) or 0


# the kinds of feedback by severity, as the desk display names them (Feedback.SEVERITIES)
DISPLAY_KINDS = {3: "error", 2: "annoying", 1: "suggestion", Feedback.COMPLAINT: "complaint"}
DISPLAY_DAYS = 7


def display_counts(now=None):
    """Only counts, for the desk display of the site admins (/api/v1/monitoring, Ralf 2026-12-08): the open feedback
    per kind (scale suggestions count as suggestions) and the new feedback of each of the last DISPLAY_DAYS local days,
    today last. Never a text, page, name or contact. now: naive UTC."""
    now = now or utcnow()
    open_ = dict.fromkeys(DISPLAY_KINDS.values(), 0)
    for severity, n in db.session.execute(db.select(Feedback.severity, db.func.count(Feedback.id))
                                          .filter(Feedback.status == "new").group_by(Feedback.severity)):
        if severity in DISPLAY_KINDS:
            open_[DISPLAY_KINDS[severity]] += n
    today = local_today(now)
    first = today - timedelta(days=DISPLAY_DAYS - 1)
    new = [0] * DISPLAY_DAYS
    for created in db.session.scalars(db.select(Feedback.created_at).filter(
            Feedback.created_at >= local_to_utc(first, clock(0)), Feedback.created_at <= now)):
        day = (to_local(created).date() - first).days
        if 0 <= day < DISPLAY_DAYS:
            new[day] += 1
    return {"open": open_, "new": new}


CONTACT_YEARS = 3  # name and address of a settled complaint go after this many years (Ralf 2026-11-12)


def forget_contacts(now=None):
    """Hourly (lifecycle._rare_sweeps): the name and address of complaints settled CONTACT_YEARS ago are emptied; the
    complaint itself, its decision and case number stay as the record. A complaint settled before 0122 gets its
    settling time now, so its three years start at the first look. Returns how many were emptied."""
    now = now or utcnow()
    rows = db.session.scalars(db.select(Feedback).where(Feedback.severity == Feedback.COMPLAINT,
                                                        Feedback.status == "done")).all()
    emptied = 0
    for item in rows:
        if item.done_at is None:
            item.done_at = now
        elif item.contact and item.done_at <= now - timedelta(days=365 * CONTACT_YEARS + 1):
            item.contact = ""
            emptied += 1
    db.session.commit()  # commit: job
    return emptied


def record_decision(item, by, measure_de, reason):
    """Keep the decision on a complaint with its reasons and close it; the caller commits and tells."""
    when = fmt(utcnow(), lang="de")
    item.message = f"{item.message}\n\n--- Entscheidung {when} ({by.display_name}): {measure_de}\n{reason}"[:20000]
    item.status = "done"
    item.done_at = utcnow()


def admin_addresses(survey):
    """The addresses of the admins of a survey that have one (for a decision on a complaint)."""
    out = []
    for m in survey.admins():
        login = db.session.get(UserLogin, m.user_id) if m.user_id else None
        if login is not None and login.email:
            out.append(login.email)
    return out


def listed(show):
    """The feedback for the admins' list: open ones only, or all with show="all"; open first, severe first."""
    stmt = db.select(Feedback).order_by(Feedback.status, Feedback.severity.desc(), Feedback.created_at.desc())
    if show != "all":
        stmt = stmt.filter(Feedback.status == "new")
    return list(db.session.scalars(stmt))


def set_done(item, done):
    """Mark `item` done or open again. The caller commits. True when it was open and is done now: then the caller
    tells the person who sent it, after the commit (tell_done)."""
    newly = bool(done) and item.status != "done"
    item.status = "done" if done else "new"
    item.done_at = utcnow() if done else None
    return newly


def tell_done(item, by=None):
    """One mail to the researcher who sent `item` that it is done (Ralf, 2026-12-08): to the address of their account,
    in their language, with the start of their text. Not for complaints (the decision has its own mail, see decide()
    in app/feedback_page.py), not to `by` themselves, not without mail or an address; nothing when it is opened
    again. True when the mail went to the queue."""
    if item.severity == Feedback.COMPLAINT or item.user_id is None or item.user is None or not mail.enabled():
        return False
    if by is not None and getattr(by, "id", None) == item.user_id:
        return False
    row = db.session.get(UserLogin, item.user_id)
    if row is None or not row.email:
        return False
    text = " ".join((item.message or "").split())
    text = text if len(text) <= 300 else text[:299].rstrip() + "…"
    with mail.in_language(lang.of(item.user)):
        when = fmt(item.created_at, with_time=False, lang="en" if lang.english() else "de")
        mail.send(row.email, de_en("Askurious: Ihre Rückmeldung ist erledigt", "Askurious: your feedback has been dealt with"),
                  de_en("Guten Tag {name},\n\nIhre Rückmeldung vom {d} ist erledigt:\n\n„{text}“\n\n"
                        "Danke, dass Sie sie geschickt haben.",
                        "Hello {name},\n\nyour feedback of {d} has been dealt with:\n\n“{text}”\n\n"
                        "Thank you for sending it.", name=item.user.name, d=when, text=text) + mail.signature())
    return True


def add(item):
    """A new piece of feedback. The caller commits."""
    db.session.add(item)


def add_complaint(survey, tag, message, contact, page):
    """A complaint about a survey from its participants' side (Art. 16 DSA): always kept and listed on /feedback/.
    The caller commits."""
    item = Feedback(severity=Feedback.COMPLAINT, tag=tag, survey_id=survey.id,
                    message=f"Befragung {survey.code} „{survey.title}“\n\n{message[:5000]}", contact=contact[:200],
                    page=page)
    db.session.add(item)
    return item
