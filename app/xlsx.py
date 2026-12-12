"""A small Excel writer (.xlsx, Office Open XML SpreadsheetML) without an outside package: sheets of text and numbers
with a bold header row that stays in place, column widths, line breaks in long cells and a filter on the header.
A sheet may also be a page to read (results_tables.build_xlsx, "Übersicht"): a fifth entry of options switches the
fixed header and the filter off, gives rows a style of their own and makes cells jump to another sheet.

Text goes in as inline strings, never as a formula, so a cell starting with "=" stays text in Excel and LibreOffice.
First use: the category system of an analysis (app/transcript_coding/export.py, categories_xlsx).

A sheet may also be a form to fill in (translation_files.export_xlsx): options give columns a style of their own
(KEY: grey, EDIT: the one column left open), hide columns and protect the sheet without a password, so that only the
cells of the style EDIT can be typed into. `read_sheet` reads the first sheet of such a file back: its text and
numbers, never a formula (a cell with one is named, not computed), with limits for the size of the file and its
parts, and without a DTD, entities or the network."""
import io
import math
import re
import zipfile
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape

from app import zip_limits

CELL_MAX = 32767  # the most characters Excel keeps in one cell
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")  # not allowed in XML 1.0

_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\
<Default Extension="xml" ContentType="application/xml"/>\
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>\
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>\
{sheets}</Types>"""
_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>\
</Relationships>"""
# 0: plain, 1: header (bold, wrapped, grey fill), 2: wrapped and at the top of the cell, 3: title (bold, larger),
# 4: a link to another sheet (blue), 5: a key (grey fill, grey letters, locked), 6: a cell to type into (wrapped,
# light yellow, not locked under the sheet's protection)
PLAIN, HEADER, WRAPPED, TITLE, LINK, KEY, EDIT = range(7)
_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">\
<fonts count="5"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>\
<font><b/><sz val="16"/><name val="Calibri"/></font><font><sz val="11"/><color rgb="FF0563C1"/><name val="Calibri"/></font>\
<font><sz val="9"/><color rgb="FF6B6B66"/><name val="Calibri"/></font></fonts>\
<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>\
<fill><patternFill patternType="solid"><fgColor rgb="FFEDEBE6"/><bgColor indexed="64"/></patternFill></fill>\
<fill><patternFill patternType="solid"><fgColor rgb="FFF4F4F1"/><bgColor indexed="64"/></patternFill></fill>\
<fill><patternFill patternType="solid"><fgColor rgb="FFFFFDF0"/><bgColor indexed="64"/></patternFill></fill></fills>\
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>\
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>\
<cellXfs count="7"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>\
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>\
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>\
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top"/></xf>\
<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top"/></xf>\
<xf numFmtId="0" fontId="4" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="top"/></xf>\
<xf numFmtId="0" fontId="0" fillId="4" borderId="0" xfId="0" applyFill="1" applyAlignment="1" applyProtection="1">\
<alignment vertical="top" wrapText="1"/><protection locked="0"/></xf></cellXfs>\
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>\
</styleSheet>"""


