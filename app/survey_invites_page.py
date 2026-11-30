"""The pages of app/survey_invites.py (the blueprint "survey_invites"). Its logic stays in app/survey_invites.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import csv
import io
import re

from flask import Blueprint, abort, current_app, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app import survey_invites
from app.extensions import db
from app.lang import de_en
from app.models import Survey, SurveyInvite


bp = Blueprint("survey_invites", __name__, url_prefix="/surveys")


def _reply_to(survey):
    from app.models import UserLogin

    row = db.session.get(UserLogin, current_user.id) if current_user and current_user.is_authenticated else None
    return row.email if row is not None and row.email else None


# --- pages ----------------------------------------------------------------------------------------------------------


def _survey(survey_id):
    from app import auth, mail
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    if not mail.enabled() or survey.kind != "survey" or not auth.may_create_surveys(current_user):
        abort(404)
    return survey


def _back(survey):
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#einladungen")


@bp.route("/<sid:survey_id>/invitations/addresses", methods=["POST"])
@login_required
def addresses(survey_id):
    from app import audit

    survey = _survey(survey_id)
    text = request.form.get("addresses", "")
    upload = request.files.get("file")
    if upload is not None and upload.filename:
        raw = upload.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            flash(de_en("Die Datei ist größer als 5 MB.", "The file is larger than 5 MB."), "error")
            return _back(survey)
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text += "\n" + raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
    rows, bad = survey_invites.rows_of(text)
    if not rows:
        flash(de_en("Keine gültige E-Mail-Adresse gefunden.", "No valid email address found."), "error")
        return _back(survey)
    result = survey_invites.add(survey, rows)
    audit.note(f"+{result['added']}")
    parts = [de_en("{n} Adressen aufgenommen", "{n} addresses added", n=result["added"])]
    if result["twice"]:
        parts.append(de_en("{n} standen schon auf der Liste", "{n} were already on the list", n=result["twice"]))
    if result["optout"]:
        parts.append(de_en("{n} haben sich abgemeldet und werden nicht wieder aufgenommen",
                           "{n} opted out and are not added again", n=result["optout"]))
    if bad:
        parts.append(de_en("{n} Zeilen ohne gültige Adresse", "{n} lines without a valid address", n=bad))
    if result["full"]:
        parts.append(de_en("{n} über der Grenze von {m} Adressen", "{n} over the limit of {m} addresses",
                           n=result["full"], m=survey_invites.MAX_LIST))
    flash("; ".join(parts) + ".", "success" if result["added"] else "warning")
    return _back(survey)


@bp.route("/<sid:survey_id>/invitations/texts", methods=["POST"])
@login_required
def texts(survey_id):
    survey = _survey(survey_id)
    stored = dict(survey.panel or {})
    mail_cfg = dict(stored.get("invite_mail") or {})
    own = dict(mail_cfg.get("texts") or {})
    for lang in survey.languages or [survey.default_language]:
        entry = dict(own.get(lang) or {})
        for kind in ("invite", "reminder"):
            subject = " ".join(request.form.get(f"{kind}_subject_{lang}", "").split())[:200]
            body = request.form.get(f"{kind}_body_{lang}", "").replace("\r", "")[:5000].strip()
            if subject or body:
                if body and "{link}" not in body:
                    flash(de_en("Der Text braucht den Platzhalter {link}, sonst fehlt der persönliche Link.",
                                "The text needs the placeholder {link}, otherwise the personal link is missing."), "error")
                    return _back(survey)
                if survey_invites.link_glued(body):
                    flash(de_en("Nach {link} muss ein Leerzeichen oder ein Zeilenende folgen: Am persönlichen Link darf "
                                "nichts angehängt werden, sonst wären die Antworten nicht mehr anonym.",
                                "{link} must be followed by a space or a line break: nothing may be added to the "
                                "personal link, otherwise the answers would no longer be anonymous."), "error")
                    return _back(survey)
                entry[kind] = {"subject": subject, "body": body}
        own[lang] = entry
    days = []
    for name in ("reminder1", "reminder2"):
        value = request.form.get(name, type=int)
        if value and 1 <= value <= 60:
            days.append(value)
    mail_cfg.update(texts=own, reminders=sorted(set(days))[:survey_invites.MAX_REMINDERS], only=request.form.get("only") == "1")
    stored["invite_mail"] = mail_cfg
    survey.panel = stored
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/invitations/test", methods=["POST"])
@login_required
def test_mail(survey_id):
    from app import mail
    from app.models import UserLogin

    survey = _survey(survey_id)
    row = db.session.get(UserLogin, current_user.id)
    to = row.email if row is not None and row.email else None
    if to is None:
        flash(de_en("Ihr Konto hat keine E-Mail-Adresse. Hinterlegen Sie auf „Konto › Profil und Anmeldung“ eine Anmeldung mit E-Mail-Adresse.",
                    "Your account has no email address. Add a sign-in with an email address on “Account › Profile and sign-in”."), "error")
        return _back(survey)
    lang = request.form.get("lang") if request.form.get("lang") in (survey.languages or []) else survey.default_language
    kind = "reminder" if request.form.get("kind") == "reminder" else "invite"
    sample = SurveyInvite(survey_id=survey.id, name=current_user.name or "", lang=lang, email_hash="test")
    subject, body = survey_invites.compose(survey, sample, kind, value="beispiel")
    mail.send(to, "[Test] " + subject, body)
    flash(de_en("Test-E-Mail an {e} verschickt. Der Link darin ist ein Beispiel und gilt nicht.",
                "Test email sent to {e}. Its link is an example and does not work.", e=to), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/invitations/send", methods=["POST"])
@login_required
def send(survey_id):
    from app import audit, mailqueue

    survey = _survey(survey_id)
    if survey.status != Survey.RUNNING:
        flash(de_en("Einladungen gehen erst raus, wenn die Befragung läuft.", "Invitations go out only while the survey runs."),
              "error")
        return _back(survey)
    kind = "reminder" if request.form.get("kind") == "reminder" else "invite"
    if kind == "invite":
        query = db.select(SurveyInvite).filter_by(survey_id=survey.id, status=SurveyInvite.OPEN, sends=0)
    else:
        query = db.select(SurveyInvite).filter(
            SurveyInvite.survey_id == survey.id, SurveyInvite.status.in_((SurveyInvite.OPEN, SurveyInvite.STARTED)),
            SurveyInvite.sends >= 1)
    queued, left = survey_invites.queue(survey, kind, query, reply_to=_reply_to(survey))
    audit.note(f"{kind} {queued}")
    mailqueue.kick()
    if left:
        flash(de_en("{n} E-Mails sind unterwegs; {m} weitere überschreiten die Tagesgrenze ({d} je Befragung, {a} je Konto). "
                    "Senden Sie sie morgen.",
                    "{n} emails are on their way; {m} more exceed the daily limit ({d} per survey, {a} per account). "
                    "Send them tomorrow.", n=queued, m=left, d=current_app.config.get("INVITES_PER_DAY"),
                    a=current_app.config.get("MAIL_PER_ACCOUNT_DAY")), "warning")
    else:
        flash(de_en("{n} E-Mails sind unterwegs.", "{n} emails are on their way.", n=queued), "success")
    return _back(survey)


@bp.route("/<sid:survey_id>/invitations.csv")
@login_required
def export(survey_id):
    from flask import Response as FlaskResponse

    from app.export import safe_text

    survey = _survey(survey_id)
    names = {SurveyInvite.OPEN: de_en("offen", "open"), SurveyInvite.STARTED: de_en("begonnen", "started"),
             SurveyInvite.DONE: de_en("teilgenommen", "took part"), SurveyInvite.OPTOUT: de_en("abgemeldet", "opted out")}
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow([de_en("E-Mail", "Email"), de_en("Name", "Name"), de_en("Sprache", "Language"),
                     de_en("Stand", "State"), de_en("E-Mails", "Emails"), de_en("Fehler", "Error")])
    for i in db.session.scalars(db.select(SurveyInvite).filter_by(survey_id=survey.id).order_by(SurveyInvite.id)):
        if i.status == SurveyInvite.OPTOUT:
            continue  # the address is gone
        writer.writerow([safe_text(c) for c in (i.email, i.name, i.lang, names.get(i.status, i.status), i.sends,
                                                de_en("ja", "yes") if i.failed else "")])
    filename = re.sub(r"[^A-Za-z0-9_-]+", "_", f"einladungen-{survey.public_key}") + ".csv"
    return FlaskResponse("﻿" + out.getvalue(), mimetype="text/csv; charset=utf-8",
                         headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


@bp.route("/<sid:survey_id>/invitations/delete", methods=["POST"])
@login_required
def delete(survey_id):
    survey = _survey(survey_id)
    survey_invites.remove_all(survey)
    db.session.commit()
    flash(de_en("Adressliste gelöscht; abgemeldete Adressen bleiben nur als Prüfwert, damit sie nicht wieder aufgenommen werden.",
                "Address list deleted; opted-out addresses stay only as a check value, so they are not added again."),
          "success")
    return _back(survey)


# --- links per person by mail (M7a) ------------------------------------------------------------------------------------


@bp.route("/<sid:survey_id>/value-links/mail", methods=["POST"])
@login_required
def value_links_mail(survey_id):
    """Send each person of "Eigene Links für Personen" their participation link (and dashboard link) by mail. The
    addresses come with the form and are not stored beyond the queue."""
    from app import auth, boards, links, mail, mailqueue, passwords
    from app.panel import entry as panel
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    if not mail.enabled() or not auth.may_create_surveys(current_user):
        abort(404)
    shares = boards.value_share_urls(survey)
    labels = panel.value_labels(survey)
    note = request.form.get("note", "").replace("\r", "").strip()[:2000]
    count = 0
    mailqueue.lock_account(current_user.id)  # a second request at the same moment counts after this one (E1)
    room = mailqueue.room_for(current_user.id)
    wanted = sum(1 for k, v in request.form.items() if k.startswith("mail:") and passwords.normal_email(v))
    mailqueue.announce(current_user, min(room, wanted), survey)
    over, bad = 0, []
    for key, value in request.form.items():
        if not key.startswith("mail:"):
            continue
        _, name, val = key.split(":", 2)
        allowed = next((p for p in panel.config(survey)["params"] if p["name"] == name), None)
        if allowed is None or val not in (allowed.get("allowed") or []):
            continue
        email = passwords.normal_email(value)
        if email is None:
            if value.strip():  # typed but no address: said below, so nobody waits for a mail that never left
                bad.append(labels.get(name, {}).get(val) or val)
            continue
        if count >= room:
            over += 1
            continue
        label = labels.get(name, {}).get(val, "")
        link = links.participant_url(survey, [(name, val)])
        board = shares.get((name, val))
        body = de_en("Guten Tag {n},\n\nIhr eigener Link zur Befragung „{t}“:\n\n{l}\n",
                     "Hello {n},\n\nyour own link to the survey “{t}”:\n\n{l}\n", n=label, t=survey.title, l=link)
        if board:
            body += de_en("\nWie viele über Ihren Link teilgenommen haben, sehen Sie hier:\n\n{b}\n",
                          "\nHow many took part through your link, you see here:\n\n{b}\n", b=board)
        if note:
            body += "\n" + note + "\n"
        mailqueue.enqueue(email, de_en("Ihr Link zur Befragung „{t}“", "Your link to the survey “{t}”", t=survey.title),
                          re.sub(r"[ \t]+,", ",", body) + mail.signature(), kind="links", survey_id=survey.id,
                          reply_to=_reply_to(survey), sender_id=current_user.id)
        count += 1
    db.session.commit()
    mailqueue.kick()
    flash(de_en("{n} E-Mails mit Links sind unterwegs.", "{n} emails with links are on their way.", n=count),
          "success" if count else "warning")
    if bad:
        flash(de_en("Nicht verschickt, die E-Mail-Adresse ist ungültig: {v}.",
                    "Not sent, the email address is not valid: {v}.", v=", ".join(bad)), "error")
    if over:
        flash(de_en("{m} weitere überschreiten die Grenze von {a} E-Mails je Konto und Tag. Senden Sie sie morgen.",
                    "{m} more exceed the limit of {a} emails per account and day. Send them tomorrow.", m=over,
                    a=current_app.config.get("MAIL_PER_ACCOUNT_DAY")), "warning")
    return redirect(url_for("surveys.field", survey_id=survey.id) + "#value-links")
