"""The pages of app/handbook.py (the blueprint "handbook"). Its logic stays in app/handbook.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, render_template, request, url_for

from app import brand, handbook
from app.handbook_md import PAGES, render
from app.lang import current, de_en


bp = Blueprint("handbook", __name__, url_prefix="/docs")


def _show(name):
    if name not in PAGES:
        abort(404)
    body, toc = render(handbook._branded(handbook._for_kinds(handbook._source(name, current()))))
    pages = [(p, brand.apply(de_en(*handbook.TITLES[p]))) for p in PAGES]
    return render_template("handbook/page.html", name=name, body=body, toc=toc, pages=pages,
                           title=brand.apply(de_en(*handbook.TITLES[name])))


@bp.route("/search")
def search_page():
    query = (request.args.get("q") or "").strip()[:100]
    pages = [(p, brand.apply(de_en(*handbook.TITLES[p]))) for p in PAGES]
    return render_template("handbook/search.html", name="search", pages=pages, toc=[], query=query,
                           results=handbook.search(query) if query else [], title=de_en("Suche", "Search"))


@bp.route("/")
def index():
    return _show("index")


def _overview():
    """/docs/dialogs, the former single page "Seiten und Dialoge": its pages with their chapters; an old link with a
    section (#4-einstellungen) is sent on to the page that has it (static/handbook.js, data-handbook-anchors)."""
    import json

    lang = current()
    parts = []
    for p in handbook.DIALOG_PAGES:
        _body, toc = render(handbook._for_kinds(handbook._source(p, lang)))
        parts.append((p, brand.apply(de_en(*handbook.TITLES[p])), toc))
    targets = {a: url_for("handbook.page", name=p) for a, p in handbook.anchors(lang).items() if p in handbook.DIALOG_PAGES}
    pages = [(p, brand.apply(de_en(*handbook.TITLES[p]))) for p in PAGES]
    return render_template("handbook/overview.html", name="dialogs", parts=parts, pages=pages, toc=[],
                           targets=json.dumps(targets, ensure_ascii=False), title=brand.apply(de_en(*handbook.TITLES["dialogs"])))


@bp.route("/<name>")
def page(name):
    if name == "index":
        abort(404)
    if name == "dialogs":
        return _overview()
    return _show(name)