def column(n: int) -> str:
    """The letters of the n-th column (0: A, 26: AA). A negative n has no column: ValueError (before, -2 and below
    never left the loop)."""
    if n < 0:
        raise ValueError(f"no column {n}: columns count from 0")
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _cell(ref: str, value: Any, style: int) -> str:
    if value is None or value == "":
        return f'<c r="{ref}" s="{style}"/>' if style else ""
    if isinstance(value, bool):
        value = str(value)
    if isinstance(value, float) and not math.isfinite(value):  # NaN and infinity are no number in OOXML: empty
        return f'<c r="{ref}" s="{style}"/>' if style else ""
    if isinstance(value, (int, float)):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    text = escape(_BAD.sub("", str(value))[:CELL_MAX])
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet(header: Sequence[Any], rows: Iterable[Sequence[Any]], widths: Iterable[Any],
           options: Mapping[str, Any] | None = None) -> str:
    """options: {"page": True} for a page to read (no fixed header row, no filter, the first row styled as the
    others), "styles": {row number from 1: style}, "links": {cell as "A7": name of the sheet it jumps to},
    "merge": ["A3:C3", ...] for cells laid over several columns and "heights": {row number: points} (Excel does not
    fit the height of a row to a merged cell by itself). A form to fill in: "columns": {column from 0: style} for the
    cells below the header (an empty cell of the style EDIT is written too, so that it stays open), "hidden": the
    columns from 0 to hide, "protect": True for a sheet protection without a password (only cells of the style EDIT
    can be changed; filtering, sorting and widths stay allowed)."""
    rows = list(rows)
    options = options or {}
    page, styles, links = bool(options.get("page")), options.get("styles") or {}, options.get("links") or {}
    merge, heights = options.get("merge") or [], options.get("heights") or {}
    columns, hidden = options.get("columns") or {}, set(options.get("hidden") or ())
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"' + (' hidden="1"' if i in hidden else "")
                   + "/>" for i, w in enumerate(widths))
    view = ('<sheetView workbookViewId="0"/>' if page else
            '<sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView>')
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           f'<sheetViews>{view}</sheetViews><sheetFormatPr defaultRowHeight="15"/>']
    if cols:
        out.append(f"<cols>{cols}</cols>")
    out.append("<sheetData>")
    for r, row in enumerate([header] + rows, 1):
        style = styles.get(r, WRAPPED if page or r > 1 else HEADER)
        cells = "".join(_cell(f"{column(i)}{r}", v, LINK if f"{column(i)}{r}" in links
                              else columns.get(i, style) if r > 1 else style)
                        for i, v in enumerate(row))
        height = f' ht="{heights[r]}" customHeight="1"' if r in heights else ""
        out.append(f'<row r="{r}"{height}>{cells}</row>')
    out.append("</sheetData>")
    if options.get("protect"):  # without a password: a guard against slips, not a lock
        out.append('<sheetProtection sheet="1" objects="1" scenarios="1" formatColumns="0" formatRows="0" '
                   'sort="0" autoFilter="0"/>')
    if header and not page:
        out.append(f'<autoFilter ref="A1:{column(len(header) - 1)}{len(rows) + 1}"/>')
    if merge:
        out.append(f'<mergeCells count="{len(merge)}">' + "".join(f'<mergeCell ref="{m}"/>' for m in merge)
                   + "</mergeCells>")
    if links:  # a jump inside the file: no relationship, no address outside
        out.append("<hyperlinks>" + "".join(
            '<hyperlink ref="{}" location="{}"/>'.format(
                ref, escape("'" + name.replace("'", "''") + "'!A1", {'"': "&quot;"}))
            for ref, name in links.items()) + "</hyperlinks>")
    out.append("</worksheet>")
    return "".join(out)


def workbook(sheets: Sequence[Sequence[Any]]) -> bytes:
    """The bytes of an .xlsx file. `sheets`: [(name, header, rows, widths)] or with options as a fifth entry
    (_sheet), widths in characters."""
    names: list[str] = []
    for name, *_rest in sheets:  # at most 31 characters, none of []:*?/\ , unique
        clean = re.sub(r"[\[\]:*?/\\]", " ", _BAD.sub("", name)).strip()[:31] or "Sheet"  # no control characters
        while clean in names:
            clean = clean[:28] + f" {len(names) + 1}"
        names.append(clean)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _TYPES.format(sheets="".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1))))
        z.writestr("_rels/.rels", _ROOT_RELS)
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                             for i, n in enumerate(names, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                             f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                   'relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _STYLES)
        for i, (_name, header, rows, widths, *options) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet(header, rows, widths, options[0] if options else None))
    return buf.getvalue()


# ---- reading a sheet back ----------------------------------------------------------------------------------------

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_REF = re.compile(r"([A-Z]{1,3})(\d+)$")
MAX_PARTS = 200  # entries of the ZIP; a workbook of one sheet has about a dozen


class ReadError(ValueError):
    """The file cannot be read as a table. `code` says why: "zip" (no .xlsx), "size" (larger than allowed when
    unpacked), "rows" (more rows than allowed), "xml" (a part is no plain XML: a DTD, entities, broken markup),
    "sheet" (no sheet)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class Sheet:
    """The first sheet of a workbook: rows of cells as text (an empty cell is ""), from row 1; `formulas` the
    (row, column) from 0 of the cells that hold a formula (their text is left empty, never computed)."""
    rows: list[list[str]] = field(default_factory=list)
    formulas: set[tuple[int, int]] = field(default_factory=set)


def _xml(raw: bytes) -> Any:
    """A part as an element tree: no DTD, no entities, nothing loaded from the network, no huge trees."""
    from lxml import etree

    head = raw[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in raw.upper():
        raise ReadError("xml")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
                             remove_pis=True, remove_comments=True)
    try:
        root = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as e:
        raise ReadError("xml") from e
    if root.getroottree().docinfo.doctype:
        raise ReadError("xml")
    return root


class _Parts:
    """The parts of the ZIP, each read at most up to what is left of `budget` bytes unpacked (the sizes the
    directory names may lie)."""

    def __init__(self, z: zipfile.ZipFile, budget: int) -> None:
        self.z, self.left = z, budget
        self.names = set(z.namelist())

    def read(self, name: str) -> bytes | None:
        if name not in self.names:
            return None
        with self.z.open(name) as f:
            data = f.read(self.left + 1)
        if len(data) > self.left:
            raise ReadError("size")
        self.left -= len(data)
        return data


def _target(base: str, target: str) -> str:
    """The path in the ZIP of a relationship's target, relative to the folder of `base` or absolute."""
    if target.startswith("/"):
        return target[1:]
    folder = base.rsplit("/", 1)[0] if "/" in base else ""
    parts: list[str] = []
    for p in (folder + "/" + target).split("/"):
        if p == "..":
            if parts:
                parts.pop()
        elif p and p != ".":
            parts.append(p)
    return "/".join(parts)


