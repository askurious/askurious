"""The pages of "Verwaltung" for the admins of an organisation (blueprint "org"): people, invitations, account
types, the design and the deletion. What these pages share without a request stands in app/org_admin.py, which has
no pages (architecture review 2026-11-29, E5)."""
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import (
    account_types,
    account_types_web,
    autosave,
    brand,
    kind_access,
    org_admin,
    org_admin_web,
    orgs,
    passwords,
    security_log,
)
from app.extensions import db
from app.lang import de_en
from app.models import SignInOrcid, Survey, SurveyMember, User, WorkGroup, utcnow

bp = Blueprint("org", __name__, url_prefix="/org")
# the number of requests "Passwort vergessen?" on the tab "Personen" (org/_tabs.html; only pages of this side use it)
bp.app_template_global("org_reset_count")(org_admin.reset_count)


@bp.before_request
@login_required
def _org_admins_only():
    if request.endpoint == "org.join":  # the invited person accepts: signed in, not an admin
        return None
    org = orgs.get((request.view_args or {}).get("org_id"))
    if org is None or org.key == orgs.GUEST or not (orgs.is_admin_of(current_user, org.id) or current_user.is_admin):
        abort(404)
    g.org = org
    from app import twofactor_web

    return twofactor_web.org_gate()


def _fresh(endpoint, **kw):
    from app import accounts_web

    return accounts_web.need_fresh(url_for(endpoint, **kw))


@bp.route("/<int:org_id>/")
def index(org_id):
    """The management opens with "Befragungen" (Ralf 2026-10-17); an address of the former first page "Personen" with
    its list's state (p_…) goes on to /people."""
    if any(k.startswith("p_") for k in request.args):
        return redirect(url_for("org.people", org_id=org_id, **request.args), 308)
    return redirect(url_for("org.surveys", org_id=org_id))


@bp.route("/<int:org_id>/people")
def people(org_id):
    """Everyone in the organisation, sorted, searched and in pages of 10, 20 or 50 by the database like the platform's
    list (Administration > Personen, Ralf 2026-10-18); the numbers count only the organisation's own surveys
    (org_admin.people_columns)."""
    org = g.org
    from app.tables import ROW_SIZES, by_text
    from app.tables_web import Listing

    cols = org_admin.people_columns(org)
    listing = Listing("p", {
        "name": by_text(User.name), "home": cols["home"], "groups": cols["first_group"],
        "surveys": (cols["surveys"], "desc"), "running": (cols["running"], "desc"), "own": (cols["own"], "desc"),
        "completed": (cols["completed"], "desc"), "since": (User.created_at, "desc"), "last": (User.last_login_at, "desc"),
    }, default="name", then=[User.id], anchor="personen", sizes=ROW_SIZES, search=org_admin.people_search(org))
    groups_here = org_admin.groups_of(org)
    chosen = next((x for x in groups_here if x.id == request.args.get("p_group", type=int)), None)  # by group
    kinds_only = request.args.get("p_kinds") == "1"  # as on the platform: survey types below "Bearbeiten"
    period = request.args.get("p_end") if request.args.get("p_end") in ("soon", "ended") else None
    ids = [row[0] for row in listing.rows(org_admin.people_chosen(org, chosen, kinds_only, period))]
    rows = org_admin.people_rows(org, ids, cols, current_user)
    from app import org_invites

    invites, invite_rows = org_invites.page_of(org)  # the block "Offene Einladungen" (Ralf 2026-10-20)
    from flask import session

    from app import secrets_box

    invitation = session.get("org_join_link")  # the invitation link just made (people_action), shown once
    if isinstance(invitation, dict) and invitation.get("org") == org.id:
        session.pop("org_join_link")
        invitation = {"name": invitation.get("name") or "", "link": secrets_box.decrypt(invitation.get("link")),
                      "days": org_admin.JOIN_DAYS}
    else:
        invitation = None
    from app import org_seats, signup_links, signup_links_web

    seat_info = {"seats": org_seats.seats(org), "open": org_seats.open_request(org),
                 "decided": org_seats.last_decided(org), "limit": org_seats.REASON_LIMIT}
    return render_template("org/people.html", org=org, rows=rows, invites=invites, invite_rows=invite_rows,
                           seat_info=seat_info,
                           types=orgs.allowed_types(org),
                           invitation=invitation, new_link=signup_links_web.take_shown(),
                           link_days=signup_links.ONE_PERSON_DAYS, default_days=signup_links.DEFAULT_DAYS,
                           default_type=account_types.default_type(org.id), left=orgs.accounts_left(org),
                           active="people", page=listing, chosen=chosen, kinds_only=kinds_only, period=period,
                           requests=org_admin.reset_requests(org, current_user),
                           link_way=link_way,
                           cap=kind_access.org_cap(org), group_options=[(x.id, x.name) for x in groups_here],
                           without_factor=orgs.factor_missing(org))


@bp.route("/<int:org_id>/people", methods=["POST"])
def people_action(org_id):
    """Take a person in by ORCID iD, or remove someone who also belongs elsewhere (org_delete.remove). Like "Person
    hinzufügen" of the platform (admin.sign_in_orcids), only the organisation is given (Ralf 2026-10-18)."""
    from app import signin
    from app.tables import back_args

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, **back_args(request.form.get("back")), _anchor="personen"))
    adding = request.form.get("action") != "remove"
    again = _fresh_add(org) if adding else _fresh("org.people", org_id=org.id)
    if again:
        return again
    if not adding:
        return _remove_person(org, back)
    orcid = signin.clean(request.form.get("orcid"))
    if not orcid:
        return _refused("allow-orcid", de_en("Das ist keine gültige ORCID iD (0000-0000-0000-0000 oder die Adresse des "
                                             "Profils).", "This is not a valid ORCID iD (0000-0000-0000-0000 or the "
                                             "address of the profile)."), "orcid")
    user = signin.account_of(orcid)
    if user is not None:
        # an account that exists joins only by its own consent: the admin gets an invitation link to pass on, the
        # person accepts it signed in (join below); a guest's home moves only then (audit 2026-10-18, AUTHZ-01/02)
        if orgs.is_member(user, org.id):
            flash(de_en("{n} gehört schon zur Organisation.", "{n} already belongs to the organisation.",
                        n=user.display_name), "success")
            return back
        if not orgs.may_bring_in(current_user, org.id, user):  # who brings people in from outside (orgs.SCOPES)
            return _refused("allow-orcid", orgs.not_brought_in(org.id), "orcid")
        from flask import session

        from app import brand, secrets_box

        link = brand.public_base() + url_for("org.join", token=org_admin.join_token(org, user, current_user))
        session["org_join_link"] = {"org": org.id, "name": user.display_name, "link": secrets_box.encrypt(link)}
        org_admin._log("organisation_invitation", account=user.id, target=f"org {org.id}")
        return back
    pending = signin.account_of(orcid, pending=True)
    if pending is not None and orgs.outside_roles(pending, org):
        # named elsewhere before its first sign-in (a group, a survey, an organisation): its home is not decided here
        return _refused("allow-orcid", de_en("Diese iD hat schon Rollen in einer anderen Organisation. Nach ihrer "
                                             "ersten Anmeldung können Sie die Person einladen; sie tritt dann selbst "
                                             "bei.", "This iD already has roles in another organisation. After its "
                                             "first sign-in you can invite the person; they then join themselves."),
                        "orcid")
    if not orgs.may_bring_in(current_user, org.id):
        return _refused("allow-orcid", orgs.not_brought_in(org.id), "orcid")
    # no account yet: may sign in from now on, with its home here and the type chosen (A21, A22)
    t, spec, problem = _new_type(org)
    if problem:
        return _refused("allow-orcid", problem, "valid_n")
    listed = db.session.get(SignInOrcid, orcid)
    # an iD on the list without an organisation signs in with its home in the main organisation (orgs.default_id):
    # another organisation does not take it over
    if listed is not None and (listed.org_id if listed.org_id is not None else orgs.default_id()) != org.id:
        return _refused("allow-orcid", de_en("Diese iD ist schon für eine andere Organisation vorgemerkt.",
                                             "This iD is already noted for another organisation."), "orcid")
    signin.note_for_org(orcid, org.id, request.form.get("note"), current_user, t, spec,
                        kind_access.clean(_kinds_of_form(org, t)), request.form.get("may_create") == "1")
    db.session.commit()
    org_admin._log("organisation_member_added", target=f"org {org.id}", kind=(t.key or str(t.id)) if t is not None else "default")
    flash(de_en("Die iD kann sich jetzt anmelden; ihre Heimat ist dann diese Organisation.",
                "The iD can sign in now; its home will be this organisation."), "success")
    return back


