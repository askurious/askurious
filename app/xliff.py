"""XLIFF 1.2 (OASIS, urn:oasis:names:tc:xliff:document:1.2), the exchange format of translation programs: write one
file of translation units and read it back (translation_files, concept uebersetzung-extern-konzept.md, E1 and E8).

A text goes into <source> and <target> with what a translation program must keep marked as inline codes, the marks
themselves inside as their native code: placeholders {{…}} as <ph>, paired formatting (**, *, `, ~, ^, a link
[…](…), an HTML tag and its end) as <bpt> and <ept> with the same id, a mark without its pair as <ph>. Reading takes
the text of a <target> with the native code of its inline codes, so the marks come back as they were written.

Reading knows no DTD, no entities and no network, limits the units, and refuses what is no XLIFF 1.2."""
import re
from dataclasses import dataclass
from typing import Any

from lxml import etree

NS = "urn:oasis:names:tc:xliff:document:1.2"
_X = "{" + NS + "}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_CODES = re.compile(r"(?P<ph>\{\{[^{}]*\}\})|(?P<link>\[(?=[^\]\[]*\]\([^)\s]*\)))|(?P<linkend>\]\([^)\s]*\))"
                    r"|(?P<pair>\*\*|(?<!\*)\*(?!\*)|`|~|\^)|(?P<open><(?!/)[a-zA-Z][^<>]*>)|(?P<close></[a-zA-Z]+>)")


class ReadError(ValueError):
    """The file is no XLIFF 1.2 this reader takes; `code`: "xml" (no plain XML: a DTD, entities, broken markup),
    "xliff" (no XLIFF 1.2), "units" (more units than allowed)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Unit:
    """A translation unit: its id, the source and target as text (marks restored), the state of the target and
    notes as (from, text)."""
    id: str
    source: str
    target: str = ""
    state: str = ""
    notes: tuple = ()


def _sub(parent: Any, tag: str, text: str = "", **attrs: str) -> Any:
    el = etree.SubElement(parent, _X + tag, {k: v for k, v in attrs.items() if v})
    if text:
        el.text = text
    return el


def inline(parent: Any, text: str) -> None:
    """`text` into the element `parent` as text with <ph>, <bpt> and <ept>. A <bpt> that finds no end becomes a
    <ph>, so the codes stay balanced as XLIFF 1.2 wants."""
    last, opened, tags = None, {}, []

    def put(s: str) -> None:
        if not s:
            return
        if last is None:
            parent.text = (parent.text or "") + s
        else:
            last.tail = (last.tail or "") + s

    pos = 0
    for number, m in enumerate(_CODES.finditer(text), start=1):
        put(text[pos:m.start()])
        pos = m.end()
        kind, code = m.lastgroup, m.group(0)
        key = code if kind == "pair" else kind
        if kind == "pair" and key in opened:
            el = _sub(parent, "ept", code, id=opened.pop(key).get("id"))
        elif kind == "linkend" and "link" in opened:
            el = _sub(parent, "ept", code, id=opened.pop("link").get("id"))
        elif kind == "close" and tags:
            el = _sub(parent, "ept", code, id=tags.pop().get("id"))
        elif kind in ("pair", "link"):
            if key in opened:  # a second "[" before the first link ended: the first is a single mark
                opened.pop(key).tag = _X + "ph"
            el = opened[key] = _sub(parent, "bpt", code, id=str(number))
        elif kind == "open":
            el = _sub(parent, "bpt", code, id=str(number))
            tags.append(el)
        else:
            el = _sub(parent, "ph", code, id=str(number))
        last = el
    put(text[pos:])
    for el in list(opened.values()) + tags:  # never closed: a single mark
        el.tag = _X + "ph"


# not allowed in XML 1.0 (as xlsx._BAD): lxml refuses such a text, a translation program a file with it
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(text: str) -> str:
    """`text` without the characters XML 1.0 does not allow."""
    return _BAD.sub("", text or "")


def write(original: str, source_language: str, target_language: str, header_note: str, units: list[Unit]) -> bytes:
    """The bytes of an XLIFF 1.2 file with one <file> named `original`. Line breaks stand only between the elements
    around the units, never inside a unit: a text of marks alone ("**{{name}}**") would otherwise get breaks and
    indentation between its inline codes, which reading gives back as a changed translation."""
    root = etree.Element(_X + "xliff", nsmap={None: NS}, version="1.2")
    f = _sub(root, "file", original=clean(original), datatype="plaintext",
             **{"source-language": source_language, "target-language": target_language})
    header = _sub(f, "header")
    _sub(header, "note", clean(header_note))
    body = _sub(f, "body")
    for u in units:
        tu = _sub(body, "trans-unit", id=clean(u.id))
        tu.set(XML_SPACE, "preserve")
        inline(_sub(tu, "source"), clean(u.source))
        if u.target:
            inline(_sub(tu, "target", state=u.state), clean(u.target))
        for who, note in u.notes:
            if clean(note):
                _sub(tu, "note", clean(note), **{"from": clean(who)})
        tu.tail = "\n"
    root.text = f.tail = f.text = header.tail = body.text = "\n"
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8") + b"\n"


def _parse(data: bytes) -> Any:
    if b"<!DOCTYPE" in data[:4096].upper() or b"<!ENTITY" in data.upper():
        raise ReadError("xml")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
                             remove_pis=True, remove_comments=True)
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise ReadError("xml") from e
    if root.getroottree().docinfo.doctype:
        raise ReadError("xml")
    return root


def text_of(el: Any) -> str:
    """The text of a <source> or <target>: its text with the native code inside its inline codes."""
    return "".join(el.itertext()) if el is not None else ""


def read(data: bytes, max_units: int) -> tuple[dict[str, str], list[Unit]]:
    """({"original", "source-language", "target-language"} of the first <file>, its units). ReadError otherwise."""
    root = _parse(data)
    if root.tag != _X + "xliff" or root.get("version") != "1.2":
        raise ReadError("xliff")
    f = root.find(_X + "file")
    if f is None:
        raise ReadError("xliff")
    units = []
    for n, tu in enumerate(f.iter(_X + "trans-unit")):
        if n >= max_units:
            raise ReadError("units")
        target = tu.find(_X + "target")
        units.append(Unit(tu.get("id") or "", text_of(tu.find(_X + "source")), text_of(target),
                          (target.get("state") or "") if target is not None else ""))
    return {k: f.get(k) or "" for k in ("original", "source-language", "target-language")}, units