def _text(el: Any) -> str:
    """The text of a shared or inline string: its t, or the t of its runs (never the phonetic hints rPh)."""
    out = []
    for child in el:
        if child.tag == _MAIN + "t":
            out.append(child.text or "")
        elif child.tag == _MAIN + "r":
            out.extend(t.text or "" for t in child.iter(_MAIN + "t"))
    return "".join(out)


def _first_sheet(parts: _Parts) -> tuple[str, str | None]:
    """The paths of the first sheet and of the shared strings, read from the workbook and its relationships."""
    book = parts.read("xl/workbook.xml")
    rels = parts.read("xl/_rels/workbook.xml.rels")
    if book is None or rels is None:
        raise ReadError("zip")
    sheets = _xml(book).find(_MAIN + "sheets")
    first = sheets[0].get(_REL + "id") if sheets is not None and len(sheets) else None
    targets = {r.get("Id"): (r.get("Type") or "", r.get("Target") or "") for r in _xml(rels).iter(_PKG + "Relationship")}
    if first not in targets:
        raise ReadError("sheet")
    shared = next((_target("xl/workbook.xml", t) for kind, t in targets.values() if kind.endswith("/sharedStrings")),
                  None)
    return _target("xl/workbook.xml", targets[first][1]), shared


def _column_of(ref: str | None, fallback: int) -> int:
    m = _REF.match(ref or "")
    if not m:
        return fallback
    n = 0
    for ch in m.group(1):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _value(c: Any, shared: list[str]) -> str:
    kind = c.get("t")
    if kind == "inlineStr":
        inline = c.find(_MAIN + "is")
        return _text(inline) if inline is not None else ""
    v = c.find(_MAIN + "v")
    raw = (v.text or "") if v is not None else ""
    if kind == "s":
        index = _number(raw) if raw else None
        return shared[index] if index is not None and index < len(shared) else ""
    return raw


def _number(raw: str) -> int:
    """A row number or an index into the shared strings: ASCII digits only ("²".isdigit() is true, int("²")
    fails), else ReadError."""
    if not (raw.isascii() and raw.isdigit() and len(raw) <= 9):
        raise ReadError("xml")
    return int(raw)


def read_sheet(data: bytes, max_unpacked: int, max_rows: int) -> Sheet:
    """The first sheet of an .xlsx file as text (Sheet). ReadError when it is no such file or larger than the limits:
    `max_unpacked` bytes of all parts read together, `max_rows` rows."""
    if zip_limits.directory(data) is None or zip_limits.too_many(data, MAX_PARTS):
        raise ReadError("zip")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError) as e:
        raise ReadError("zip") from e
    with z:
        parts = _Parts(z, max_unpacked)
        try:
            sheet_path, shared_path = _first_sheet(parts)
            shared_raw = parts.read(shared_path) if shared_path else None
            raw = parts.read(sheet_path)
        except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, zlib.error) as e:  # broken or encrypted
            raise ReadError("zip") from e
    if raw is None:
        raise ReadError("sheet")
    shared = [_text(si) for si in _xml(shared_raw).iter(_MAIN + "si")] if shared_raw else []
    out = Sheet()
    data_el = _xml(raw).find(_MAIN + "sheetData")
    for n, row in enumerate(data_el if data_el is not None else []):
        if row.tag != _MAIN + "row":
            continue
        r = _number(row.get("r")) - 1 if row.get("r") is not None else n
        if r < 0:  # row 0 does not exist: it would land on the last row read
            raise ReadError("xml")
        if r >= max_rows:
            raise ReadError("rows")
        while len(out.rows) <= r:
            out.rows.append([])
        cells = out.rows[r]
        for i, c in enumerate(row.iter(_MAIN + "c")):
            col = _column_of(c.get("r"), i)
            if col > 100:  # far beyond any column the form has
                continue
            while len(cells) <= col:
                cells.append("")
            if c.find(_MAIN + "f") is not None:
                out.formulas.add((r, col))
                continue
            cells[col] = _value(c, shared)
    return out
