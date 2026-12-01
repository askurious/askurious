"""The pages of app/joinlinks.py (the blueprint "joinlinks"). Its logic stays in app/joinlinks.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
import time

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app import joinlinks
from app import joinlinks_web
from app.extensions import db
from app.lang import de_en
from app.models import GroupJoinLink, User, WorkGroup, utcnow


bp = Blueprint("joinlinks", __name__, url_prefix="/join")


def _create_with_password(link, group):
    """The account made on the link's page: (response, None) or (None, message)."""
    from app import account_types, accounts, auth, passwords

    name = " ".join(request.form.get("name", "").split())[:200]
    email = passwords.normal_email(request.form.get("email"))
    password = request.form.get("password", "")
    if not name or email is None:
        return None, de_en("Bitte Namen und eine gültige E-Mail-Adresse angeben.", "Please enter your name and a valid "
                           "email address.")
    error = passwords.problem(password, name, email)
    if not error and password != request.form.get("repeat", ""):
        error = de_en("Die beiden Eingaben stimmen nicht überein.", "The two entries do not match.")
    if error:
        return None, error
    from app import orgs

    if orgs.accounts_left(orgs.get(orgs.of(group))) == 0:  # the account's home would be the group's organisation
        return None, de_en("Diese Organisation hat keine freien Konten mehr. Bitte wenden Sie sich an die Leitung der "
                           "Gruppe.", "This organisation has no free accounts left. Please contact the lead of the "
                           "group.")
    if not accounts.email_free(email):
        # without mail no confirmation can stand in for the answer, so it says no more than needed and counts as a try
        # that led nowhere: whoever holds the link cannot ask address after address (audit 2026-10-18, AUTH-5)
        from app import limits

        limits.allow_invite_try()
        return None, de_en("Mit diesen Angaben lässt sich hier kein neues Konto anlegen. Haben Sie schon ein Konto, "
                           "melden Sie sich an und öffnen Sie den Link danach noch einmal.",
                           "No new account can be created here with these details. If you already have an account, "
                           "please sign in and open the link again afterwards.")
    maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
    user = accounts.create_local(name, email, "", False, maker, self_chosen=True)  # without mail: never confirmed
    db.session.flush()
    passwords.set_password(user, password)
    user.last_login_at = utcnow()
    goal, said = joinlinks.join(link, user)
    if said:
        db.session.rollback()
        return None, said
    account_types.new_account_levels(user, account_types.start_new(user))
    db.session.commit()
    auth.remember(user, via="password")
    from app import notify

    try:
        notify.new_user(user)
    except Exception as e:  # noqa: BLE001 - the note to the operators must not break the page
        current_app.logger.warning("New account not reported in Slack: %s", type(e).__name__)
    flash(de_en("Konto angelegt, Sie sind jetzt in „{g}“.", "Account created, you are now in “{g}”.", g=group.name),
          "success")
    return redirect(goal), None


def _invalid():
    flash(de_en("Dieser Link gilt nicht mehr: Er ist abgelaufen, aufgebraucht oder wurde widerrufen. Bitte fragen Sie "
                "die Person, die ihn Ihnen gegeben hat.",
                "This link is no longer valid: it has expired, been used up or been revoked. Please ask the person who "
                "gave it to you."), "error")
    return redirect(url_for("public.index"))


@bp.route("/<token>", methods=["GET", "POST"])
def page(token):
    """The link itself: signed in, join with one click; else sign in with ORCID or, with mail on, get an invitation
    by e-mail."""
    from app import invites, limits, mail, passwords, secrets_box

    if not limits.allow_invite_try(count=False):
        abort(429)  # too many links that led nowhere from this sender (security audit 2026-10-13, TN-2)
    link = joinlinks.valid(token)
    group = db.session.get(WorkGroup, link.group_id) if link is not None else None
    if group is None:
        limits.allow_invite_try()
        return _invalid()
    if joinlinks.paused(link, group):
        flash(joinlinks._paused_said(), "error")
        return redirect(url_for("public.index"))
    if current_user.is_authenticated:
        if request.method == "POST":
            goal, said = joinlinks.join(link, current_user._get_current_object())
            flash(said or de_en("Sie sind jetzt in der Gruppe „{g}“.", "You are now in the group “{g}”.", g=group.name),
                  "error" if said else "success")
            return redirect(goal)
        if group.member_of(current_user) and not (link.role == "lead" and not group.led_by(current_user)):
            return redirect(url_for("groups.detail", group_id=group.id))
    elif request.method == "POST" and request.form.get("way") == "orcid":
        session[joinlinks.SESSION_KEY] = {"box": secrets_box.encrypt(token), "at": time.time()}
        return redirect(url_for("auth.login"))
    elif request.method == "POST" and request.form.get("way") == "password" and joinlinks.password_way(link, group):
        done, said = _create_with_password(link, group)
        if done is not None:
            return done
        flash(said, "error")
    elif request.method == "POST" and request.form.get("way") == "email" and mail.enabled() and link.role == "member":
        email = passwords.normal_email(request.form.get("email"))
        maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
        if email is None:
            flash(de_en("Bitte eine gültige E-Mail-Adresse angeben.", "Please enter a valid email address."), "error")
        elif maker is None:
            return _invalid()
        elif not joinlinks._take_use(link):  # each mail counts, so a passed-on link cannot send without end
            db.session.rollback()
            return _invalid()
        else:
            said = invites.create(email, "member", maker, group=group)  # commits the use with the invitation
            if said:
                db.session.rollback()
                flash(said, "error")
            else:
                flash(de_en("Wir haben eine E-Mail an {e} geschickt. Mit dem Link darin treten Sie der Gruppe bei.",
                            "We have sent an email to {e}. With the link in it you join the group.", e=email), "success")
                return redirect(url_for("public.index"))
    leads = [m.display_name for m in group.leads()]
    return joinlinks._no_store(render_template("joinlinks/join.html", link=link, group=group, leads=leads, token=token,
                                     orcid_on=bool(current_app.config.get("ORCID_CLIENT_ID")),
                                     by_mail=mail.enabled() and link.role == "member",
                                     by_password=joinlinks.password_way(link, group),
                                     course=group.account_type_id is not None, min_length=passwords.MIN_LENGTH,
                                     form=request.form if request.method == "POST" else {}))


@bp.route("/group/<int:group_id>", methods=["POST"])
@login_required
def make(group_id):
    """A lead makes a join link (E5, E6)."""
    from app import groups_web as groups_mod_web

    group = groups_mod_web._group(group_id, lead=True)
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("groups.detail", group_id=group.id))
    if again:
        return again
    if not joinlinks.may_make(current_user, group):
        abort(403)
    days = request.form.get("days", type=int)
    uses = request.form.get("max_uses", type=int)
    if days not in joinlinks.DAYS or not uses or uses < 1:
        abort(400)
    link, said = joinlinks.create(group, current_user, days=days, max_uses=uses)
    if said:
        flash(said, "error")
    else:
        joinlinks_web.show_once(group, link)
    return redirect(url_for("groups.detail", group_id=group.id) + "#join-links")


@bp.route("/revoke/<int:link_id>", methods=["POST"])
@login_required
def revoke(link_id):
    from app import groups_web as groups_mod_web

    link = db.session.get(GroupJoinLink, link_id)
    if link is None or link.role != "member":
        abort(404)
    group = groups_mod_web._group(link.group_id, lead=True)
    db.session.delete(link)
    db.session.commit()
    flash(de_en("Link widerrufen; er gilt nicht mehr.", "Link revoked; it no longer works."), "success")
    return redirect(url_for("groups.detail", group_id=group.id) + "#join-links")
