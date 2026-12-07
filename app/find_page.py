"""The pages of the function search (app/find.py, app/static/find.js): the list of functions and surveys the dialog
searches, the questions of the open survey, the surveys a function picked outside one can open in, and the count of a
picked function. Researchers' side only."""
from flask import Blueprint, abort, jsonify, request
from flask_login import current_user, login_required

from app import find
from app.extensions import db
from app.models import Survey

bp = Blueprint("find", __name__, url_prefix="/find")


def _survey():
    """The survey the page names (?survey=<id>), or None: whether the person may open it, find.py decides."""
    sid = request.args.get("survey", type=int)
    return db.session.get(Survey, sid) if sid else None


def _private(data):
    response = jsonify(data)
    response.headers["Cache-Control"] = "private, no-store"  # rights change; the page keeps it for its own view only
    return response


@bp.route("/index")
@login_required
def index():
    """What the dialog searches when it first opens on a page (E6): the functions this person may use, with the tabs,
    blocks and elements of the open survey, "Häufig gewählt" and the person's surveys."""
    entries = find.functions(current_user, _survey())
    keys, start = find.top(current_user, entries)
    return _private({"entries": entries + find.surveys(current_user), "top": keys, "start": start})


@bp.route("/questions")
@login_required
def questions():
    """The questions of the open survey, fetched once the dialog opens on one of its pages; [] without the right."""
    return _private({"entries": find.questions(current_user, _survey())})


@bp.route("/targets")
@login_required
def targets():
    """The second step of a function picked outside a survey (?key=<function>): the person's surveys it can open in,
    each with its address there. The key names a function, never anything a person wrote."""
    return _private({"entries": find.targets(current_user, request.args.get("key", ""))})


@bp.route("/constructs")
@login_required
def construct_list():
    """The constructs of the Konstrukte page this person may see, fetched once the dialog first opens."""
    return _private({"entries": find.construct_entries(current_user)})


@bp.route("/pick", methods=["POST"])
@login_required
def pick():
    """Counts a picked function for the person's organisation (E10): the key in the form, never in the address. A
    survey, a question or an unknown key is refused and never stored."""
    if not find.pick(current_user, request.form.get("key", "")):
        abort(400)
    db.session.commit()
    return "", 204
