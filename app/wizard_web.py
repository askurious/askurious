"""The request's side of the wizard: where a new survey starts from and the way back from an import."""
from flask import request, url_for

from app import wizard
from app.lang import english


def start_of():
    """The card chosen in the address (?start=), "leer" without one."""
    return request.args.get("start") if request.args.get("start") in wizard.STARTS else "leer"


def _import_origin():
    """The page the upload came from, for the preview: its key, the address to go back to and its name."""
    origin = request.args.get("origin") if request.args.get("origin") in wizard.IMPORT_ORIGINS else ""
    endpoint, label = wizard.IMPORT_ORIGINS.get(origin, ("wizard.new", "Neue Befragung"))
    if english():
        label = wizard.IMPORT_ORIGINS_EN[origin]
    back = url_for(endpoint, start="datei")  # the card "Aus einer Datei" of the page
    return {"origin": origin, "back": back + "#import", "back_label": label}


def _import_back():
    return _import_origin()["back"]
