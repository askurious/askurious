"""What the second factor needs of the request: how this browser signed in and what it proved, and the gates that send a
person to the proof first. The factors themselves: app/twofactor.py."""
import time
from urllib.parse import urlsplit

from flask import current_app, flash, redirect, request, session, url_for
from flask_login import current_user

from app import accounts_web, orgs, passkeys, twofactor
from app.lang import de_en
from app.links import local_path


def via():
    """How this browser signed in (SIGNED_IN_VIA), or None for a session from before it was kept."""
    return session.get(twofactor.SIGNED_IN_VIA)


def _passed(by=None):
    """Mark this browser as having given a code, for this account and its sign-in version. by: VIA_PASSKEY when a
    passkey of the account confirmed in place of the code (passkeys.confirm)."""
    session["totp_ok"] = {"user": current_user.get_id(), "at": time.time(), **({"by": by} if by else {})}


def passkey_proved():
    """verified() by a passkey of the account in place of the code: enough also without a factor set up."""
    entry = session.get("totp_ok")
    return verified() and isinstance(entry, dict) and entry.get("by") == twofactor.VIA_PASSKEY


def verified():
    entry = session.get("totp_ok")
    hours = current_app.config.get("ADMIN_TOTP_HOURS", 12)
    return (isinstance(entry, dict) and entry.get("user") == current_user.get_id()
            and time.time() - float(entry.get("at") or 0) <= hours * 3600)


def by_passkey():
    """Whether this browser signed in with a passkey: as good as password and code (VIA_PASSKEY), so the pages of the
    administration ask for no code and no factor has to be set up for them."""
    return via() == twofactor.VIA_PASSKEY


def orcid_exempt(user=None):
    """Whether this browser's ORCID sign-in spares the account the code: never a site admin while
    ADMIN_CODE_AFTER_ORCID is on (Ralf 2026-11-20), everyone else as before (Ralf 2026-10-13)."""
    if via() != twofactor.VIA_ORCID:
        return False
    user = current_user if user is None else user
    return not (current_app.config.get("ADMIN_CODE_AFTER_ORCID", True)
                and (twofactor.site_admin(user)))


def _way_on():
    """Where the proof leads on to: this page; for a sent form the address that sends it again (accounts_web.hold),
    else the page it was sent from."""
    if request.method == "GET":
        return local_path(request.full_path.rstrip("?"))
    sent_from = urlsplit(request.referrer or "")
    page = None
    if sent_from.netloc == request.host:
        page = local_path(sent_from.path + ("?" + sent_from.query if sent_from.query else "")) or None
    return accounts_web.hold("code", page) or page


def gate():
    """For pages of the administration: None if the admin may go on; else the way to the setup or to the code,
    back to this page afterwards."""
    if not current_user.is_authenticated or orcid_exempt() or by_passkey():
        return None
    if not twofactor.active() and not twofactor.required_at_signin(current_user) and not getattr(current_user, "is_admin", False):
        return None
    if passkey_proved():
        return None  # a passkey of the account confirmed in place of the code
    if not twofactor.enabled(current_user) and twofactor._passkey_offered():
        return redirect(url_for("twofactor.ask", next=_way_on()))  # no factor set up, but a passkey to confirm with
    if not twofactor.enabled(current_user):
        flash(de_en("Für die Administration braucht Ihr Konto einen zweiten Faktor (Code aus einer Authenticator-App). "
                    "Bitte jetzt einrichten.",
                    "For the administration your account needs a second factor (a code from an authenticator app). "
                    "Please set it up now."), "warning")
        return redirect(url_for("twofactor.setup", next=_way_on()))
    if not verified():
        return redirect(url_for("twofactor.ask", next=_way_on()))
    return None


def org_gate():
    """For the pages of an organisation's admins (app/org_admin.py, A20): as for the administration, after a sign-in
    with a password a code from the authenticator app, set up first if need be; an ORCID sign-in is enough, except
    for a site admin while ADMIN_CODE_AFTER_ORCID is on (orcid_exempt)."""
    if not current_user.is_authenticated or orcid_exempt() or by_passkey():
        return None
    if passkey_proved():
        return None
    if not twofactor.enabled(current_user) and twofactor._passkey_offered():
        return redirect(url_for("twofactor.ask", next=_way_on()))
    if not twofactor.enabled(current_user):
        flash(de_en("Für die Verwaltung einer Organisation braucht Ihr Konto einen zweiten Faktor (Code aus einer "
                    "Authenticator-App). Bitte jetzt einrichten.",
                    "To manage an organisation your account needs a second factor (a code from an authenticator app). "
                    "Please set it up now."), "warning")
        return redirect(url_for("twofactor.setup", next=_way_on()))
    if not verified():
        return redirect(url_for("twofactor.ask", next=_way_on()))
    return None


