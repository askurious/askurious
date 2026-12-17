"""The request's side of comments: a comment of the person at this browser, added, listed and taken back."""
from flask import session

from app import comments, webhooks
from app.diary import base as diary
from app.extensions import db
from app.ids import db_id
from app.models import Block, Item, PreviewComment


def add(survey, form, author, via, page=None, author_id=None, files=None):
    """Store a comment from the preview form; author_id: the signed-in researcher who wrote it; files: the request's
    files (the image comes as "shot"). Returns (comment, error); comment_shots.Refused when the image cannot be read
    now (too many from this sender, or the process busy decoding others)."""
    from app import comment_shots

    text = (form.get("text") or "").strip()[:comments.MAX_TEXT]
    if not text:
        return None, "Bitte einen Kommentar eingeben."
    block, item = None, None
    if form.get("whole") == "1":  # the box on the end page: the whole questionnaire, no block (comments.is_whole)
        target = comments.whole_label(_part_label(survey, form.get("part")))
    else:
        block = db.session.get(Block, form.get("block_id", type=db_id) or 0)
        if block is None or block.survey_id != survey.id:
            return None, "Unbekannter Block."
    if block is not None and form.get("item_id"):
        item = db.session.get(Item, form.get("item_id", type=db_id) or 0)
        if item is None or item.block_id != block.id:
            return None, "Unbekanntes Element."
    upload = files.get("shot") if files else None
    shot, width, height = None, None, None
    if upload is not None and upload.filename:
        if via == "phone":
            from app import limits

            if not limits.allow_phone_shot(survey):
                return None, "Über diesen Link sind heute schon sehr viele Bilder eingegangen. Bitte ohne Bild senden."
        try:
            from app.image_rights import FIELDS

            shot, width, height = comment_shots.store(
                survey, upload, attribution={field: form.get("shot_rights_" + field, "") for field in FIELDS})
        except comment_shots.Refused:  # busy: the route answers 429/503 (audit 2026-10-09b, O1)
            raise
        except ValueError as e:
            return None, str(e)
    if block is not None:
        target = comments.target_label(block, item)
    comment = PreviewComment(survey_id=survey.id, block_id=block.id if block else None, item_id=item.id if item else None,
                             target=target, page=None if block is None else page, qversion=survey.qversion or 1,
                             text=text, author=(author or "").strip()[:120], author_id=author_id, via=via,
                             shot=shot, shot_w=width, shot_h=height, env=comment_shots.env(form))
    db.session.add(comment)
    db.session.commit()
    webhooks.fire(survey, "comment.new")  # programs that asked for it are told, without the comment (app/webhooks.py)
    session[comments._key(survey)] = mine(survey) + [comment.id]
    return comment, None


def _part_label(survey, part):
    """The name of a part of a diary study the end page belonged to, "" outside one or for an unknown part."""
    if not part or not diary.is_diary(survey) or part not in diary.part_keys(survey):
        return ""
    return diary.part_label(part, survey)


def mine(survey):
    """Ids of the comments written in this browser during the current test run."""
    return list(session.get(comments._key(survey), []))


def forget_run(survey):
    session.pop(comments._key(survey), None)


def delete_own(survey, comment_id):
    """Delete a comment written in this browser during the current run. Returns True if deleted."""
    comment = db.session.get(PreviewComment, comment_id)
    if comment is None or comment.survey_id != survey.id or comment_id not in mine(survey):
        return False
    shot = comment.shot
    db.session.delete(comment)
    db.session.commit()
    session[comments._key(survey)] = [i for i in mine(survey) if i != comment_id]
    if shot:
        from app import comment_shots

        comment_shots.remove(survey.uid, shot)
    return True
