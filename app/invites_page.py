"""The pages of app/invites.py (the blueprint "invites"). Its logic stays in app/invites.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import time

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import brand, invites
from app.extensions import db
from app.lang import de_en
from app.models import MemberInvite, SurveyMember, User, WorkGroupMember, utcnow


bp = Blueprint("invites", __name__, url_prefix="/invite")


def _invalid():
    flash(de_en("Diese Einladung ist nicht mehr gültig: Sie wurde schon angenommen, zurückgezogen oder ist abgelaufen. "
                "Bitte fragen Sie die Person, die Sie eingeladen hat.",
                "This invitation is no longer valid: it was already accepted, withdrawn or has expired. Please ask the "
                "person who invited you."), "error")
    return redirect(url_for("public.index"))


@bp.route("/<token>", methods=["GET", "POST"])
def accept(token):
    """The link of an invitation: signed in, accept with one click; else sign in with ORCID, or choose a password
    for a new account with the invited address."""
    from app import limits, mail, passwords

    if not limits.allow_invite_try(count=False):
        abort(429)  # too many links that led nowhere from this sender (security audit 2026-10-13, TN-2)
    invite = invites.valid(token)
    # an invitation of a list whose links the inviter passed on (app/bulk_invites.py) works also without mail
    if invite is None or not (mail.enabled() or invite.handed_out):
        if invite is None:
            limits.allow_invite_try()
        return _invalid()
    target = invites.target_of(invite)
    if target is None:
        return _invalid()
    title = invites._title(invite, target)
    if current_user.is_authenticated:
        if request.method == "POST":
            goal, said = invites.join(invite, current_user._get_current_object())
            flash(said or de_en("Einladung angenommen.", "Invitation accepted."), "error" if said else "success")
            return redirect(goal)
        return invites._no_store(render_template("invites/accept.html", invite=invite, title=title, role=invites._role_label(invite),
                                         token=token, signed_in=True))
    if request.method == "POST" and request.form.get("way") == "orcid":
        # the token goes into the session only now, for the way over ORCID (auth.orcid_callback), encrypted and for
        # SESSION_SECONDS: an invitation merely opened on a shared computer is not taken by the next ORCID sign-in (T6)
        from app import secrets_box

        session[invites.SESSION_KEY] = {"box": secrets_box.encrypt(token), "at": time.time()}
        return redirect(url_for("auth.login"))
    # a personal link without an address (app/invite_links.py): the person gives one for the new account (E5)
    ask_email = not invite.email
    taken = not ask_email and invites._account_of(invite.email) is not None
    if request.method == "POST" and request.form.get("way") == "password" and not taken:
        name = " ".join(request.form.get("name", "").split())[:200]
        password = request.form.get("password", "")
        email = invite.email
        error = None
        if ask_email:
            email = passwords.normal_email(request.form.get("email"))
            if email is None:
                error = de_en("Bitte eine gültige E-Mail-Adresse angeben.", "Please enter a valid email address.")
        if not error and not name:
            error = de_en("Bitte Ihren Namen angeben.", "Please enter your name.")
        if not error:
            error = passwords.problem(password, name, email)
        if not error and invite.group_id:
            from app import orgs

            if orgs.accounts_left(orgs.get(orgs.of(target))) == 0:
                error = orgs.home_full_said()
        if not error and password != request.form.get("repeat", ""):
            error = de_en("Die beiden Eingaben stimmen nicht überein.", "The two entries do not match.")
        if error:
            flash(error, "error")
        elif ask_email and mail.enabled():
            # an address the person types becomes a sign-in name only after a mail to it was opened, and the page
            # says the same whether the address has an account or not (as signup_links._create_with_password)
            from app import accounts, signup_links
            from app import signup_links_web

            limits.allow_invite_try()  # each try counts: whoever holds the link cannot ask address after address
            if limits._take_shared("invite_confirm", email, 3, 3600):
                _mail_confirmation(token, name, email, password) if accounts.email_free(email) else signup_links_web._mail_taken(email)
            flash(signup_links._check_mail(email), "info")
            return redirect(url_for("public.index"))
        else:
            from werkzeug.security import generate_password_hash

            done, said = _make_account(invite, name, email, generate_password_hash(password), self_chosen=ask_email)
            if done is not None:
                return done
            if ask_email:
                limits.allow_invite_try()
            flash(said, "error")
            return redirect(url_for("invites.accept", token=token))
    return invites._no_store(render_template(
        "invites/accept.html", invite=invite, title=title, role=invites._role_label(invite), token=token, signed_in=False,
        taken=taken, ask_email=ask_email, orcid_on=bool(current_app.config.get("ORCID_CLIENT_ID")), min_length=passwords.MIN_LENGTH,
        form=request.form if request.method == "POST" else {}))


def _make_account(invite, name, email, password_hash, self_chosen=False, confirmed=False):
    """The new account of an invitation, a member as it says: (response, None) or (None, message). Whatever keeps the
    person from joining (the invitation taken meanwhile, no place left, the address taken) leaves nothing behind: no
    account without the membership the invitation stands for."""
    from sqlalchemy.exc import IntegrityError

    from app import account_types, accounts, auth, notify, passwords

    no_account = de_en("Mit diesen Angaben lässt sich hier kein neues Konto anlegen. Haben Sie schon ein Konto, "
                       "melden Sie sich an und öffnen Sie den Link danach noch einmal.",
                       "No new account can be created here with these details. If you already have an account, "
                       "please sign in and open the link again afterwards.")
    if not accounts.email_free(email):
        return None, no_account
    inviter = db.session.get(User, invite.created_by_id) if invite.created_by_id else None
    try:
        user = accounts.create_local(name, email, "", False, inviter, self_chosen=self_chosen and not confirmed)
        db.session.flush()
    except IntegrityError:  # the same address at the same moment
        db.session.rollback()
        return None, no_account
    passwords.set_password_hash(user, password_hash)
    if confirmed:
        passwords.login_row(user).email_verified_at = utcnow()
    user.last_login_at = utcnow()
    goal, said = invites.join(invite, user, new_account=True)
    if said:
        db.session.rollback()
        return None, said
    # its user type and period (a course gives its own) and survey types, raised as far as the invitation needs (F8)
    account_types.new_account_levels(user, account_types.start_new(user))
    db.session.commit()
    auth.remember(user, via="password")
    try:
        notify.new_user(user)
    except Exception as e:  # noqa: BLE001 - the note to the operators must not break the page
        current_app.logger.warning("New account not reported in Slack: %s", type(e).__name__)
    flash(de_en("Konto angelegt, Einladung angenommen.", "Account created, invitation accepted."), "success")
    return redirect(goal), None


def _mail_confirmation(token, name, email, password):
    import json

    from werkzeug.security import generate_password_hash

    from app import mail, mailqueue, secrets_box

    held = secrets_box.seal(invites.CONFIRM_SEAL, json.dumps({
        "t": token, "name": name, "email": email, "hash": generate_password_hash(password),
        "until": time.time() + invites.CONFIRM_HOURS * 3600}).encode())
    link = brand.public_base() + url_for("invites.confirm", held=held)
    mailqueue.enqueue(email, de_en("Askurious: E-Mail-Adresse bestätigen", "Askurious: confirm your email address"),
                      de_en("Guten Tag {name},\n\nmit diesem Link bestätigen Sie Ihre Adresse, legen Ihr Konto an und "
                            "nehmen die Einladung an (gültig {h} Stunden):\n\n{link}\n\nHaben Sie das nicht angefragt, "
                            "ignorieren Sie diese E-Mail; es wird kein Konto angelegt.",
                            "Hello {name},\n\nwith this link you confirm your address, create your account and accept "
                            "the invitation (valid for {h} hours):\n\n{link}\n\nIf you did not ask for this, ignore "
                            "this email; no account is created.", name=name, h=invites.CONFIRM_HOURS, link=link)
                      + mail.signature(), kind="emailcheck")
    db.session.commit()
    mailqueue.kick()


@bp.route("/confirm/<path:held>", methods=["GET", "POST"])
def confirm(held):
    """The link of the confirmation mail (a personal link without an address, mail on). Opening it shows one button;
    only pressing it makes the account, a member as the invitation says, and signs it in: a program that opens the
    links of a mail to check them uses nothing up. A link that ran out, or whose invitation or address is taken,
    makes nothing."""
    import json

    from app import accounts, limits, secrets_box

    if not limits.allow_invite_try(count=False):
        abort(429)
    try:
        data = json.loads(secrets_box.unseal(invites.CONFIRM_SEAL, held) or b"{}")
    except ValueError:
        data = {}
    invite = invites.valid(data.get("t", "")) if data.get("t") and float(data.get("until") or 0) > time.time() else None
    if (invite is None or invite.email or invites.target_of(invite) is None or current_user.is_authenticated
            or not accounts.email_free(data.get("email", ""))):
        limits.allow_invite_try()
        flash(de_en("Dieser Bestätigungslink gilt nicht mehr. Ist das Konto schon angelegt, melden Sie sich bitte an.",
                    "This confirmation link is no longer valid. If the account was created already, please sign in."),
              "error")
        return redirect(url_for("auth.sign_in"))
    if request.method != "POST":
        return invites._no_store(render_template("signup/confirm.html", name=data["name"], email=data["email"]))
    done, said = _make_account(invite, data["name"], data["email"], data["hash"], confirmed=True)
    if done is None:
        flash(said, "error")
        return redirect(url_for("auth.sign_in"))
    return done


@bp.route("/survey/<int:survey_id>", methods=["POST"])
@login_required
def to_survey(survey_id):
    from app import mail, passwords
    from app.surveys import get_survey

    from app.surveys import _back_to

    survey = get_survey(survey_id, need="admin")
    email = passwords.normal_email(request.form.get("email"))
    role = request.form.get("role", "editor")
    if not mail.enabled() or email is None or role not in SurveyMember.ROLES:
        abort(400)
    said = invites.create(email, role, current_user, survey=survey)
    flash(said or de_en("Einladung an {e} verschickt.", "Invitation sent to {e}.", e=email), "error" if said else "success")
    return _back_to(survey, url_for("surveys.detail", survey_id=survey.id) + "#members")


@bp.route("/group/<int:group_id>", methods=["POST"])
@login_required
def to_group(group_id):
    from app import mail, passwords
    from app import groups_web

    group = groups_web._group(group_id, lead=True)
    email = passwords.normal_email(request.form.get("email"))
    role = request.form.get("role", "member")
    if not mail.enabled() or email is None or role not in WorkGroupMember.ROLES:
        abort(400)
    said = invites.create(email, role, current_user, group=group)
    flash(said or de_en("Einladung an {e} verschickt.", "Invitation sent to {e}.", e=email), "error" if said else "success")
    return redirect(url_for("groups.detail", group_id=group.id) + "#members")


@bp.route("/withdraw/<int:invite_id>", methods=["POST"])
@login_required
def withdraw(invite_id):
    from app import groups_web
    from app.surveys import get_survey

    invite = db.session.get(MemberInvite, invite_id)
    if invite is None:
        abort(404)
    if invite.survey_id:
        get_survey(invite.survey_id, need="admin")
        goal = url_for("surveys.detail", survey_id=invite.survey_id)
    else:
        groups_web._group(invite.group_id, lead=True)
        goal = url_for("groups.detail", group_id=invite.group_id)
    db.session.delete(invite)
    db.session.commit()
    flash(de_en("Einladung zurückgezogen; der Link gilt nicht mehr.", "Invitation withdrawn; the link no longer works."),
          "success")
    return redirect(goal + "#members")
