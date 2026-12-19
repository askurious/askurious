"""Comments from test runs (preview in the editor or on a phone): add, list, handle, export.

A comment belongs to an item on a preview page or to the whole page (item_id None) and always to a block.
Whoever wrote a comment may delete it during the same test run (remembered in the session; "Von vorn"
starts a new run and forgets it). Researchers mark comments as resolved or ignored (with an optional note); open comments flag the item and
the block in the editor. The export (comments.csv) lists all comments and how they were handled.

A comment may carry one image of the page (app/comment_shots.py) and always the labels of where it was written
(device, browser, window size, language, colour scheme). With images the export is a ZIP with comments.csv and bilder/.
"""
import csv
import io
from typing import NamedTuple

from app.comments_view import GONE, PAGE, homes, place
from app.extensions import db
from app.models import PreviewComment, utcnow

MAX_TEXT = 4000
STATUS_LABELS = {PreviewComment.OPEN: "offen", PreviewComment.RESOLVED: "erledigt", PreviewComment.IGNORED: "ignoriert"}
STATUS_LABELS_EN = {PreviewComment.OPEN: "open", PreviewComment.RESOLVED: "done", PreviewComment.IGNORED: "ignored"}


def status_labels():
    """The states of a comment (STATUS_LABELS) in the language of the page."""
    from app.lang import english

    return STATUS_LABELS_EN if english() else STATUS_LABELS


TARGET_MAX = 300  # PreviewComment.target


def target_label(block, item, lang=None):
    """"<block title> · <element code>"; the title shortened so that it fits the column (a title has up to 300
    characters, and PostgreSQL refused the comment with a 500: code review 2026-10-07, D4)."""
    name = (block.title(lang) if block else "") or "Block"
    tail = " · ganze Seite" if item is None else f" · {item.code}"
    return (name[:max(TARGET_MAX - len(tail), 1)] + tail)[:TARGET_MAX]


WHOLE = "Ganzer Fragebogen"  # the place of a comment on the whole questionnaire (end page of a test run)


def whole_label(part_label=""):
    """"Ganzer Fragebogen", in a diary study with the part whose end page it was written on (" · <part>")."""
    return (WHOLE + (f" · {part_label}" if part_label else ""))[:TARGET_MAX]


def is_whole(comment):
    """A comment on the whole questionnaire: no block and no element (comments read in always name a block)."""
    return comment.block_id is None and comment.item_id is None


def _key(survey):
    return f"pc{survey.id}"


def remove_shot(survey, comment):
    """"Bild entfernen" on the comments page: the comment stays, its image goes."""
    from app import comment_shots

    shot = comment.shot
    comment.shot, comment.shot_w, comment.shot_h = None, None, None
    db.session.commit()
    if shot:
        comment_shots.remove(survey.uid, shot)


def as_dict(c, own=True):
    from app import names
    from app.timeutil import to_local

    return {"id": c.id, "own": own, "text": c.text, "author": names.of_id(c.author_id, c.author or "Testperson"),
            "target": c.target,
            "item_id": c.item_id, "status": c.status, "created": to_local(c.created_at).strftime("%d.%m.%Y %H:%M"),
            "shot": bool(c.shot)}


def any_shots(survey):
    return db.session.scalar(db.select(db.func.count(PreviewComment.id)).filter(
        PreviewComment.survey_id == survey.id, PreviewComment.shot.is_not(None))) > 0


def for_page(survey, block, items):
    """Open comments on this page (its items or the whole page), newest first. Those on an item come with it when it
    was moved to this block after they were written."""
    ids = [i.id for i in items]
    q = db.select(PreviewComment).filter_by(survey_id=survey.id, status=PreviewComment.OPEN).filter(db.or_(
        PreviewComment.item_id.in_(ids),
        db.and_(PreviewComment.item_id.is_(None), PreviewComment.block_id == block.id)))
    return db.session.scalars(q.order_by(PreviewComment.created_at.desc())).all()


def for_end(survey):
    """Open comments on the whole questionnaire, newest first: the list under the box on the end page."""
    q = db.select(PreviewComment).filter_by(survey_id=survey.id, status=PreviewComment.OPEN, block_id=None, item_id=None)
    return db.session.scalars(q.order_by(PreviewComment.created_at.desc())).all()


class OpenCounts(NamedTuple):
    """Open comments for the flags in the editor. The number of a block is the sum of those of its items and of
    `rest` ({block id: {PAGE: n, GONE: n}}); total also counts those on the whole questionnaire."""
    by_item: dict
    by_block: dict
    rest: dict
    total: int


def open_counts(survey):
    by_item, by_block, rest, total, home = {}, {}, {}, 0, homes(survey)
    for c in db.session.scalars(db.select(PreviewComment).filter_by(survey_id=survey.id, status=PreviewComment.OPEN)):
        total += 1
        block, at = place(c, home)
        if not block:
            continue
        by_block[block] = by_block.get(block, 0) + 1
        spots = rest.setdefault(block, {}) if at in (PAGE, GONE) else by_item
        spots[at] = spots.get(at, 0) + 1
    return OpenCounts(by_item, by_block, rest, total)


def all_for(survey):
    return db.session.scalars(db.select(PreviewComment).filter_by(survey_id=survey.id)
                              .order_by(PreviewComment.created_at.desc())).all()


def handle(comment, status, user, note=""):
    if status not in STATUS_LABELS:
        return
    comment.status = status
    comment.note = (note or "").strip()[:MAX_TEXT] or comment.note
    if status == PreviewComment.OPEN:
        comment.handled_by, comment.handled_by_id, comment.handled_at = "", None, None
    else:
        comment.handled_by, comment.handled_at = (getattr(user, "display_name", "") or "")[:120], utcnow()
        comment.handled_by_id = getattr(user, "id", None)
    db.session.commit()


def to_csv(survey):
    from app import comment_shots, image_rights, names
    from app.export import safe_text
    from app.timeutil import to_local

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["comment_id", "created", "author", "via", "questionnaire_version", "page", "block_item", "text",
                "status", "handled_by", "handled_at", "note", "image", "device", "system", "browser", "window",
                "language", "colour_scheme"] + ["image_" + field for field in image_rights.FIELDS])
    for c in sorted(all_for(survey), key=lambda c: c.created_at):
        e = c.env or {}
        rights = comment_shots.attribution(survey.uid, c.shot)
        w.writerow([safe_text(v) for v in (
            c.id, to_local(c.created_at).strftime("%Y-%m-%d %H:%M"), names.of_id(c.author_id, c.author), c.via,
            c.qversion, c.page or "", c.target, c.text, c.status, names.of_id(c.handled_by_id, c.handled_by),
            to_local(c.handled_at).strftime("%Y-%m-%d %H:%M") if c.handled_at else "", c.note,
            comment_shots.zip_name(c), e.get("device", ""), e.get("os", ""), e.get("browser", ""), e.get("size", ""),
            e.get("lang", ""), e.get("scheme", ""),
            *(" | ".join(rights.get(field, [])) for field in image_rights.FIELDS))])
    return "﻿" + buf.getvalue()


def open_count(survey):
    """How many comments of the pretest are still open."""
    return db.session.scalar(db.select(db.func.count()).select_from(PreviewComment)
                             .filter_by(survey_id=survey.id, status=PreviewComment.OPEN))
