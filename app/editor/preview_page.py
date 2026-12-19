"""The pages of the preview of a questionnaire (blueprint "editor"): the preview itself, its answers and the test
run. What the preview builds stands in app/editor/preview.py, which has no pages (architecture review 2026-11-29,
E5)."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import access, comments, comments_view, undo
from app.editor import preview, preview_web
from app.editor.base import _block_name, _get_block, _is_consent_block, _lang, _require_draft, bp
from app.extensions import db
from app.ids import db_id
from app.lang import de_en
from app.surveys import get_survey


@bp.route("/preview", methods=["GET", "POST"])
@login_required
def preview_survey(survey_id):
    """Test run of the whole questionnaire with all checks active (answers are never counted)."""
    survey = get_survey(survey_id)
    from app import theme

    theme.preview_side(survey)  # ?scheme=light|dark|auto from the preview bar: remembered before any redirect
    # an example survey seen only as one (access.showcase_only): no comments, they would mix the notes of everyone
    may_comment = not access.showcase_only(current_user, survey)
    return preview_web._run_preview(survey, _lang(survey), lambda **kw: url_for("editor.preview_survey", survey_id=survey.id, **kw),
                        on_phone=False,
                        comment_url=url_for("editor.preview_comment", survey_id=survey.id) if may_comment else None)


@bp.route("/preview/comment", methods=["POST"])
@login_required
def preview_comment(survey_id):
    """A comment from the editor preview (any member, also "Ansehen")."""
    from app import comment_shots, comments_web

    survey = get_survey(survey_id)
    if access.showcase_only(current_user, survey):
        abort(403)
    try:
        comment, error = comments_web.add(survey, request.form, current_user.display_name, "editor",
                                      page=request.form.get("page", type=int), author_id=current_user.id,
                                      files=request.files)
    except comment_shots.Refused as e:
        return {"error": str(e)}, e.status
    return ({"error": error}, 400) if error else comments.as_dict(comment)


@bp.route("/preview/comment/<int:comment_id>/shot")
@login_required
def preview_comment_shot(survey_id, comment_id):
    """The image of a comment, for every member of the survey (preview and comments page); not for who sees an
    example survey only as one: the team's notes stay with the team (access.showcase_only; audit 2026-10-11, M6)."""
    survey = get_survey(survey_id)
    if access.showcase_only(current_user, survey):
        abort(404)
    return preview_web._comment_shot(survey, comment_id)


@bp.route("/preview/comment/<int:comment_id>/delete", methods=["POST"])
@login_required
def preview_comment_delete(survey_id, comment_id):
    from app import comments_web

    survey = get_survey(survey_id)
    return ({"ok": True}) if comments_web.delete_own(survey, comment_id) else ({"error": "nicht möglich"}, 403)


def _comment_filter(values):
    """What the comments page is narrowed to, from its address or the hidden fields of its forms."""
    return {"item_id": values.get("item", type=db_id), "block_id": values.get("block", type=db_id),
            "part": values.get("part")}


@bp.route("/comments")
@login_required
def comments_page(survey_id):
    """The comments from test runs: all, or only those on an element (?item=) or a block (?block=, &part=)."""
    survey = get_survey(survey_id)
    if access.showcase_only(current_user, survey):  # the team's notes on an example survey stay with the team
        abort(404)
    show = request.args.get("show", "open")
    view = comments_view.view(survey, comments.all_for(survey), show, **_comment_filter(request.args))
    return render_template("editor/comments.html", survey=survey, view=view, show=show, lang=_lang(survey),
                           labels=preview._comment_status_labels(), can_edit=survey.can(current_user, "editor"),
                           env_label=__import__("app.comment_shots", fromlist=["env_label"]).env_label,
                           any_shots=comments.any_shots(survey))


@bp.route("/comments/<int:comment_id>", methods=["POST"])
@login_required
def handle_comment(survey_id, comment_id):
    from app.models import PreviewComment

    survey = get_survey(survey_id)
    comment = db.session.get(PreviewComment, comment_id)
    if comment is None or comment.survey_id != survey.id:
        abort(404)
    if request.form.get("remove_shot"):
        comments.remove_shot(survey, comment)
        flash(de_en("Das Bild ist entfernt; der Kommentar bleibt.", "The image is removed; the comment stays."), "success")
    else:
        comments.handle(comment, request.form.get("status", ""), current_user, request.form.get("note", ""))
    keep = _comment_filter(request.form)  # back to the same list, not to all comments
    return redirect(url_for("editor.comments_page", survey_id=survey.id, show=request.form.get("show", "open"),
                            item=keep["item_id"], block=keep["block_id"], part=keep["part"])
                    + f"#comment-{comment.id}")


@bp.route("/blocks/<int:block_id>/preview")
@login_required
def preview_block(survey_id, block_id):
    """Start the test run at this block's first page."""
    survey = get_survey(survey_id)
    block = _get_block(survey, block_id)
    # the page number depends on this test run's order (flow, loops, randomisation): the preview looks it up
    from app.diary import base as diary

    if diary.is_diary(survey):  # a diary study: the preview of the block's part (one part per test run)
        return redirect(url_for("editor.preview_survey", survey_id=survey.id, lang=_lang(survey), block=block.id,
                                part=diary.part_of(block)))
    return redirect(url_for("editor.preview_survey", survey_id=survey.id, lang=_lang(survey), block=block.id))


@bp.route("/blocks/<int:block_id>/loop", methods=["GET", "POST"])
@login_required
def loop_table(survey_id, block_id):
    """"🔁 Schleife" on a block: open its loop on the Ablauf page, or (POST) put the block into a new loop."""
    from app import flow, loops

    survey = get_survey(survey_id)
    block = _get_block(survey, block_id)
    lang = _lang(survey)
    if _is_consent_block(block):
        flash(de_en("Die Einwilligung kann nicht wiederholt werden. Richten Sie die Schleife am Block mit Ihren Fragen ein.",
                    "The consent cannot be repeated. Set up the loop on the block with your questions."), "warning")
        return redirect(url_for("editor.index", survey_id=survey.id, lang=lang))
    node = loops.node_of(block)
    if node is None:
        if request.method != "POST" or not _require_draft(survey):
            return redirect(url_for("flow_page.index", survey_id=survey.id, lang=lang))
        step = undo.begin(survey)
        nid = loops.wrap_block(survey, block)
        flow.normalize(survey)
        step.done(undo.both("Schleife um „{name}“ angelegt", "Loop around “{name}” created", name=_block_name(block)),
                  page="flow", node=nid)
        db.session.commit()
        return redirect(url_for("flow_page.loop_node", survey_id=survey.id, nid=nid, lang=lang))
    return redirect(url_for("flow_page.loop_node", survey_id=survey.id, nid=node["id"], lang=lang))