# what a browser that still has to set up the factor its organisation asks for may open (org_rule): the setup, the
# sign-in and sign-out, the terms and the setup assistant before it, and what has its own way in (participants,
# shared links, tokens)
ORG_RULE_OPEN = ("static", "auth.", "twofactor.", "passkeys.", "terms.", "account_setup.", "public.", "participate.",
                 "media.", "healthz", "cron.", "board_share.", "quota_share.", "preview_share.", "data_access.api_",
                 "mcp.", "api.", "oauth.")


def org_rule():
    """before_request: an account whose home organisation asks for a second factor (orgs.factor_required) goes on
    only in a browser that signed in with ORCID, a passkey or password and code, or gave the code since; else it gives
    the code or, without a factor, sets one up first (a browser signed in before the admins switched the rule on, or
    with a one-time link)."""
    if not current_user.is_authenticated or via() in (twofactor.VIA_ORCID, twofactor.VIA_PASSKEY, twofactor.VIA_CODE):
        return None
    endpoint = request.endpoint or ""
    if any(endpoint == e or endpoint.startswith(e) for e in ORG_RULE_OPEN) or verified():
        return None
    if not orgs.factor_required(current_user):
        return None
    if twofactor.enabled(current_user) or passkeys.offered():
        return redirect(url_for("twofactor.ask", next=_way_on()))
    flash(de_en("Ihre Organisation verlangt für jedes Konto einen zweiten Faktor (Code aus einer Authenticator-App). "
                "Bitte jetzt einrichten.",
                "Your organisation asks every account for a second factor (a code from an authenticator app). "
                "Please set it up now."), "warning")
    return redirect(url_for("twofactor.setup", next=_way_on()))


def admin_page():
    """For a page or action of site admins outside the administration (complaints, pooled construct data): 403 for
    everyone else, else as gate(): None if the admin may go on, or the way to the code (security audit 2026-10-06,
    H2)."""
    from flask import abort

    if not current_user.is_authenticated or not current_user.is_admin:
        abort(403)
    return gate()


def admin_rights(user):
    """Whether `user` acts with the rights of a site admin on an ordinary page (linked elements, short labels): only
    with a code given in this browser, like the administration (after an ORCID sign-in without one only while
    ADMIN_CODE_AFTER_ORCID is off) (H2 of the audit
    2026-10-06; ADMIN_TOTP plays no part since #984, Abgleich 2026-10-15 T01-N4). Without the code the account acts
    like any other; nothing is asked on the way."""
    if not twofactor.site_admin(user):  # ADMIN_ORCIDS, not the column a sign-in brings in step
        return False
    from flask import has_request_context

    own = has_request_context() and current_user.is_authenticated and current_user.id == user.id
    if own and via() == twofactor.VIA_PASSWORD:
        return False  # a password without a code is never enough for a site admin (T3; auth.load_user ends it too)
    if own and (orcid_exempt(user) or by_passkey()):
        return True
    return own and (passkey_proved() or (twofactor.enabled(user) and verified()))


def org_rights(user):
    """Whether `user`, signed in in this browser, acts with the rights of an organisation's admin on a page outside
    /org/ (orgs.acts_as_org_admin): what org_gate lets through, without asking anything on the way. Without it the
    account acts like a member (security check 2026-12-13)."""
    if via() == twofactor.VIA_PASSWORD:
        return False  # a password alone; with the code the sign-in counts as "password+code"
    return (via() == twofactor.VIA_CODE or orcid_exempt(user) or by_passkey() or passkey_proved()
            or (twofactor.enabled(user) and verified()))


def site_admin_proof():
    """For an action on the own account of a site admin that could take away a way in or the account itself
    ("Passwort vergessen", removing the password): None when this browser proved the second factor as the
    administration asks it, else the way to it (gate). Other accounts need nothing more (security check 2026-12-13)."""
    if not current_user.is_authenticated or not twofactor.site_admin(current_user):
        return None
    return gate()