def _remove_person(org, back):
    """Take someone out of the organisation who also belongs elsewhere (org_delete.remove)."""
    from app import org_delete

    user = db.session.get(User, request.form.get("user_id", type=int) or 0)
    row = orgs.row_of(org.id, user.id) if user is not None else None
    home_here = user is not None and orgs.home_id(user) == org.id
    in_groups = user is not None and org.id in orgs.ids_of(user)
    if user is not None and (row is not None or in_groups or home_here):
        # wherever the person's home is: an admin of the organisation and a platform admin's account are taken
        # out by a platform admin only, and nobody takes out themself here (orgs.may_remove)
        refused = None
        if orgs.is_admin_of(user, org.id):
            refused = de_en("Bitte {n} zuerst die Adminrechte entziehen.", "Please take the admin rights of {n} "
                            "back first.", n=user.display_name)
        elif not orgs.may_remove(current_user, user, org):
            refused = de_en("Dieses Konto verwalten Sie nicht.", "You do not manage this account.")
        if refused:
            flash(refused, "error")
            return back
    if home_here:
        # at home here: removed only when the person belongs to another organisation too, where the home moves
        # (org-personen-loeschen-konzept.md, 5a); else "Löschen" on the person's page
        # taking out reaches nothing beyond the organisation, so roles elsewhere do not stop it (orgs.may_remove)
        refused = None
        if refused is None and not org_delete.other_orgs(user, org):
            refused = de_en("{n} gehört nur zu dieser Organisation; auf der Seite der Person lässt sich das Konto "
                            "löschen.", "{n} belongs to this organisation only; the account can be deleted on the "
                            "person's page.", n=user.display_name)
        if refused:
            flash(refused, "error")
            return back
    elif row is None and not in_groups:
        flash(de_en("Diese Person gehört nicht zur Organisation.", "This person does not belong to the organisation."),
              "error")
        return back
    new_home, left = org_delete.remove(org, user)
    db.session.commit()
    orgs.forget()
    org_admin._log("organisation_member_removed", account=user.id if user else None, target=f"org {org.id}",
         kind=f"groups={left}" + (f" home={new_home.id}" if new_home is not None else ""))
    said = de_en("{n} gehört nicht mehr zur Organisation.", "{n} no longer belongs to the organisation.",
                 n=user.display_name)
    if left:
        said += " " + de_en("Aus {k} Gruppen der Organisation ausgetreten.", "Left {k} groups of the organisation.",
                            k=left)
    if new_home is not None:
        said += " " + de_en("Die Heimat ist jetzt {o}.", "The home is now {o}.", o=orgs.label(new_home))
    flash(said, "success")
    return back


@bp.route("/<int:org_id>/people/admin", methods=["POST"])
def admin_role(org_id):
    """Make a person of the organisation its admin, or take the role back (Ralf 2026-12-02: no longer only platform
    admins); the rules in orgs.admin_change_refusal. With a fresh sign-in and in the security log, as on the platform
    (admin._organisation_admins)."""
    from app.tables import back_args

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, **back_args(request.form.get("back")), _anchor="personen"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    make = request.form.get("action") == "admin"
    user = db.session.get(User, request.form.get("user_id", type=int) or 0)
    refused = orgs.admin_change_refusal(current_user, user, org, make)
    if refused:
        flash(refused, "error")
        return back
    orgs.set_admin(org, user, make, current_user)
    db.session.commit()
    org_admin._log("organisation_admin", account=user.id, target=f"org {org.id}", role="admin" if make else "member")
    flash(de_en("{n} ist jetzt Admin der Organisation.", "{n} is now an admin of the organisation.", n=user.display_name)
          if make else de_en("{n} ist nicht mehr Admin der Organisation.", "{n} is no longer an admin of the organisation.",
                             n=user.display_name), "success")
    return back


@bp.route("/<int:org_id>/people/invitations", methods=["POST"])
def withdraw_invitation(org_id):
    """Take back an open invitation of the block "Offene Einladungen" (app/org_invites.py)."""
    from app import org_invites
    from app.tables import back_args

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, **back_args(request.form.get("back")), _anchor="einladungen"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    name = org_invites.withdraw(org, (request.form.get("key") or "")[:40])
    if name is None:
        flash(de_en("Diese Einladung ist nicht mehr offen.", "This invitation is no longer open."), "error")
        return back
    db.session.commit()
    org_admin._log("organisation_invitation_withdrawn", target=f"org {org.id}")
    flash(de_en("Einladung für {n} zurückgezogen.", "Invitation for {n} withdrawn.", n=name), "success")
    return back


@bp.route("/<int:org_id>/people/seats", methods=["POST"])
def ask_seats(org_id):
    """Ask the site admins for more places (app/org_seats.py): a short reason; they hear of it in Slack."""
    from app import notify, org_seats

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="plaetze"))
    row, problem = org_seats.ask(org, current_user, request.form.get("reason"))
    if problem:
        flash(problem, "error")
        return back
    db.session.commit()
    org_admin._log("organisation_seats_requested", target=f"org {org.id}")
    notify.report_seat_request(org, row, current_user)
    flash(de_en("Antrag auf mehr Plätze gesendet. Die Admins der Plattform entscheiden darüber.",
                "Request for more places sent. The platform admins decide on it."), "success")
    return back


@bp.route("/<int:org_id>/people/outside", methods=["POST"])
@autosave.aware
def outside(org_id):
    """Who brings people in from outside (orgs.SCOPES): the organisation's admins make it only stricter than what the
    platform set; "zurückziehen" ends the join links and invitations by e-mail that rest because of it (E12)."""
    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="von-aussen"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    if request.form.get("action") == "withdraw":
        n = orgs.withdraw_from_outside(org.id)
        db.session.commit()
        org_admin._log("organisation_outside_withdrawn", target=f"org {org.id}", count=n)
        flash(de_en("{n} Links und Einladungen zurückgezogen.", "{n} links and invitations withdrawn.", n=n),
              "success")
        return back
    scope = request.form.get("invite_scope")
    if scope not in orgs.SCOPES:
        abort(400)
    orgs.set_own_scope(org, scope)
    db.session.commit()
    org_admin._log("organisation_outside", target=f"org {org.id}", scope=orgs.scope_of(org))
    flash(de_en("Gespeichert: {s}.", "Saved: {s}.", s=orgs.scope_label(orgs.scope_of(org))), "success")
    return back


