"""The pages of app/invite_links.py (the blueprint "invite_links"). Its logic stays in app/invite_links.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import csv
import io
import re

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import invite_links, invite_links_web
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import MemberInvite, SurveyMember, utcnow

bp = Blueprint("invite_links", __name__, url_prefix="/invite/links")


def _fresh_or(survey):
    from app import accounts_web

    return accounts_web.need_fresh(url_for("surveys.detail", survey_id=survey.id) + "#members")


def _shown(survey, rows):
    """The page that shows the links once (no-store: its content is the tokens)."""
    from app import invites, mail

    links = [{"invite": i, "token": t, "link": invites.link_of(t)} for i, t in rows]
    page = render_template("invites/links_made.html", survey=survey, links=links, mail_on=mail.enabled(),
                           role=SurveyMember.roles().get(rows[0][0].role, ("", ""))[0] if rows else "")
    response = current_app.make_response(page)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/survey/<int:survey_id>", methods=["POST"])
@login_required
def create(survey_id):
    from app.surveys import _back_to, get_survey

    survey = get_survey(survey_id, need="admin")
    again = _fresh_or(survey)
    if again:
        return again
    people, problems = invite_links.people_of(request.form)
    end_day, wrong = invite_links.parse_end(request.form.get("access_until"))
    days = int(request.form.get("days") or 0) if is_whole(request.form.get("days") or "") else 0
    role = request.form.get("role", "editor")
    if problems or wrong:
        for said in problems + ([wrong] if wrong else []):
            flash(said, "error")
        return _back_to(survey, url_for("surveys.detail", survey_id=survey.id) + "#members")
    made = invite_links_web.make(survey, people, role, days, end_day, current_user)
    if isinstance(made, str):
        flash(made, "error")
        return _back_to(survey, url_for("surveys.detail", survey_id=survey.id) + "#members")
    return _shown(survey, made)


@bp.route("/survey/<int:survey_id>/mail", methods=["POST"])
@login_required
def send(survey_id):
    """"Per Mail senden" on the page of the links: the token comes back from that page (the platform keeps only its
    hash), the mail goes to the address of the invitation."""
    from app import invites, mail, mailqueue
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    held = invite_links._held(survey, [request.form.get("token", "")])
    if not mail.enabled() or not held or not held[0][0].email:
        abort(400)
    invite, token = held[0]
    mailqueue.lock_account(current_user.id)
    if not mailqueue.room_for(current_user.id):
        return {"ok": False, "said": de_en("Ihr Konto hat die Grenze der E-Mails für 24 Stunden erreicht.",
                                            "Your account has reached the limit of emails for 24 hours.")}, 429
    mailqueue.record(current_user.id, "notice")  # the mail counts for the account's limit of mails
    db.session.commit()
    invites._send(invite, token, current_user, survey=survey)
    return {"ok": True, "said": de_en("An {e} gesendet.", "Sent to {e}.", e=invite.email)}


@bp.route("/survey/<int:survey_id>/csv", methods=["POST"])
@login_required
def as_csv(survey_id):
    """"Alle als CSV": name, address, link, valid until, access ends."""
    from app import invites, lang
    from app.surveys import get_survey
    from app.timeutil import fmt

    survey = get_survey(survey_id, need="admin")
    held = invite_links._held(survey, request.form.getlist("token"))
    if not held:
        abort(400)
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow([de_en("Name", "Name"), de_en("E-Mail-Adresse", "Email address"), de_en("Link", "Link"),
                     de_en("Link gültig bis", "Link valid until"), de_en("Zugang endet am", "Access ends on")])
    for invite, token in held:
        writer.writerow([invite_links._cell(invite.name), invite_links._cell(invite.email), invites.link_of(token),
                         fmt(invite.expires_at, lang=lang.current()),
                         fmt(invite.access_until, with_time=False, lang=lang.current()) if invite.access_until else ""])
    response = current_app.make_response(("﻿" + out.getvalue()).encode("utf-8"))
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", survey.title or "")[:40].strip("-") or "befragung"
    response.headers["Content-Disposition"] = f'attachment; filename="einladungslinks-{name}.csv"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<int:invite_id>/renew", methods=["POST"])
@login_required
def renew(invite_id):
    """"Neuer Link": the old link stops working, the new one holds as long as the old one did, shown once."""
    from app import invites, security_log
    from app.surveys import get_survey

    invite = db.session.get(MemberInvite, invite_id)
    if invite is None or not invite.survey_id or invite.name is None:
        abort(404)
    survey = get_survey(invite.survey_id, need="admin")
    again = _fresh_or(survey)
    if again:
        return again
    if not invites.authorised(invite) or invite.expires_at < utcnow():
        flash(de_en("Diese Einladung gilt nicht mehr. Bitte neu einladen.", "This invitation no longer holds. Please "
                    "invite again."), "error")
        return redirect(url_for("surveys.detail", survey_id=survey.id) + "#members")
    refused = invites.invite_refusal(current_user, survey=survey)  # a new link invites anew: the same rule as inviting
    if refused:
        flash(refused, "error")
        return redirect(url_for("surveys.detail", survey_id=survey.id) + "#members")
    token = invites.new_token(invite, current_user)
    db.session.commit()
    security_log.event("invitation_link_renewed", by=current_user.id, target=f"survey {survey.id}")
    return _shown(survey, [(invite, token)])
