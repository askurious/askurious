"""The request's side of org_admin: the download of a design."""
from flask import abort


def _design_download(data, stem):
    """A design file as a download (also for the template, app/admin/base.py)."""
    import json
    import re

    from flask import Response as FlaskResponse

    from app import theme

    if data is None:
        abort(404)
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:60] or "design"
    return FlaskResponse(json.dumps(theme.design_file(data), ensure_ascii=False, indent=2), mimetype="application/json",
                         headers={"Content-Disposition": f'attachment; filename="{name}.askurious-design.json"'})