@bp.route("/<int:org_id>/people/names", methods=["POST"])
@autosave.aware
def names_choice(org_id):
    """Whether members see each other's names (app/names.py): the organisation's admins decide only when the platform
    left it to them (names_mode "admins", E15)."""
    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="namen"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    if org.names_mode != "admins":
        abort(403)
    orgs.set_names_hidden(org, request.form.get("hidden") == "1")
    db.session.commit()
    org_admin._log("organisation_names", target=f"org {org.id}", hidden=org.names_hidden_own)
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


@bp.route("/<int:org_id>/people/programme-access", methods=["POST"])
@autosave.aware
def api_choice(org_id):
    """Whether the accounts at home in this organisation may use the program access (app/api_tokens.py,
    api-konzept.md E13): switched off, their tokens stop at once and no new ones are made."""
    from app import api_tokens

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="programmzugaenge"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    api_tokens.set_org_off(org, request.form.get("off") == "1")
    db.session.commit()
    org_admin._log("organisation_api", target=f"org {org.id}", off=org.api_off)
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


@bp.route("/<int:org_id>/people/second-factor", methods=["POST"])
@autosave.aware
def factor_choice(org_id):
    """Whether every account at home in this organisation needs a second factor (orgs.factor_required, Ralf
    2026-12-16; off by default): a password alone no longer signs in, and the factor cannot be switched off."""
    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="zweiter-faktor"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    org_admin.set_factor_required(org, request.form.get("required") == "1")
    db.session.commit()
    security_log.event("organisation_second_factor", by=current_user.id, target=f"org {org.id}",
                       required=org.factor_required)
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


@bp.route("/<int:org_id>/people/agent-data", methods=["POST"])
@autosave.aware
def agent_data_choice(org_id):
    """Whether AI agents of the accounts at home here may read answer texts and transcripts for coding (the scope
    texts:ai, MCP concept E9): switched off, no token of them gets them, whatever it says."""
    from app import api_tokens

    org = g.org
    back = redirect(url_for("org.people", org_id=org.id, _anchor="programmzugaenge"))
    again = _fresh("org.people", org_id=org.id)
    if again:
        return again
    api_tokens.set_org_data_off(org, request.form.get("off") == "1")
    db.session.commit()
    org_admin._log("organisation_agent_data", target=f"org {org.id}", off=org.agent_data_off)
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


@bp.route("/<int:org_id>/people/new", methods=["POST"])
def new_account(org_id):
    """An account without ORCID at home here (konzept-abteilungen A15, A21), as admin.new_account: the admin enters
    name and address and passes the one-time link on (or it goes by mail). Within the organisation's caps: number of
    accounts, its user types, survey types and the right to create surveys (A16)."""
    from flask import session

    from app import accounts, brand, mail, passwords, secrets_box

    org = g.org
    again = _fresh_add(org)
    if again:
        return again
    name = " ".join(request.form.get("name", "").split())[:200]
    email = passwords.normal_email(request.form.get("email"))
    if not name or not email:
        return _refused("new-account", de_en("Bitte einen Namen und eine gültige E-Mail-Adresse angeben.",
                                             "Please enter a name and a valid email address."),
                        "name" if not name else "email")
    if not orgs.may_bring_in(current_user, org.id):  # a new account comes from outside (orgs.SCOPES)
        return _refused("new-account", orgs.not_brought_in(org.id), "name")
    if not accounts.email_free(email):
        return _refused("new-account", de_en("Mit dieser E-Mail-Adresse gibt es schon ein Konto.",
                                             "There is already an account with this email address."), "email")
    t, spec, problem = _new_type(org)
    if problem:
        return _refused("new-account", problem, "valid_n")
    user = accounts.create_local(name, email, "", False, current_user)
    kind_access.store(user, _kinds_of_form(org, t), current_user)
    if request.form.get("may_create") == "1":
        kind_access.give_create(user, current_user)  # within the organisation's cap, which home_cap applies
    account_types.assign(user, t, spec, by=current_user, supervisor=account_types.bringing_in(current_user),
                         start=False)  # starts with the password (N4)
    orgs.add(org, user, by=current_user, home=True)
    db.session.commit()
    orgs.forget()
    org_admin._log("organisation_member_added", account=user.id, target=f"org {org.id}", kind="local")
    link = brand.public_base() + url_for("auth.set_password", token=passwords.new_link_token(user, current_user))
    db.session.commit()
    if mail.enabled() and request.form.get("send_mail") == "1":
        passwords.mail_link(user, link, reset=False)  # by mail and not shown (M4a); a new one on the account's page
        flash(de_en("Konto für {name} angelegt. Der Einmal-Link ist per E-Mail an {email} unterwegs.",
                    "Account for {name} created. The one-time link is on its way to {email} by email.",
                    name=name, email=email), "success")
    else:
        flash(de_en("Konto für {name} angelegt.", "Account for {name} created.", name=name), "success")
        # shown once on the account's page that follows (as admin._show_link_once), encrypted in the session cookie
        session["org_link"] = {"user": user.id, "link": secrets_box.encrypt(link)}
    return redirect(url_for("org.account", org_id=org.id, user_id=user.id))


def _fresh_add(org):
    """As making an account on the platform: a computer left signed in is not enough; back at the dialog."""
    from app import accounts_web

    return accounts_web.need_fresh(url_for("org.people", org_id=org.id) + "#person-hinzufuegen")


def _new_type(org):
    """User type and period of a new person (the dialog "Person hinzufügen"): (type, spec, problem). Only the types of
    the organisation; no account left is a problem too."""
    if orgs.accounts_left(org, lock=True) == 0:
        return None, "", de_en("Die Organisation hat ihre Höchstzahl an Konten erreicht.",
                               "The organisation has reached its maximum number of accounts.")
    chosen = request.form.get("account_type")
    t = account_types.get(chosen) if chosen else None
    if chosen and t not in orgs.allowed_types(org):
        return None, "", de_en("Diesen Nutzertyp gibt es in der Organisation nicht.",
                               "This user type does not exist in the organisation.")
    spec, error = account_types.spec_from_form(request.form, t) if t is not None else ("", None)
    return t, spec, error


def _kinds_of_form(org, t):
    """The four survey-type selects: "" takes the type's level; never above the organisation's cap (A16)."""
    levels = kind_access.full(t.kinds if t is not None else kind_access.default())
    for k in kind_access.KINDS:
        if request.form.get("kind_" + k) in kind_access.LEVELS:
            levels[k] = request.form.get("kind_" + k)
    return kind_access.capped(levels, kind_access.org_cap(org))


def _refused(key, message, field):
    """The page "Personen" once more with the refused form of "Person hinzufügen" open, what was entered kept and the
    field marked (as admin._refused, W84)."""
    g.form_error = {"key": key, "message": message, "field": field}
    return people(g.org.id), 422


def _target(org, user_id):
    user = db.session.get(User, user_id)
    if user is None or not orgs.manages(current_user, user, org):
        abort(404)
    return user


