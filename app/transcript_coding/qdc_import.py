"""A category system read from a REFI-QDA codebook (.qdc), as MAXQDA, ATLAS.ti, NVivo, QDA Miner and Askurious itself
write it (app/transcript_coding/export.py, build_qdc): the start of a new analysis, for texts of an earlier project
coded elsewhere (concept textauswertung-konzept.md, "Vorhandene Texte auswerten", Ralf 2026-12-16).

The codes of the first level become main categories, the codes below them subcategories, as deep as MAX_DEPTH allows;
a code further down hangs on the deepest level allowed, so nothing is lost. Name, colour, description (as the
definition) and GUID are kept: the same codebook read again names the same categories the same way. The file is read
with app/survey_import/safe_xml.py (no entities, no internal DTD, a limit of elements); nothing of it is stored."""
import re
import uuid
from xml.etree import ElementTree as ET

from app import qdc
from app.lang import de_en
from app.models import CodingCategory
from app.survey_import import safe_xml
from app.transcript_coding import base as transcript_coding

NS = "urn:QDA-XML:codebook:1.0"
MAX_BYTES = 5 * 1024 * 1024
MAX_CODES = 3000  # categories of one file: a large category system has a few hundred
COLOUR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class Refused(ValueError):
    """The file is no codebook that can be read; the message is for the researcher."""


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child(element, name):
    return next((c for c in element if _local(c.tag) == name), None)


def _guid(value):
    try:
        return str(uuid.UUID(str(value or ""))).upper()
    except ValueError:
        return None


def _code(element, level):
    """One <Code> as {"name", "colour", "definition", "guid", "level", "below"}."""
    description = _child(element, "Description")
    colour = element.get("color") or ""
    return {"name": " ".join((element.get("name") or "").split())[:transcript_coding.NAME_MAX],
            "colour": colour if COLOUR.match(colour) else "",
            "definition": (description.text or "").replace("\r\n", "\n").strip()[:transcript_coding.TEXT_MAX]
            if description is not None else "",
            "guid": _guid(element.get("guid")), "level": level,
            "below": [_code(c, level + 1) for c in element if _local(c.tag) == "Code"]}


def read(raw):
    """The codes of the codebook in `raw` as a tree (list of _code dicts); Refused if it cannot be read."""
    if not raw:
        raise Refused(de_en("Bitte eine Datei mit dem Kategoriensystem (.qdc) wählen.",
                            "Please choose a file with the category system (.qdc)."))
    if len(raw or b"") > MAX_BYTES:
        raise Refused(de_en("Die Datei ist größer als 5 MB.", "The file is larger than 5 MB."))
    try:
        root = safe_xml.parse(raw, max_nodes=4 * MAX_CODES)
    except safe_xml.Unsafe as e:
        raise Refused(str(e)) from None
    if _local(root.tag) not in ("CodeBook", "Project"):
        raise Refused(de_en("Die Datei ist kein REFI-QDA-Kategoriensystem (.qdc).",
                            "The file is not a REFI-QDA category system (.qdc)."))
    holder = _child(root, "Codes") if _local(root.tag) == "CodeBook" else _child(_child(root, "CodeBook") or ET.Element("x"), "Codes")
    codes = [_code(c, 1) for c in holder if _local(c.tag) == "Code"] if holder is not None else []
    if not codes:
        raise Refused(de_en("Die Datei enthält keine Kategorien.", "The file holds no categories."))
    if count(codes) > MAX_CODES:
        raise Refused(de_en("Die Datei enthält mehr als {n} Kategorien.", "The file holds more than {n} categories.",
                            n=MAX_CODES))
    return codes


def count(codes):
    return sum(1 + count(c["below"]) for c in codes)


def add(project, codes, who):
    """The tree `codes` (read) as categories of `project`; a GUID the analysis has already gets a new one. Returns
    the number of categories added. The caller commits."""
    taken = {c.guid for c in transcript_coding.live(project)}
    added = [0]

    def put(code, parent, n):
        guid = code["guid"] if code["guid"] and code["guid"] not in taken else transcript_coding.new_guid()
        taken.add(guid)
        level = 1 if parent is None else min(code["level"], transcript_coding.MAX_DEPTH)
        colour = code["colour"] or (qdc.COLOURS[n % len(qdc.COLOURS)] if parent is None else "")
        cat = transcript_coding.add_category(
            project, who, CodingCategory.MAIN if parent is None else CodingCategory.SUB, code["name"] or de_en("Ohne Namen", "Unnamed"),
            code["definition"], parent=parent, guid=guid, colour=colour)
        added[0] += 1
        here = cat if level < transcript_coding.MAX_DEPTH else parent  # deeper than allowed: beside it, on the last level
        for below in code["below"]:
            put(below, here if here is not None else cat, n)

    for n, code in enumerate(codes):
        put(code, None, n)
    return added[0]


def create_from(survey, name, question, raw, user):
    """A new analysis whose category system comes from the codebook `raw`. Returns (project, problem). The caller
    commits."""
    try:
        codes = read(raw)
    except Refused as e:
        return None, str(e)
    project, problem = transcript_coding.create_project(survey, name, question, start="empty", by=user)
    if problem:
        return None, problem
    add(project, codes, transcript_coding.team_actor(user))
    return project, None
