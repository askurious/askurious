"""The request's side of account_types: what the form of a type asked for."""
from app import account_types
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import AccountType, Organisation


def form_action(form, org_id, by):
    """Save one type of the organisation, add one (empty or from a template), make one the type for new accounts,
    hide, delete (only without accounts and not the type for new accounts), carry a change over to its accounts (N2).
    Returns [(message, category)]; raises 404 for a type of another organisation, 400 for an unknown action."""
    from flask import abort

    from app import kind_access, orgs

    action = form.get("action")
    t = account_types.get(form.get("type_id"))
    if t is not None and account_types.org_of(t) != orgs.key(org_id):
        abort(404)
    if action not in ("new", "template") and t is None:
        abort(404)
    if action == "template":
        t = account_types.from_template(form.get("template"), org_id)
        if t is None:
            abort(400)
        db.session.commit()
        return [(de_en("Nutzertyp „{t}“ aus der Vorlage angelegt.", "User type “{t}” created from the template.",
                       t=account_types.name(t)), "success")]
    if action in ("save", "new"):
        name_de = " ".join((form.get("name_de") or "").split())[:80]
        name_en = " ".join((form.get("name_en") or "").split())[:80]
        mode = form.get("duration_mode") or "none"
        n = (form.get("duration_n") or "").strip()
        if not name_de:
            return [(de_en("Bitte einen Namen angeben.", "Please give a name."), "error")]
        if mode in ("m", "w"):
            if n and not (is_whole(n) and 1 <= int(n) <= (account_types.MAX_MONTHS if mode == "m" else account_types.MAX_WEEKS)):
                return [(de_en("Bitte eine Laufzeit von 1 bis {n} angeben oder das Feld leer lassen.",
                               "Please give a period from 1 to {n} or leave the field empty.",
                               n=account_types.MAX_MONTHS if mode == "m" else account_types.MAX_WEEKS), "error")]
            duration = f"{mode}:{n}"
        elif mode == "d":
            duration = "d:"
        else:
            duration = ""
        months = (form.get("delete_months") or "").strip()
        if months and not (is_whole(months) and 1 <= int(months) <= 120):
            return [(de_en("Löschen nach: 1 bis 120 Monate, oder leer für nie.",
                           "Delete after: 1 to 120 months, or empty for never."), "error")]
        if t is None:
            key = orgs.key(org_id)
            t = AccountType(org_id=None if key == orgs.default_id() else key, position=len(account_types.all_types(org_id=key)))
            db.session.add(t)
        t.name_de, t.name_en, t.duration = name_de, name_en, duration
        # an organisation's admins give a type no more than the organisation allows
        t.kinds = kind_access.within(kind_access.from_form(form), db.session.get(Organisation, orgs.key(org_id)),
                                     orgs.acts_as_site_admin(by))
        t.supervised = form.get("supervised") == "1"
        t.delete_months = int(months) if months else None
        db.session.commit()
        return [(de_en("Nutzertyp „{t}“ gespeichert. Er gilt für Konten, die ab jetzt mit ihm dazukommen.",
                       "User type “{t}” saved. It applies to accounts that join with it from now on.", t=account_types.name(t)),
                 "success")]
    if action == "default":
        for other in account_types.all_types(org_id=account_types.org_of(t)):
            other.is_default = other.id == t.id
        t.hidden = False
        db.session.commit()
        return [(de_en("Neue Konten bekommen jetzt den Nutzertyp „{t}“.", "New accounts now get the user type “{t}”.",
                       t=account_types.name(t)), "success")]
    if action == "hide":
        if t.is_default:
            return [(de_en("Den Typ für neue Konten können Sie nicht ausblenden.",
                           "The type for new accounts cannot be hidden."), "error")]
        t.hidden = not t.hidden
        db.session.commit()
        return []
    if action == "delete":
        if t.is_default or account_types.count_of(t):
            return [(de_en("Nur ein Typ ohne Konten, der nicht für neue Konten gilt, lässt sich löschen; sonst ausblenden.",
                           "Only a type without accounts that does not apply to new accounts can be deleted; otherwise "
                           "hide it."), "error")]
        db.session.delete(t)
        db.session.commit()
        return [(de_en("Nutzertyp gelöscht.", "User type deleted."), "success")]
    if action == "apply_all":
        n, left_out = account_types.apply_to_all(t, by)
        db.session.commit()
        said = [(de_en("Befragungstypen und Anlegerecht von „{t}“ auf {n} Konten übertragen; die Laufzeiten bleiben.",
                       "Survey types and right to create of “{t}” carried over to {n} accounts; the periods stay.",
                       t=account_types.name(t), n=n), "success")]
        if left_out:
            said.append((account_types.exempt_said(left_out), "info"))
        return said
    abort(400)