@bp.route("/<int:org_id>/people/link", methods=["POST"])
def new_link(org_id):
    """"Nur Link": a link for one person who chooses ORCID or an email address with a new password
    (app/signup_links.py). It brings in someone nobody named, so the scope of the organisation decides."""
    from app import security_log, signup_links, signup_links_web

    org = g.org
    again = _fresh_add(org)
    if again:
        return again
    if not orgs.may_bring_in(current_user, org.id):
        return _refused("new-link", orgs.not_brought_in(org.id), "note")
    t, spec, problem = _new_type(org)
    if problem:
        return _refused("new-link", problem, "valid_n")
    days = request.form.get("days", type=int)
    if days not in signup_links.ONE_PERSON_DAYS:
        abort(400)
    link, problem = signup_links.create_for_one(current_user, org, t, spec if t is not None else "type", days,
                                                request.form.get("note", ""), kinds=kind_access.clean(_kinds_of_form(org, t)),
                                                may_create=request.form.get("may_create") == "1", org_admin=True)
    if problem:
        return _refused("new-link", problem, "note")
    signup_links_web.show_once(link)
    security_log.event("sign_up_link_created", by=current_user.id, target=f"org {org.id}", kind="one_person")
    return redirect(url_for("org.people", org_id=org.id, _anchor="neuer-link"))


@bp.route("/<int:org_id>/people/<int:user_id>", methods=["GET", "POST"])
@autosave.aware
def account(org_id, user_id):
    """One account at home here: user type, period, survey types, creating surveys, block, one-time link."""
    org = g.org
    user = _target(org, user_id)
    row = account_types._row(user)
    if request.method == "POST":
        again = _fresh("org.account", org_id=org.id, user_id=user.id)
        if again:
            return again
        action = request.form.get("action")
        if action == "kind":
            return _account_kind(org, user)
        if action == "account_type":
            return _account_type(org, user)
        if action == "extend":
            return _account_extend(org, user)
        if action in ("supervisor", "supervisor_remove"):
            return _supervisor_action(org, user, action)
        if action in ("block", "unblock"):
            return _account_block(org, user, row, action == "block")
        if action == "link" and row.email and not user.has_orcid:
            return _account_link(org, user, row)
        if action == "request_done" and row.reset_requested_at is not None and org_admin.answers_request(
                current_user, user, row):
            return _account_request_done(org, user, row)
        abort(400)
    from flask import session

    from app import secrets_box

    waiting = session.get("org_link")  # the one-time link of an account just made (new_account), shown once
    link = None
    if waiting and waiting.get("user") == user.id:
        session.pop("org_link")
        link = secrets_box.decrypt(waiting.get("link"))
    return render_template("org/account.html", org=org, user=user, row=row, link=link, link_way=link_way(user, row),
                           **org_admin._account_context(org, user))


def _account_saved(org, user, said=True):
    db.session.commit()
    kind_access.forget()
    if said:
        flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("org.account", org_id=org.id, user_id=user.id))


def _account_kind(org, user):
    kind, lvl = request.form.get("kind"), request.form.get("level")
    cap = kind_access.org_cap(org)
    if kind not in kind_access.KINDS or lvl not in kind_access.LEVELS:
        abort(400)
    if kind_access._RANK[lvl] > kind_access._RANK[cap[kind]]:
        flash(de_en("Höher, als die Organisation erlaubt.", "Higher than the organisation allows."), "error")
    else:
        kind_access.set_level(user, kind, lvl, current_user)
        flash(de_en("{t}: {l}.", "{t}: {l}.", t=kind_access.label(kind), l=kind_access.level_label(lvl)), "success")
    return _account_saved(org, user, said=False)


def _account_type(org, user):
    t = account_types.get(request.form.get("account_type"))
    if t is not None and t not in orgs.allowed_types(org):
        abort(400)
    account_types.change_type(user, t, current_user)
    return _account_saved(org, user)


def _account_extend(org, user):
    spec, error = account_types.spec_from_form(request.form, None)
    if error:
        flash(error, "error")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    account_types.extend(user, spec, current_user)
    return _account_saved(org, user)


def _account_block(org, user, row, block):
    from app import accounts, org_delete

    if not block and org_delete.marked(user) is not None:
        flash(de_en("Das Konto ist zur Löschung vorgemerkt; zum Entsperren die Löschung zurücknehmen.",
                    "The account is marked for deletion; take the deletion back to unblock it."), "error")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    if not block and account_types.is_expired(row):
        flash(de_en("Die Laufzeit ist abgelaufen; bitte verlängern, das entsperrt das Konto.",
                    "The period has ended; please extend it, that unblocks the account."), "error")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    accounts.set_blocked(user, block, current_user)
    if request.form.get("back") is not None:  # the lock in the list of people: back to the same page of it
        from app.tables import back_args

        db.session.commit()
        kind_access.forget()
        flash(de_en("{n} ist gesperrt.", "{n} is blocked.", n=user.display_name) if block else
              de_en("{n} ist entsperrt.", "{n} is unblocked.", n=user.display_name), "success")
        return redirect(url_for("org.people", org_id=org.id, **back_args(request.form.get("back")),
                                _anchor="personen"))
    return _account_saved(org, user)


link_way = org_admin.link_way  # the pages and their templates ask it by this name


def _no_link_text():
    return de_en("Das Konto hat schon ein Passwort. Einen Einmal-Link gibt es dafür nur über die Admins der Plattform.",
                 "The account already has a password. A one-time link for it is only available through the admins of "
                 "the platform.")


def _account_link(org, user, row):
    way = link_way(user, row)
    if way is None:
        flash(_no_link_text(), "error")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    token = passwords.new_link_token(user, current_user)
    passwords.request_done(row)
    db.session.commit()
    link = brand.public_base() + url_for("auth.set_password", token=token)
    org_admin._log("one_time_link", account=user.id, target=f"org {org.id}")
    if way == "mail":
        passwords.mail_link(user, link, reset=False)  # to the address on file only, never shown
        flash(de_en("Neuer Einmal-Link per E-Mail an {email} geschickt.", "New one-time link sent to {email} by email.",
                    email=row.email), "success")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    from flask import session

    from app import secrets_box

    # shown once on the page that follows (Post/Redirect/Get as for a new account); encrypted in the signed cookie
    session["org_link"] = {"user": user.id, "link": secrets_box.encrypt(link)}
    return redirect(url_for("org.account", org_id=org.id, user_id=user.id))


def _account_request_done(org, user, row):
    """The request "Passwort vergessen?" needs no link (as admin._account_request_done)."""
    passwords.request_done(row)
    db.session.commit()
    security_log.event("reset_request_done", by=current_user.id, account=user.id, target=f"org {org.id}")
    flash(de_en("Anfrage als erledigt markiert.", "Request marked as done."), "success")
    if request.form.get("back") == "list":
        return redirect(url_for("org.people", org_id=org.id))
    return redirect(url_for("org.account", org_id=org.id, user_id=user.id))


