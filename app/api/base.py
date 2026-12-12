"""The blueprint "api" of /api/v1 and what every request of it goes through (api-konzept.md E2, E5, E11, E12, E14).

- The token: only in the header "Authorization: Bearer askpt_…"; a request with a token (or anything named like one)
  in the address is refused (400), so is a request with an Origin header of another site (403: no browser page of
  another site acts with it; there is no CORS). No cookie is read here (app/factory/routing.py) and none is set; no
  CSRF token is asked, since nothing here is done by a cookie.
- The person of the token is the current user of the request (flask_login reads g._login_user), its messages are in
  their language; every survey a request names is checked against the token's list, the scope and the person's role
  (survey()), at every request.
- Errors are problem details (RFC 9457, application/problem+json), also those of abort().
- Requests per token and per person are limited (limits.allow_api), wrong tokens per sender as before
  (limits.allow_token_try); 429 names Retry-After.
- Every request with a token is in the access log ("Programmzugang", app/audit.py) with the token's name, the scope
  and the survey.
"""
from urllib.parse import urlsplit

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.exceptions import HTTPException

from app import api_tokens, audit, limits
from app.api.registry import DOCS
from app.extensions import csrf, db
from app.lang import de_en
from app.models import Survey, utcnow

bp = Blueprint("api", __name__, url_prefix="/api/v1")
csrf.exempt(bp)  # nothing here is done by a cookie: the token in the header names the person

PREFIX = "/api/v1/"
DEFAULT_LIMIT, MAX_LIMIT = 50, 200
PROBLEM = "application/problem+json"


class Problem(Exception):
    """An answer that refuses the request, as problem details (RFC 9457)."""

    def __init__(self, status, detail, headers=None, extra=None):
        super().__init__(detail)
        self.status, self.detail, self.headers, self.extra = status, detail, headers or {}, extra or {}


def problem(status, detail, headers=None, extra=None):
    """extra: further members of the problem details (RFC 9457 allows them), e.g. the current "version" of a 412."""
    from werkzeug.http import HTTP_STATUS_CODES

    response = jsonify({"type": "about:blank", "title": HTTP_STATUS_CODES.get(status, "Error"), "status": status,
                        "detail": detail, **(extra or {})})
    response.status_code = status
    response.mimetype = PROBLEM
    response.headers["Cache-Control"] = "no-store"
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


@bp.errorhandler(Problem)
def _problem(e):
    return problem(e.status, e.detail, e.headers, e.extra)


@bp.errorhandler(HTTPException)
def _http(e):
    if e.response is not None:  # an answer of its own (abort(make_response(...)) of a shared helper)
        return e.response
    return problem(e.code or 500, e.description or "", dict(e.get_headers()) if e.code == 405 else None)


def _same_origin(origin):
    own, other = urlsplit(request.host_url), urlsplit(origin)
    return (other.scheme, other.netloc) == (own.scheme, own.netloc)


def bearer():
    """The value of "Authorization: Bearer …", or ""."""
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def refuse_unknown():
    """The answer to a wrong or missing token: counted per sender, and refused with 429 once there were too many."""
    if not limits.allow_token_try(count=False):
        return problem(429, de_en("Zu viele falsche Token; bitte später erneut versuchen.",
                                  "Too many wrong tokens; please try again later."),
                       {"Retry-After": str(current_app.config["TOKEN_TRY_WINDOW"])})
    limits.allow_token_try()
    return problem(401, de_en("Kein gültiges Token (Header „Authorization: Bearer askpt_…“).",
                              "No valid token (header “Authorization: Bearer askpt_…”)."),
                   {"WWW-Authenticate": 'Bearer realm="askurious"'})


@bp.before_request
def _guard():
    """Token, person, scope and limits of this request (the survey is checked by the route: survey())."""
    if any(name in request.args for name in api_tokens.QUERY_NAMES):
        return problem(400, de_en("Das Token gehört in den Header „Authorization: Bearer …“, nie in die Adresse.",
                                  "The token belongs in the header “Authorization: Bearer …”, never in the address."))
    origin = request.headers.get("Origin")
    if origin and not _same_origin(origin):
        return problem(403, de_en("Abrufe von Seiten anderer Adressen sind nicht erlaubt.",
                                  "Requests from pages of other addresses are not allowed."))
    spec = DOCS.get(request.endpoint or "")
    if spec is None or spec.scope is None:
        return None  # an unknown address (404 below) or the description of the interface
    row = api_tokens.find(bearer())
    if row is None:
        return refuse_unknown()
    owner = api_tokens.owner_of(row)
    if owner is not None:
        from app.lang import of

        g.ui_lang = of(owner)
    if row.expires_at < utcnow():
        return problem(401, de_en("Das Token ist abgelaufen; unter „Konto › Verbindungen“ lässt sich ein neues anlegen.",
                                  "The token has expired; a new one can be created under “Account › Connections”."),
                       {"WWW-Authenticate": 'Bearer realm="askurious", error="invalid_token"'})
    from app import brand, oauth

    if oauth.bound_elsewhere(row, brand.public_base(), "/api/v1"):
        return problem(401, de_en("Dieses Token gilt nicht für /api/v1.", "This token does not hold for /api/v1."),
                       {"WWW-Authenticate": 'Bearer realm="askurious", error="invalid_token"'})
    refused = api_tokens.owner_refusal(owner)
    if refused:
        return problem(403, refused)
    if spec.scope != "any" and not api_tokens.has(row.scopes, spec.scope):  # names of before count as today's
        return problem(403, de_en("Diesem Token fehlt der Bereich „{s}“.", "This token lacks the scope “{s}”.",
                                  s=spec.scope), {"WWW-Authenticate": f'Bearer realm="askurious", '
                                                                       f'error="insufficient_scope", scope="{spec.scope}"'})
    if not limits.allow_api(row.id, owner.id):
        return problem(429, de_en("Zu viele Abrufe; bitte später erneut versuchen.",
                                  "Too many requests; please try again later."),
                       {"Retry-After": str(current_app.config.get("API_WINDOW", 3600))})
    row.last_used_at = utcnow()  # stored with the request's transaction by the route (its _send_back)
    g._login_user = owner  # the person of the token is the current user of this request
    g.coding_user = owner  # what they code blind stays out of every file (coding.hidden)
    g.api_token, g.api_scope = row, spec.scope
    audit.done(user=owner, detail=f"Token „{row.name}“, {spec.scope}")
    return None


