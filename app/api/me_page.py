"""/api/v1/me: the person of the token and the token itself (scopes, list of surveys, end)."""
from flask import g, jsonify

from app import api_tokens
from app.api.base import bp
from app.api.registry import doc
from app.extensions import db


def _send_back(response):
    """The answer of a route of this module: the token's last use and the request counted against its limits
    (api.base._guard) are stored with it, at the end of the request's transaction."""
    db.session.commit()
    return response


@bp.get("/me")
@doc("account", "any", "Die Person des Tokens und das Token selbst (Name, Bereiche, Befragungen, Ablauf)",
     "The person of the token and the token itself (name, scopes, surveys, expiry)", survey=False)
def me():
    from app.api_queries import when
    from app.lang import of
    from app.models import is_orcid

    user, row = g._login_user, g.api_token
    return _send_back(jsonify({"id": user.id, "name": user.display_name, "orcid": user.orcid if is_orcid(user.orcid) else None,
                    "language": of(user),
                    "token": {"name": row.name, "scopes": api_tokens.normalised(row.scopes), "surveys": row.surveys,
                              "created_at": when(row.created_at), "expires_at": when(row.expires_at)}}))