def _supervisor_action(org, user, action):
    """Betreuung on the card (Ralf 2026-10-29: set later, not only through the invitation): a choice in the list adds
    one, the × removes one or takes a request back; the same rules as on the admin's account page
    (admin._period_action). A site admin enters a person at once; an admin of the organisation only asks the person,
    whoever they choose."""
    back = redirect(url_for("org.account", org_id=org.id, user_id=user.id, _anchor="betreuung"))
    chosen = request.form.get("supervisor", type=int)
    current = account_types.supervisors_of(user)
    if action == "supervisor_remove":
        gone = next((u for u in current if u.id == chosen), None)
        if gone is None:
            asked = next(((row, sup) for row, sup in account_types.requests_of(user) if sup.id == chosen), None)
            if asked is not None:
                account_types.take_back_request(asked[0])
                db.session.commit()
                flash(de_en("Anfrage an {who} zurückgenommen.", "Request to {who} taken back.", who=user.display_name),
                      "success")
            return back
        account_types.set_supervisors(user, [u for u in current if u.id != gone.id])
        db.session.commit()
        flash(de_en("{s} betreut {who} nicht mehr.", "{s} no longer supervises {who}.", s=gone.display_name,
                    who=user.display_name), "success")
        return back
    if not chosen:
        return back
    t = account_types.of(user)
    sup = next((u for u in org_admin._supervisor_choices(org, user) if u.id == chosen), None)
    if sup is None or t is None or not t.supervised:
        flash(de_en("Diese Person kann das Konto nicht betreuen.", "This person cannot supervise the account."), "error")
        return back
    if org_admin._asks_only(sup):
        account_types.request_supervision(user, sup, by=current_user)
        db.session.commit()
        if sup.id == current_user.id:
            flash(de_en("{who} wurde gefragt. Sie betreuen das Konto, sobald {who} auf „Konto“ bestätigt.",
                        "{who} has been asked. You supervise the account once {who} confirms on “Account”.",
                        who=user.display_name), "success")
        else:
            flash(de_en("{who} wurde gefragt. {s} betreut das Konto, sobald {who} auf „Konto“ bestätigt.",
                        "{who} has been asked. {s} supervises the account once {who} confirms on “Account”.",
                        who=user.display_name, s=sup.display_name), "success")
        return back
    account_types.set_supervisors(user, [*current, sup])
    db.session.commit()
    flash(de_en("{s} betreut jetzt {who}.", "{s} now supervises {who}.", s=sup.display_name, who=user.display_name),
          "success")
    return back


@bp.route("/<int:org_id>/people/<int:user_id>/delete", methods=["GET", "POST"])
def delete_account(org_id, user_id):
    """Mark an account at home here for deletion, change what becomes of its things, or take the mark back
    (app/org_delete.py). The account is blocked at once and deleted by the hourly sweep after org_delete.DAYS."""
    from app import accounts, org_delete

    org = g.org
    user = _target(org, user_id)
    row = org_delete.marked(user)
    if request.method == "POST":
        again = _fresh("org.delete_account", org_id=org.id, user_id=user.id)
        if again:
            return again
        if request.form.get("action") == "undo":
            if org_delete.undo(user, current_user):
                flash(de_en("Die Löschung von {n} ist zurückgenommen; das Konto ist wieder offen.",
                            "The deletion of {n} has been taken back; the account is open again.",
                            n=user.display_name), "success")
            return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
        refused = org_delete.refusal(current_user, user, org)
        if refused:
            flash(refused, "error")
            return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
        if row is None and not accounts.name_matches(user, request.form.get("name")):
            flash(de_en("Der eingegebene Name stimmt nicht. Es wurde nichts vorgemerkt.",
                        "The name entered does not match. Nothing was marked."), "error")
            return redirect(url_for("org.delete_account", org_id=org.id, user_id=user.id))
        plan = accounts.plan(user)
        able = org_delete.heirs(org, user)
        choices = org_delete.choices_from_form(request.form, org_delete.items(plan), able)
        _, problems = org_delete.resolve(user, org, choices, plan)
        if problems:  # nothing is marked that the sweep could not carry out: back with what is missing
            for p in problems:
                flash(de_en("„{t}“: {w}.", "“{t}”: {w}.", t=p["title"], w=org_delete.why_label(p["why"])), "error")
            return _delete_page(org, user, row, plan, able, choices), 422
        name = user.display_name
        row = org_delete.mark(user, org, current_user, choices)
        if row.due_at <= utcnow() and org_delete.execute(row):  # was due already: the open points are settled now
            flash(de_en("Das Konto von {n} wurde gelöscht.", "The account of {n} has been deleted.", n=name), "success")
            return redirect(url_for("org.people", org_id=org.id))
        flash(de_en("{n} ist gesperrt und wird am {d} gelöscht. Bis dahin lässt sich das zurücknehmen.",
                    "{n} is blocked and will be deleted on {d}. Until then this can be taken back.",
                    n=name, d=org_delete.when(row.due_at)), "success")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    refused = org_delete.refusal(current_user, user, org)
    if refused and row is None:
        flash(refused, "error")
        return redirect(url_for("org.account", org_id=org.id, user_id=user.id))
    plan = accounts.plan(user)
    return _delete_page(org, user, row, plan, org_delete.heirs(org, user), row.choices if row is not None else None)


def _delete_page(org, user, row, plan, able, choices):
    from app import org_delete

    choices = choices or {}
    return render_template("org/delete.html", org=org, user=user, row=row, plan=plan, heirs=able,
                           items=org_delete.items(plan), choices=choices, days=org_delete.DAYS,
                           heir=choices.get("heir") or (able[0].id if len(able) == 1 else None),
                           role_names=SurveyMember.roles(), active="people", why_label=org_delete.why_label)


@bp.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    """The invited person decides: join the organisation, or not. A guest's home moves here with it (A5), so its admins
    manage the account from then on, as far as orgs.manages allows."""
    found = org_admin.join_of(token)
    if found is None:
        flash(de_en("Diese Einladung gilt nicht (mehr): Sie ist abgelaufen, für ein anderes Konto gedacht, oder wer sie "
                    "erstellt hat, ist kein Admin der Organisation mehr.",
                    "This invitation is not valid (any more): it has expired, is meant for another account, or whoever "
                    "made it is no longer an admin of the organisation."), "error")
        return redirect(url_for("dashboard.index"))
    org, inviter = found
    member = orgs.is_member(current_user, org.id)
    guest = orgs.is_guest(current_user)
    if request.method == "POST" and not member:
        if request.form.get("answer") != "join":
            flash(de_en("Sie sind der Organisation nicht beigetreten.", "You have not joined the organisation."),
                  "success")
            return redirect(url_for("dashboard.index"))
        if guest and orgs.accounts_left(org, lock=True) == 0:
            flash(de_en("{o} hat ihre Höchstzahl an Konten erreicht.", "{o} has reached its maximum number of accounts.",
                        o=org.name), "error")
            return redirect(url_for("org.join", token=token))
        orgs.add(org, current_user, by=inviter)
        if guest:
            orgs.set_home(current_user, org)
        org_admin.note_join_use(token)
        db.session.commit()
        orgs.forget()
        from app import security_log

        security_log.event("organisation_member_joined", account=current_user.id, by=inviter.id, target=f"org {org.id}",
                           kind="home" if guest else "member")
        flash(de_en("Sie gehören jetzt zur Organisation {o}.", "You now belong to the organisation {o}.",
                    o=orgs.label(org)), "success")
        return redirect(url_for("dashboard.index"))
    return org_admin._no_store(render_template("org/join.html", org=org, inviter=inviter, member=member,
                                     guest=guest, token=token))