@bp.after_request
def _plain_answer(response):
    """Nothing of this address is kept by a browser or a proxy."""
    response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response


def token():
    return g.api_token


def token_user():
    """The person of the token (the current user of this request)."""
    return g._login_user


def survey(survey_id, need=None):
    """The survey of this request if the token reaches it with its scope (and the role `need`, where a request asks
    more than its scope), else a Problem (404 or 403)."""
    found = db.session.get(Survey, survey_id)
    refused = api_tokens.reaches(g.api_token, g._login_user, found, g.api_scope, need)
    if refused:
        raise Problem(*refused)
    g.audit_survey = found  # the access log names the survey
    return found


def interview(survey_id, rid):
    """(guide, interview) of this request, or a Problem."""
    from app import api_queries

    found = survey(survey_id)
    row = api_queries.interview(found, rid)
    if row is None:
        raise Problem(404, de_en("Kein Interview mit dieser Nummer.", "No interview with this number."))
    return found, row


def json_items(keys):
    """The entries of a JSON body {"items": [{key: value, ...}, ...]} as tuples in the order of `keys`; 400 if the body
    has another shape. Text values only, at most 2000 entries."""
    body = request.get_json(silent=True)
    rows = body.get("items") if isinstance(body, dict) else None
    if not isinstance(rows, list) or len(rows) > 2000 or not all(
            isinstance(r, dict) and all(isinstance(r.get(k), str) for k in keys) for r in rows):
        raise Problem(400, de_en("Erwartet wird {{\"items\": [{{{keys}}}]}} mit Texten.",
                                 "Expected is {{\"items\": [{{{keys}}}]}} with texts.",
                                 keys=", ".join(f'"{k}"' for k in keys)))
    return [tuple(r[k] for k in keys) for r in rows]


def limit():
    value = request.args.get("limit", DEFAULT_LIMIT, type=int)
    if value is None or not 1 <= value <= MAX_LIMIT:
        raise Problem(400, de_en("„limit“ muss zwischen 1 und {n} liegen.", "“limit” must be between 1 and {n}.",
                                 n=MAX_LIMIT))
    return value


def cursor():
    """The position the cursor of the address names (0 without one); a cursor that is not one of ours: 400."""
    from app import api_queries

    try:
        return api_queries.cursor_position(request.args.get("cursor"))
    except ValueError:
        raise Problem(400, de_en("Ungültiger „cursor“.", "Invalid “cursor”.")) from None


def next_cursor(position):
    from app import api_queries

    return api_queries.cursor_text(position)


def page(items, position, more):
    """A page of a list: {"items", "next"}; "next" is the cursor of the following page or null at the end."""
    return jsonify({"items": items, "next": next_cursor(position) if more else None})


def pool():
    """The data pool the address names, else the survey's saved one (as the export page and the read tokens)."""
    from app import api_queries

    args = request.args
    return api_queries.pool(g.audit_survey, sources=args.getlist("source") if "source" in args else None,
                            include_all=args.get("all") == "1" if "all" in args else None,
                            drop=args.get("drop") == "1" if "drop" in args else None,
                            scales=args.get("scales") == "1", standard=args.get("standard") == "1")


def file(body, mimetype, name):
    """A file as the answer, to be saved under `name` (RFC 6266: a plain ASCII name without quotes, backslashes or
    separators, and the whole name UTF-8 encoded in filename*; a label typed by an interviewer may hold any of them)."""
    from urllib.parse import quote

    from flask import Response

    name = str(name)
    plain = "".join(c if 32 <= ord(c) < 127 and c not in '"\\;' else "_" for c in name)
    exact = "" if plain == name else f"; filename*=UTF-8''{quote(name, safe='')}"
    return Response(body, mimetype=mimetype, headers={"Content-Disposition": f'attachment; filename="{plain}"{exact}'})


def heavy_answer():
    """A large data set is computed as a job (report_jobs_web.api_response: 202 with Prefer: respond-async, else it
    waits a while) and a place among the heavy evaluations is taken; None when the route may go on at once."""
    from app import heavy, report_jobs_web

    report = report_jobs_web.api_response(g.audit_survey, f"p{g.api_token.id}")
    if report is not None:
        return report
    if not heavy.hold(account=g._login_user.id):
        return heavy.busy()
    return None
