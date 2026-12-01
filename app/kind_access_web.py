"""The request's side of kind_access: refusing a page for a survey type the person may not create."""
from app.lang import de_en
from app import kind_access


def refuse(kind):
    """The answer to a request for a type the person may not create or open: 404, as for an unknown page."""
    from flask import abort

    abort(404)


def require_create(user, kind):
    """A type the person cannot even edit is not there (404); that it may not create one the caller says."""
    if not kind_access.edits(user, kind):
        refuse(kind)


def creation_refused(user, kind):
    """None when the person may create a survey of this type; else 404 for a type it does not even edit, or the
    dashboard with the reason (the pages "neue Befragung" of each type)."""
    if kind_access.may_create(user, kind):
        return None
    require_create(user, kind)
    from flask import flash, redirect, url_for

    # "Admin der Plattform" and the way to them, as on the dashboard (UI/UX audit 2026-10-09, X72)
    flash(de_en("Ihr Konto ist für die Mitarbeit in Befragungen und Gruppen freigeschaltet, zu denen Sie eingeladen "
                "wurden. Für eigene {kinds} schreiben Sie über „Rückmeldung geben“ (🐞 oben) an die Admins der Plattform.",
                "Your account is enabled for working on surveys and groups you were invited to. For {kinds} of your own, "
                "write to the platform admins via “Give feedback” (🐞 at the top).", kinds=kind_access.plural(kind)), "error")
    return redirect(url_for("dashboard.index"))