@bp.route("/<int:org_id>/groups")
def groups(org_id):
    org = g.org
    found = org_admin.groups_of(org)
    from app import groups as groups_mod

    return render_template("org/groups.html", org=org, groups=found, types=orgs.allowed_types(org),
                           new=groups_mod.new_form(org), active="groups")


@bp.route("/<int:org_id>/groups", methods=["POST"])
@autosave.aware
def groups_action(org_id):
    org = g.org
    from app import groups_web as groups_mod_web

    if request.form.get("action") == "new":  # the one dialog "Neue Gruppe" of every page (Ralf 2026-10-24)
        return groups_mod_web.create(org, url_for("org.groups", org_id=org.id))
    back = redirect(url_for("org.groups", org_id=org.id))
    again = _fresh("org.groups", org_id=org.id)
    if again:
        return again

    action = request.form.get("action")
    group = db.session.get(WorkGroup, request.form.get("group_id", type=int) or 0)
    if group is None or orgs.of(group) != org.id:
        abort(404)
    if action == "rename":
        return _group_renamed(org, group, back)
    if action == "delete":
        return _group_deleted(group, back)
    if action == "lead":
        return _group_lead(group, back)
    if action == "may_create":
        return _group_may_create(org, group, back)
    if action == "kinds_preset":
        return _group_kinds(org, group, back)
    if action == "course":
        return _group_course(org, group, back)
    abort(400)


def _group_saved(back):
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return back


def _group_renamed(org, group, back):
    from app import groups as groups_mod

    name = groups_mod._name(request.form.get("name"))
    if name and orgs.group_name_taken(name, org.id, without=group.id):
        flash(orgs.name_taken_said(name), "error")
        return back
    if name:
        groups_mod.rename(group, name)
    return _group_saved(back)


def _group_deleted(group, back):
    from app import groups as groups_mod

    groups_mod.remove(group)
    org_admin._log("organisation_group_deleted", target=f"group {group.id}")
    return _group_saved(back)


def _group_lead(group, back):
    from app import groups as groups_mod

    member = next((m for m in group.members if m.id == request.form.get("member_id", type=int)), None)
    if member is None:
        abort(400)
    groups_mod.make_lead(member)
    return _group_saved(back)


def _group_may_create(org, group, back):
    wanted = request.form.get("value") == "1"
    if wanted and org.may_create is False:
        flash(de_en("Die Organisation lässt niemanden Befragungen anlegen.",
                    "The organisation lets nobody create surveys."), "error")
        return back
    org_admin.group_may_create(group, wanted, current_user)
    return _group_saved(back)


def _group_kinds(org, group, back):
    wanted = kind_access.full(kind_access.from_form(request.form))
    org_admin.group_kinds(group, None if request.form.get("none") == "1" else kind_access.capped(wanted, kind_access.org_cap(org)))
    return _group_saved(back)


def _group_course(org, group, back):
    from app.timeutil import local_today

    t = account_types.get(request.form.get("account_type"))
    until = None
    if t is not None:
        if t not in orgs.allowed_types(org):
            abort(400)
        try:
            until = date.fromisoformat(request.form.get("course_until") or "")
        except ValueError:
            until = None
        if until is not None and until < local_today():
            until = None
        if until is None and account_types.needs_input(t.duration):
            flash(de_en("Bitte ein Enddatum ab heute angeben.", "Please give an end date from today on."), "error")
            return back
    org_admin.group_course(group, t, until)
    return _group_saved(back)


@bp.route("/<int:org_id>/surveys")
def surveys(org_id):
    """The dashboard of the organisation (app/admin/stats.py, only its surveys and people, Ralf 2026-10-17) and its
    surveys: title, kind, status, people, real participations in the period and in all; no content, no answers (A15)."""
    from flask import current_app

    from app.admin import stats as admin_stats
    from app.tables import ROW_SIZES, by_text
    from app.tables_web import Listing

    org = g.org
    period = request.args.get("period") if request.args.get("period") in admin_stats.PERIODS else admin_stats.DEFAULT
    stats = admin_stats.overview(current_app._get_current_object(), period,
                                 admin_stats.read_since(request.args.get("since")), org_id=org.id)
    cols = org_admin.survey_columns(stats["window"]["start"])
    # sortable, searchable and in pages of 10, 20 or 50 like the platform's list (Ralf, 2026-10-17)
    listing = Listing("b", {
        "title": by_text(Survey.title), "kind": cols["kind"], "status": cols["status"],
        "members": cols["first_member"], "period": ([cols["period"], cols["done"]], "desc"),
        "completed": (cols["done"], "desc"),
    }, default="period", then=[by_text(Survey.title), Survey.id], anchor="befragungen", sizes=ROW_SIZES,
        search=org_admin.survey_search())
    rows = listing.rows(org_admin.surveys_listed(org, cols))
    members = org_admin.survey_members([s.id for s, _, _ in rows])
    return render_template("org/surveys.html", org=org, rows=rows, listing=listing, members=members,
                           hidden=org_admin.surveys_hidden(org), active="surveys",
                           stats=stats, stats_mod=admin_stats, period=stats["window"]["key"],
                           periods=admin_stats.period_labels())


@bp.route("/<int:org_id>/constructs")
def constructs(org_id):
    """The constructs the organisation recommends: listed in the questionnaire editor of all its members after their
    own favourites (app/shortlist.py); without a list of its own the platform's list holds."""
    from app import constructs as toolbox
    from app import linked, org_constructs, shortlist

    org = g.org
    own = shortlist.keys(org.id)
    platform = shortlist.keys(None)
    return render_template("org/constructs.html", org=org, active="constructs", keep=str(org.id),
                           rows=[toolbox.shown(toolbox.get(k)) for k in own],
                           platform=[toolbox.shown(toolbox.get(k)) for k in platform], max=shortlist.MAX,
                           own_constructs=org_constructs.of_org(org.id), proposals=org_constructs.proposals(org.id),
                           hidden_constructs=org_constructs.of_org(org.id, hidden=True), uses=org_constructs.uses,
                           english=org_constructs.english_of,
                           elements=linked.palette(current_user), licences=org_constructs.licences(),
                           licence_label=org_constructs.licence_label, contact=org_constructs.contact(),
                           repository=org_constructs.REPOSITORY)


@bp.route("/<int:org_id>/constructs/own", methods=["POST"])
def constructs_own(org_id):
    """Constructs of the organisation (app/org_constructs.py): make one from a linked element (the dialog "Konstrukt
    anlegen"), take over or reject a member's proposal."""
    org = g.org
    action = request.form.get("action")
    back = redirect(url_for("org.constructs", org_id=org.id) + "#eigene")
    try:
        if action == "create":
            return _own_construct_created(org, back)
        if action == "update":
            return _own_construct_updated(org, back)
        if action in ("hide", "show"):
            return _own_construct_shown(org, back, action)
        if action == "take":
            return _proposal_taken(org, back)
        if action == "reject":
            return _proposal_rejected(org, back)
    except ValueError as e:
        db.session.rollback()
        flash(str(e), "error")
        return back
    abort(400)


def _own_construct_saved(org, back, logged):
    from app import constructs as toolbox
    from app import security_log

    security_log.event("org_construct", by=current_user.id, target=f"org {org.id}: {logged}")
    db.session.commit()
    toolbox.rebuild_index(force=True)
    return back


