"""The researcher's preview of a survey and its comments."""
from flask import url_for
from flask_login import current_user

from app import access, item_jump
from app.extensions import db


PREVIEW_KEY = "preview_responses"


def _comment_status_labels():
    """The states of a comment in the language of the page (the German ones are comments.STATUS_LABELS)."""
    from app import comments

    return comments.status_labels()
# a pretest link for test persons without an account (UI audit 2026-10-04, R11): the same signed link, valid for a
# chosen number of days; "alle ungültig machen" raises a counter in survey.panel that every link carries
PRETEST_DAYS = (1, 7, 30)


def _share_serializer():
    from flask import current_app
    from itsdangerous import URLSafeTimedSerializer

    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="preview-share")


def pretest_generation(survey):
    return int((survey.panel or {}).get("pretest_gen") or 0)


def sign_in_version(user_id):
    """The account's session_version (0 without a sign-in row): blocking, a new or removed password and "Überall
    abmelden" raise it, and every pretest link made before ends with it (app/editor/share.py, _shared_survey)."""
    from app.models import UserLogin

    return int(db.session.scalar(db.select(UserLogin.session_version).where(UserLogin.user_id == user_id)) or 0)


def share_url(survey, days=1):
    """Signed link to this survey's preview, valid `days` days (the phone link of the preview: 1), bound to the
    current researcher, the version of their sign-in and the survey's current generation of pretest links."""
    from app.hosts import participant_base

    days = days if days in PRETEST_DAYS else 1
    data = {"s": survey.id, "user": current_user.id, "d": days, "g": pretest_generation(survey),
            "v": sign_in_version(current_user.id)}
    if access.showcase_only(current_user, survey):
        data.update(d=1, x=1)  # the phone link of someone who sees an example survey only as one: valid while it is one
    token = _share_serializer().dumps(data)
    return participant_base() + url_for("preview_share.run", token=token)


def qr_svg(url):
    import segno

    # omitsize: viewBox only, so the SVG scales with its container
    return segno.make(url, error="m").svg_inline(scale=4, border=2, dark="#1c1c1a", omitsize=True)


def _jumped_over(survey, response, params, lang):
    """[(filter question and rule, variable names)] of the elements a jump left out right before or on the page shown
    (app/item_jump.py), so that a tester sees why they are missing."""
    from app import runtime

    layout, position = response.layout, response.position or 0
    answers = {**runtime.load_answers(response), **{f"p:{k}": v for k, v in params.items()}}
    items = {i.id: i for b in survey.blocks for i in b.items}
    conds = runtime.page_conditions(survey, layout)
    before = next((n for n in range(position - 1, -1, -1) if not runtime.is_marker(layout["pages"][n])
                   and runtime.applicable(survey, layout, n, answers, conds=conds)), -1)  # the page shown before
    out, seen = {}, set()
    for spec in layout["pages"][before + 1:position + 1]:
        view = runtime.row_view(answers, spec.get("row"))
        for item in (items[i] for i in spec.get("items", []) if i in items and i not in seen):
            found = item_jump.active(item, view)
            if found:
                seen.add(item.id)
                why = " / ".join(dict.fromkeys(f"{source.code}, {item_jump.rule_text(source, rule, lang, shown=True)}"
                                               for source, rule in found))
                out.setdefault(why, []).append(item.code)
    return [(why, ", ".join(codes)) for why, codes in out.items()]


# --- Loops (stimulus table of a block) -------------------------------------------------------


