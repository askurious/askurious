"""/api/v1/monitoring: the use of the platform, or of one organisation, as counts and the state of the services, for a
desk display or a script (app/monitoring_feed.py). Only with the scope monitoring:read, which only admins of the
platform or of an organisation can give a token of their own (app/api_tokens.py, OWN_ONLY), and only while the person
still is such an admin: a site admin reads the whole platform or, with ?org=, one organisation; an admin of an
organisation reads that organisation (with ?org= when they are the admin of several). Ralf, 2026-12-05."""
from flask import jsonify, request

from app import feedback, monitoring_feed, orgs
from app.api.base import Problem, bp, token_user
from app.api.registry import Param, doc
from app.extensions import db
from app.lang import de_en
from app.models import Organisation

ORG = Param("org", "query", "integer", "Nummer der Organisation; ohne Angabe die ganze Plattform (Admins der "
            "Plattform) bzw. die eigene Organisation (Admins einer Organisation)", "number of the organisation; "
            "without it the whole platform (site admins) or one's own organisation (admins of an organisation)")


def _readable(user):
    """The organisations this person administers, for one view each on a display. A site admin may read any other
    organisation too (?org=), but the list stays their own (Ralf, 2026-12-05: the platform and one's own organisations,
    not all of them)."""
    return [{"id": o.id, "name": o.name} for o in orgs.administered(user)]


def _organisation(user):
    """(org_id or None for the whole platform, its name) that this person may read, or a Problem."""
    asked = request.args.get("org", type=int)
    if "org" in request.args and asked is None:
        raise Problem(400, de_en("„org“ muss eine Zahl sein.", "“org” must be a number."))
    mine = {o.id: o.name for o in orgs.administered(user)}
    if orgs.site_admin(user):  # ADMIN_ORCIDS, not the column: the API never brings it in step (auth.load_user)
        if asked is None:
            return None, None
        found = db.session.get(Organisation, asked)
        if found is None:
            raise Problem(404, de_en("Keine Organisation mit dieser Nummer.", "No organisation with this number."))
        return found.id, found.name
    if asked is not None:
        if asked not in mine:
            raise Problem(403, de_en("Nur Admins dieser Organisation sehen ihr Monitoring.",
                                     "Only the admins of this organisation see its monitoring."))
        return asked, mine[asked]
    if not mine:
        raise Problem(403, de_en("Nur Admins der Plattform oder einer Organisation sehen das Monitoring.",
                                 "Only admins of the platform or of an organisation see the monitoring."))
    if len(mine) > 1:
        raise Problem(400, de_en("Sie sind Admin mehrerer Organisationen; bitte „org“ angeben: {ids}.",
                                 "You are an admin of several organisations; please give “org”: {ids}.",
                                 ids=", ".join(str(i) for i in sorted(mine))))
    (only, name), = mine.items()
    return only, name


@bp.get("/monitoring")
@doc("monitoring", "monitoring:read", "Nutzung als Zählungen (31 Tage, 168 Stunden, 96 Viertelstunden, laufende "
     "Teilnahmen, derselbe Tag vor einer Woche bis zur selben Uhrzeit) und Zustand der Dienste: der ganzen Plattform für "
     "ihre Admins, einer Organisation für deren Admins; dazu die Organisationen, die die Person administriert; für die "
     "ganze Plattform auch die Rückmeldungen als Zahlen („feedback“: offene je Art, neue der letzten 7 Tage), sonst null",
     "Use as counts (31 days, 168 hours, 96 quarter hours, participations running, the same day a week ago until the "
     "same time) and the state of the services: of the whole platform for its admins, of an organisation for its "
     "admins; with the organisations the person administers; for the whole platform also the feedback as counts "
     "(“feedback”: open per kind, new in the last 7 days), otherwise null", params=(ORG,), survey=False)
def monitoring():
    user = token_user()
    org_id, name = _organisation(user)
    answer = jsonify({**monitoring_feed.api_answer(org_id), "org": None if org_id is None else {"id": org_id, "name": name},
                      "orgs": _readable(user),
                      # only counts, only for the whole platform (Ralf 2026-12-08)
                      "feedback": feedback.display_counts() if org_id is None else None})
    db.session.commit()  # the token's last use and the counted request (api.base._guard)
    return answer