def _own_construct_created(org, back):
    from app import linked, org_constructs

    fields, errors = org_constructs.read(request.form)
    if errors:
        flash(de_en("Bitte ausfüllen: {fields}.", "Please fill in: {fields}.", fields=", ".join(errors)), "error")
        return back
    element = linked.get(request.form.get("element", ""))
    if element is None or not linked.usable(current_user, element):
        raise ValueError(de_en("Bitte ein verknüpftes Element als Grundlage wählen.",
                               "Please choose a linked element as the basis."))
    c = org_constructs.create(org, current_user, element, fields)
    flash(de_en("Angelegt: „{n}“ ({k}), für die Mitglieder der Organisation in „Konstrukte“.",
                "Created: “{n}” ({k}), in “Constructs” for the members of the organisation.", n=c.name, k=c.key),
          "success")
    return _own_construct_saved(org, back, c.key)


def _own_construct_updated(org, back):
    from app import org_constructs

    c = org_constructs.get(org.id, request.form.get("key", "")) or abort(404)
    fields, errors = org_constructs.read(request.form)
    if errors:
        flash(de_en("Bitte ausfüllen: {fields}.", "Please fill in: {fields}.", fields=", ".join(errors)), "error")
        return back
    org_constructs.update(c, org, fields)
    flash(de_en("Gespeichert: „{n}“.", "Saved: “{n}”.", n=c.name), "success")
    return _own_construct_saved(org, back, f"update {c.key}")


def _own_construct_shown(org, back, action):
    from app import org_constructs

    c = org_constructs.get(org.id, request.form.get("key", "")) or abort(404)
    if action == "hide":
        org_constructs.hide(c)
        flash(de_en("„{n}“ steht nicht mehr in „Konstrukte“; Befragungen, die es nutzen, behalten es. Rückgängig: "
                    "unter „Ausgeblendet“ „Wieder zeigen“.", "“{n}” is no longer listed in “Constructs”; surveys that "
                    "use it keep it. To undo: “Show again” under “Hidden”.", n=c.name), "success")
    else:
        org_constructs.show(c)
        flash(de_en("„{n}“ steht wieder in „Konstrukte“.", "“{n}” is listed in “Constructs” again.", n=c.name),
              "success")
    return _own_construct_saved(org, back, f"{action} {c.key}")


def _proposal(org):
    from app.models import ConstructSubmission

    s = db.session.get(ConstructSubmission, request.form.get("sid", type=int) or 0)
    if s is None or s.org_id != org.id:
        abort(404)
    return s


def _proposal_taken(org, back):
    """The member confirmed the rights of use with the proposal."""
    from app import org_constructs

    c = org_constructs.take_over(_proposal(org), org, current_user, request.form)
    flash(de_en("Übernommen: „{n}“ ({k}).", "Accepted: “{n}” ({k}).", n=c.name, k=c.key), "success")
    return _own_construct_saved(org, back, c.key)


def _proposal_rejected(org, back):
    from app import constructs as toolbox
    from app import org_constructs

    org_constructs.reject(_proposal(org), org, request.form.get("note"))
    flash(de_en("Abgelehnt.", "Rejected."), "success")
    db.session.commit()
    toolbox.rebuild_index(force=True)
    return back


