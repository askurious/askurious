"""Feedback: researchers report bugs and suggestions via the bug icon in the header; the
operator (admins) reads and closes them on /feedback/. Suggestions for new scales come from
the Konstrukte page and are filed with the tag "Scale suggestion"."""
import re

from flask import abort, flash, request

from app.extensions import db
from app.lang import de_en
from app.models import Feedback, utcnow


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


CONTACT_YEARS = 3  # name and address of a settled complaint go after this many years (Ralf 2026-11-12)


def forget_contacts(now=None):
    """Hourly (lifecycle._rare_sweeps): the name and address of complaints settled CONTACT_YEARS ago are emptied; the
    complaint itself, its decision and case number stay as the record. A complaint settled before 0122 gets its
    settling time now, so its three years start at the first look. Returns how many were emptied."""
    from datetime import timedelta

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
