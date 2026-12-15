"""XML of a stranger, read without surprises.

The questionnaire files of LimeSurvey and SoSci Survey are XML. Before ElementTree builds a tree, expat reads the
file once on its own: a declaration of an entity (the "billion laughs" and every external entity) or a document type
with an internal subset refuses the file, and the elements are counted, so that a small file cannot become a huge
tree. A plain document type that names its DTD (SoSci Survey writes `<!DOCTYPE surveyProject SYSTEM
"doctype.survey.dtd">`) is allowed: expat never loads it, and neither does ElementTree.
"""
import xml.etree.ElementTree as ET
from xml.parsers import expat

from app.lang import de_en

MAX_NODES = 1_000_000  # elements of one file: a large project has some ten thousand


class Unsafe(ValueError):
    """The XML cannot be read safely or at all; the message is for the researcher."""


def _scan(text: str, max_nodes: int) -> None:
    """Read the file once with expat: refuse entities and internal document type subsets, count the elements."""
    scanner = expat.ParserCreate()
    scanner.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    count = [0]

    def doctype(name: str, sysid: str | None, pubid: str | None, internal: int) -> None:
        if internal:
            raise Unsafe(de_en("Die Datei enthält eigene XML-Deklarationen (DTD) und wird deshalb nicht gelesen.",
                               "The file holds XML declarations of its own (DTD) and is therefore not read."))

    def entity(*args: object) -> int:
        raise Unsafe(de_en("Die Datei enthält XML-Entitäten und wird deshalb nicht gelesen.",
                           "The file holds XML entities and is therefore not read."))

    def start(name: str, attrs: object) -> None:
        count[0] += 1
        if count[0] > max_nodes:
            raise Unsafe(de_en("Die Datei enthält mehr Einträge, als ein Fragebogen haben kann.",
                               "The file holds more entries than a questionnaire can have."))

    scanner.StartDoctypeDeclHandler = doctype
    scanner.EntityDeclHandler = entity
    scanner.UnparsedEntityDeclHandler = entity
    scanner.ExternalEntityRefHandler = entity
    scanner.StartElementHandler = start
    try:
        scanner.Parse(text, True)
    except expat.ExpatError:
        raise Unsafe(de_en("Die Datei ist keine lesbare XML-Datei.", "The file is not a readable XML file.")) from None


def parse(raw: bytes | str, max_nodes: int = MAX_NODES) -> ET.Element:
    """The root element of the XML in `raw`; Unsafe if it declares entities or cannot be read."""
    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Unsafe(de_en("Die Datei ist nicht in UTF-8 geschrieben.", "The file is not written in UTF-8.")) from None
    else:
        text = raw
    text = text.lstrip()
    if text.startswith("<?xml"):  # the declaration names an encoding; the text is decoded already
        end = text.find("?>")
        text = text[end + 2:] if end > 0 else text
    _scan(text, max_nodes)
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        raise Unsafe(de_en("Die Datei ist keine lesbare XML-Datei.", "The file is not a readable XML file.")) from None