@bp.route("/<int:org_id>/constructs/own/<key>.zip")
def construct_file(org_id, key):
    """A construct of the organisation as a file for a pull request to askurious-constructs (app/org_constructs.py)."""
    from flask import Response as FlaskResponse

    from app import brand, org_constructs

    c = org_constructs.get(g.org.id, key)
    if c is None:
        abort(404)
    from urllib.parse import urlsplit

    name, data = org_constructs.pr_zip(c, urlsplit(brand.public_base()).hostname or "")
    return FlaskResponse(data, mimetype="application/zip",
                         headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.route("/<int:org_id>/design")
def design(org_id):
    """The organisation's logo (light and dark) for all its members, and the organisation design, light and dark: the
    standard of the organisation (app/org_designs.py, Ralf 2026-10-19)."""
    from app import org_designs, theme

    org = g.org
    sides = [{"mode": mode, "label": org_designs.mode_label(mode), "design": org_designs.get(org, mode),
              "template": org_designs.get(org, mode, template=True)} for mode in org_designs.MODES]
    return render_template("org/design.html", org=org, logo=theme.org_logo(org.id), folder=theme.org_folder(org.id),
                           sides=sides, sources=org_designs.sources(current_user, org),
                           template_differs=org_designs.template_differs(org), active="design")


@bp.route("/<int:org_id>/design/<any(light, dark):mode>.json")
def design_file(org_id, mode):
    """One side of the organisation design as a design file, to change it elsewhere and upload it again."""
    from app import org_designs

    return org_admin_web._design_download(org_designs.get(g.org, mode), f"{g.org.name}-{mode}")


def _org_editor_urls(org, mode):
    return {name: url_for(f"org.{endpoint}", org_id=org.id, mode=mode) for name, endpoint in (
        ("save", "design_edit_save"), ("sample", "design_edit_sample"), ("check", "design_edit_check"))}


@bp.route("/<int:org_id>/design/<any(light, dark):mode>")
def design_edit(org_id, mode):
    """The organisation design of one side in the design editor (Ralf 2026-10-19: org admins edit it in place), with
    the live preview and the contrast check; the logo stays the organisation's own (above on the page "Design")."""
    from types import SimpleNamespace

    from app import org_designs, theme

    holder = org_designs.Holder(g.org, mode)
    current = theme.clean(holder.theme) or theme.standard()
    return render_template("surveys/design.html", survey=None, design=SimpleNamespace(name=theme.name(current)),
                           org_edit={"org": g.org, "mode": mode, "label": org_designs.mode_label(mode)}, current=current,
                           u=_org_editor_urls(g.org, mode), uid=holder.uid, langs=holder.languages,
                           presets=theme.presets_for(current_user, current["preset"]), can_edit=True, locked=False,
                           designs=[], can_save=False)


@bp.route("/<int:org_id>/design/<any(light, dark):mode>", methods=["POST"])
@autosave.aware
def design_edit_save(org_id, mode):
    from app import org_designs, theme, theme_edit

    org = g.org
    back = redirect(url_for("org.design_edit", org_id=org.id, mode=mode))
    holder = org_designs.Holder(org, mode)
    before = theme.clean(holder.theme) or theme.standard()
    new = theme_edit.from_form(request.form, holder) or theme.standard()
    new = {**new, "scheme": "fixed"}  # each side is its own design; "automatisch" pairs them for the surveys
    new.pop("colors_dark", None)
    found, why = org_designs.check(theme.clean(new) or theme.standard(), mode)
    if found is None:
        flash(why, "error")
        return back
    org_designs.put(org, mode, found, name=theme.name(before))
    db.session.commit()
    org_admin._log("organisation_design", target=f"org {org.id}", kind=f"edit {mode}")
    flash(de_en("Organisationsdesign ({side}) gespeichert. Es gilt für Befragungen, die ab jetzt in der Organisation "
                "entstehen; bestehende Befragungen behalten ihr Aussehen.", "Organisation design ({side}) saved. It applies to "
                "surveys made in the organisation from now on; existing surveys keep their look.",
                side=org_designs.mode_label(mode)), "success")
    return back


@bp.route("/<int:org_id>/design/<any(light, dark):mode>/sample")
def design_edit_sample(org_id, mode):
    from app import org_designs, theme_edit

    holder = org_designs.Holder(g.org, mode)
    lang = request.args.get("lang") if request.args.get("lang") in holder.languages else "de"
    return theme_edit.sample_page(holder, request.args, lang)


@bp.route("/<int:org_id>/design/<any(light, dark):mode>/check")
def design_edit_check(org_id, mode):
    from app import org_designs, theme_edit

    return theme_edit.check(org_designs.Holder(g.org, mode), request.args)


@bp.route("/<int:org_id>/design", methods=["POST"])
@autosave.aware
def design_action(org_id):
    import types

    from app import media, theme

    org = g.org
    back = redirect(url_for("org.design", org_id=org.id))
    action = request.form.get("action")
    if action == "names":
        name = " ".join((request.form.get("name") or "").split())[:orgs.MAX_NAME]
        if not name:
            flash(de_en("Bitte einen Kurznamen angeben.", "Please give a short name."), "error")
            return back
        orgs.set_names(org, name, request.form.get("long_name"))
        db.session.commit()
        org_admin._log("organisation_renamed", target=f"org {org.id}")
        flash(de_en("Namen gespeichert. Neue Beteiligte bekommen den ausführlichen Namen in ihre Befragungstexte; "
                    "bestehende Einträge ändern Sie in der Einwilligung der Befragung.",
                    "Names saved. People newly involved get the full name in their survey texts; existing entries are "
                    "changed in the survey's consent."), "success")
        return back
    if action in ("design_upload", "design_take", "design_remove", "design_template"):
        return _org_design_action(org, action, back)
    if action == "remove_logo":
        current = theme.org_logo(org.id) or {}
        holder = types.SimpleNamespace(uid=theme.org_folder(org.id))
        for key in ("file", "file_dark"):
            if current.get(key):
                media.delete(holder, current[key])
        theme.save_org_logo(org.id, {})
        org_admin._log("organisation_logo", target=f"org {org.id}", kind="removed")
        flash(de_en("Logo entfernt. Befragungen, die es schon haben, behalten ihre Kopie.",
                    "Logo removed. Surveys that have it already keep their copy."), "success")
        return back
    if action != "logo":
        abort(400)
    dark = request.form.get("variant") == "dark"
    current = theme.org_logo(org.id) or {}
    f = request.files.get("file")
    if f is None or not f.filename:
        flash(de_en("Bitte eine Datei auswählen.", "Please choose a file."), "error")
    elif dark and not current:
        flash(de_en("Bitte zuerst das Logo für helle Hintergründe hochladen.",
                    "Please upload the logo for light backgrounds first."), "error")
    else:
        holder = types.SimpleNamespace(uid=theme.org_folder(org.id))  # media stores by folder name
        try:
            saved = media.save_logo(holder, f.read(media.LOGO_MAX_BYTES + 1))
        except ValueError as e:
            flash(str(e), "error")
        else:
            old = current.get("file_dark" if dark else "file")
            current.update({"file_dark": saved["file"], "w_dark": saved["w"], "h_dark": saved["h"]} if dark
                           else {"file": saved["file"], "w": saved["w"], "h": saved["h"]})
            theme.save_org_logo(org.id, current)
            if old:
                media.delete(holder, old)
            org_admin._log("organisation_logo", target=f"org {org.id}", kind="dark" if dark else "light")
            flash(de_en("Logo gespeichert. Mitglieder übernehmen es im Erscheinungsbild einer Befragung; bestehende "
                        "Befragungen behalten ihres.", "Logo saved. Members apply it in the appearance of a survey; "
                        "existing surveys keep theirs."), "success")
    return back


def _org_design_action(org, action, back):
    """Upload, take over or remove a side of the organisation design, or take over the site admins' template."""
    from app import org_designs

    if action == "design_template":
        taken = org_designs.take_template(org, overwrite=True)
        if not taken:
            flash(de_en("Es gibt keine Vorlage der Plattform.", "There is no template of the platform."), "error")
            return back
        db.session.commit()
        org_admin._log("organisation_design", target=f"org {org.id}", kind="template")
        flash(de_en("Vorlage übernommen. Sie gilt für Befragungen, die ab jetzt in der Organisation entstehen; bestehende "
                    "Befragungen behalten ihr Aussehen.", "Template applied. It applies to surveys made in the organisation "
                    "from now on; existing surveys keep their look."), "success")
        return back
    mode = request.form.get("mode")
    if mode not in org_designs.MODES:
        abort(400)
    if action == "design_remove":
        org_designs.put(org, mode, None)
        db.session.commit()
        org_admin._log("organisation_design", target=f"org {org.id}", kind=f"removed {mode}")
        flash(de_en("Organisationsdesign ({side}) entfernt. Befragungen, die es schon haben, behalten ihre Kopie.",
                    "Organisation design ({side}) removed. Surveys that have it already keep their copy.",
                    side=org_designs.mode_label(mode)), "success")
        return back
    if action == "design_upload":
        found, why = org_designs.read_upload(request.files.get("file"), mode)
    else:
        source = org_designs.from_source(current_user, org, request.form.get("source"))
        found, why = (org_designs.check(source, mode) if source is not None
                      else (None, de_en("Bitte ein Farbschema oder Design auswählen.", "Please choose a colour scheme or design.")))
    if found is None:
        flash(why, "error")
        return back
    org_designs.put(org, mode, found)
    db.session.commit()
    org_admin._log("organisation_design", target=f"org {org.id}", kind=f"{action[7:]} {mode}")
    flash(de_en("Organisationsdesign ({side}) gespeichert. Es gilt für Befragungen, die ab jetzt in der Organisation "
                "entstehen, und steht allen Mitgliedern zur Auswahl; bestehende Befragungen behalten ihr Aussehen.",
                "Organisation design ({side}) saved. It applies to surveys made in the organisation from now on and all "
                "members can choose it; existing surveys keep their look.", side=org_designs.mode_label(mode)), "success")
    return back


@bp.route("/<int:org_id>/types")
def types(org_id):
    from app import lang

    org = g.org
    found = account_types.all_types(org_id=org.id)
    have = {t.name_de for t in found}
    return render_template("org/types.html", org=org, types=found, active="types",
                           counts={t.id: account_types.count_of(t) for t in found},
                           templates=[{**t, "label": t["name_en"] if lang.english() else t["name_de"]}
                                      for t in account_types.TEMPLATES if t["name_de"] not in have])


@bp.route("/<int:org_id>/types/<int:type_id>")
def type_page(org_id, type_id):
    org = g.org
    t = account_types.get(type_id)
    if t is None or account_types.org_of(t) != org.id:
        abort(404)
    left_out = len(account_types.exempt_of(t, current_user))  # changes stop short of them (orgs.manages)
    return render_template("org/type.html", org=org, t=t, count=account_types.count_of(t), active="types",
                           exempt=account_types.exempt_said(left_out) if left_out else "")


@bp.route("/<int:org_id>/types", methods=["POST"])
@autosave.aware
def types_action(org_id):
    org = g.org
    again = _fresh("org.types", org_id=org.id)
    if again:
        return again
    for message, category in account_types_web.form_action(request.form, org.id, current_user):
        flash(message, category)
    org_admin._log("account_type_changed", target=f"org {org.id}", kind=(request.form.get("action") or "")[:40])
    return redirect(url_for("org.types", org_id=org.id))
