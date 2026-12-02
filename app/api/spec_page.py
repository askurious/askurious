"""/api/v1/openapi.json: the description of the interface, without a token (app/api_spec.py makes it from the
registry; api-konzept.md E11, E15). The handbook has the same as a reference (/docs/api)."""
from flask import jsonify

from app.api.base import bp
from app.api.registry import doc


@bp.get("/openapi.json")
@doc("spec", None, "Diese Beschreibung der Schnittstelle (OpenAPI 3.1)", "This description of the interface "
     "(OpenAPI 3.1)", survey=False)
def openapi():
    from app import api_spec, brand

    return jsonify(api_spec.openapi(brand.public_base()))
