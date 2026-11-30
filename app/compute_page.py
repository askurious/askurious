"""The pages of app/compute.py (the blueprint "compute"). Its logic stays in app/compute.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, current_app, jsonify, request

from app import compute
from app.extensions import csrf


bp = Blueprint("compute", __name__, url_prefix="/rechenknecht")


def _message():
    """The JSON of a signed message from the Rechenknecht, else 403/400."""
    secret = current_app.config.get("COMPUTE_SECRET")
    if not compute._signed_headers_fit(request.headers):
        abort(403)  # the body stays unread
    body = request.get_data(cache=False)
    if not compute.enabled() or not compute.verify(secret, request.headers, request.path[len(bp.url_prefix):], body,
                                   method=request.method):
        abort(403)
    try:
        data = compute.unpack(body)
    except ValueError:
        abort(400)
    if not isinstance(data, dict) or not compute.JOB.match(str(data.get("job") or "")):
        abort(400)
    return data


@bp.route("/stand", methods=["POST"])
@csrf.exempt
def progress():
    from app import maxdiff_hb

    data = _message()
    index = maxdiff_hb._read(compute._index(current_app, data["job"]))
    if not index:
        return jsonify(ok=False), 404
    marker = maxdiff_hb._read(index["paths"][1]) or {}
    # the time the message was signed at: one signed before the last one taken is not taken again, in whichever
    # process it arrives (the nonces of verify are kept per process), so a recorded message cannot set the bar back
    sent = int(request.headers.get("X-Compute-Time") or 0)
    if marker.get("remote") == data["job"] and marker.get("state") == "running" and sent >= int(marker.get("sent") or 0):
        try:
            fraction = min(1.0, max(0.0, float(data.get("progress") or 0)))
        except (TypeError, ValueError):
            fraction = 0.0
        marker.update(progress=round(fraction, 3), beat=compute._now().isoformat(), sent=sent)
        maxdiff_hb._write(index["paths"][1], marker)
    return jsonify(ok=True)


@bp.route("/ergebnis", methods=["POST"])
@csrf.exempt
def result():
    data = _message()
    ok = compute.deliver(current_app._get_current_object(), data["job"], result=data.get("result"),
                 error=None if "result" in data else (data.get("error") or "?"))
    return jsonify(ok=ok), 200 if ok else 404
