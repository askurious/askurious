"""A small writer for Stata data files (.dta, format 118, Stata 14 and later), without dependencies.

Follows the published description of the format ("dta file format", release 118; own implementation, the format
only): an XML-like frame of tags with binary content, little-endian ("LSF"), a map of the offsets of its parts, the
names, types, formats and labels of the variables, the observations, long strings (strL) as GSO blocks behind them
and the value labels. Texts are UTF-8.

Variables are dicts: name (already valid, stata_names), label, kind ("num" | "str"), for "num" optionally format
(a display format such as "%td"), value_labels {integer: text} and missing {code: letter} (codes that become the
extended missing values .a … .z; their labels go into the value labels under that letter). Values per row: numbers
(None = "."), for "str" texts (None = ""). What becomes what:
  numbers           double; a code of `missing` becomes its extended missing value .a, .b, …
  texts             str1 … str2045 (bytes), longer ones strL
  value labels      one label set per variable, named like it; only integer codes (Stata labels no fractions)
  notes             dataset notes (`notes` in Stata), e.g. which variables were renamed
"""
import re
import struct
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

RELEASE = b"118"
MAX_STR = 2045  # longest fixed-width string (bytes); longer texts become strL
STRL, DOUBLE = 32768, 65526
MAX_NAME, MAX_LABEL = 32, 80  # characters of a variable name and of a variable or data label
NAME_BYTES, FORMAT_BYTES, LABEL_BYTES = 129, 57, 321
MAX_VALUE_LABEL = 32000  # bytes of the text of one value label
MISSING = struct.pack("<Q", 0x7FE0000000000000)  # "."
LETTERS = "abcdefghijklmnopqrstuvwxyz"
LONG_MISSING = 2147483621  # "." as a long: the value under which a value label names an extended missing value
EPOCH = date(1960, 1, 1)
RESERVED = {"_all", "_b", "byte", "_coef", "_cons", "double", "float", "if", "in", "int", "long", "_n", "_N", "_pi",
            "_pred", "_rc", "_skip", "strL", "using", "with"}
Var = Mapping[str, Any]


def extended_missing(n: int) -> bytes:
    """The double of the extended missing value .a (n = 0) … .z (n = 25)."""
    return struct.pack("<Q", 0x7FE0000000000000 + (n + 1) * 0x10000000000)


def stata_names(names: Sequence[str]) -> dict[str, str]:
    """{column: Stata name}: letters, digits and "_" only, not starting with a digit, at most 32 characters, no
    reserved word, unique (a number appended where two become alike)."""
    out: dict[str, str] = {}
    taken: set[str] = set()
    for name in names:
        clean = re.sub(r"[^A-Za-z0-9_]", "_", name) or "v"
        if clean[0].isdigit():
            clean = "v" + clean
        if clean in RESERVED or re.fullmatch(r"str\d+", clean):
            clean = "v_" + clean
        clean = clean[:MAX_NAME]
        candidate, n = clean, 1
        while candidate in taken:
            n += 1
            candidate = f"{clean[:MAX_NAME - len(str(n)) - 1]}_{n}"
        taken.add(candidate)
        out[name] = candidate
    return out


def cut(text: Any, most: int = MAX_LABEL) -> str:
    """A text of at most `most` characters, "…" at its end where it was cut."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= most else text[:most - 1] + "…"


def date_value(kind: str | None, text: Any) -> float | None:
    """A date or time written as ISO text as Stata keeps it: days since 1 January 1960 (%td), months since January
    1960 (%tm), milliseconds since 1960 (%tc) or since midnight for a time of day (%tcHH:MM). None if it is none."""
    try:
        s = str(text)
        if kind == "time":
            hours, minutes = s.split(":")[:2]
            return (int(hours) * 3600 + int(minutes) * 60) * 1000.0
        if kind == "month":
            year, month = s.split("-")[:2]
            return (int(year) - 1960) * 12 + int(month) - 1.0
        if kind == "datetime":
            return (datetime.fromisoformat(s) - datetime(1960, 1, 1)).total_seconds() * 1000
        if kind == "date":
            return float((date.fromisoformat(s[:10]) - EPOCH).days)
    except (ValueError, TypeError):
        return None
    return None


DATE_FORMATS = {"date": "%td", "month": "%tm", "datetime": "%tc", "time": "%tcHH:MM"}


def _fixed(text: str, size: int) -> bytes:
    """UTF-8, cut at a character border so that it fits with its terminating zero, padded with zeros."""
    data = text.encode("utf-8")
    while len(data) > size - 1:
        text = text[:-1]
        data = text.encode("utf-8")
    return data.ljust(size, b"\0")


def _tag(name: str, content: bytes) -> bytes:
    return f"<{name}>".encode() + content + f"</{name}>".encode()


def _text_bytes(v: Any) -> bytes:
    return b"" if v is None else str(v).replace("\0", "").encode("utf-8")


def _number(v: Any, missing: Mapping[float, int]) -> bytes:
    if v in (None, ""):
        return MISSING
    number = float(v)
    if number in missing:
        return extended_missing(missing[number])
    return struct.pack("<d", number)


def _types(variables: Sequence[Var], rows: Sequence[Sequence[Any]]) -> list[int]:
    types = []
    for k, var in enumerate(variables):
        if var["kind"] != "str":
            types.append(DOUBLE)
            continue
        longest = max([len(_text_bytes(r[k])) for r in rows] + [1])
        types.append(longest if longest <= MAX_STR else STRL)
    return types


def _format(var: Var, typ: int) -> str:
    if var.get("format"):
        return str(var["format"])
    if var["kind"] == "str":
        return f"%{min(typ, MAX_STR)}s" if typ != STRL else "%9s"
    return "%10.0g"


def _label_table(var: Var) -> bytes | None:
    """The value label set of a variable: its integer codes and its extended missing values."""
    entries: list[tuple[int, str]] = []
    for value, text in (var.get("value_labels") or {}).items():
        number = float(value)
        if number.is_integer() and -2147483647 <= number <= 2147483620 and number not in (var.get("missing") or {}):
            entries.append((int(number), str(text)))
    for code, n in (var.get("missing") or {}).items():
        text = (var.get("value_labels") or {}).get(code)
        entries.append((LONG_MISSING + 1 + n, f"{text} [{_code(code)}]" if text else f"[{_code(code)}]"))
    if not entries:
        return None
    entries.sort()
    texts, offsets, offset = b"", [], 0
    for _, text in entries:
        data = _fixed(text, MAX_VALUE_LABEL)
        data = data[:data.index(b"\0") + 1]
        offsets.append(offset)
        texts += data
        offset += len(data)
    n = len(entries)
    table = struct.pack("<ii", n, len(texts)) + struct.pack(f"<{n}i", *offsets) \
        + struct.pack(f"<{n}i", *[v for v, _ in entries]) + texts
    return struct.pack("<i", len(table)) + _fixed(var["name"], NAME_BYTES) + b"\0\0\0" + table


def _code(code: float) -> str:
    return str(int(code)) if float(code).is_integer() else str(code)


def _notes(notes: Sequence[str]) -> bytes:
    """Dataset notes as Stata keeps them: characteristic _dta[note0] = their count, _dta[note1] … the notes."""
    if not notes:
        return b""
    out = b""
    for name, text in [("note0", str(len(notes)))] + [(f"note{n}", t) for n, t in enumerate(notes, start=1)]:
        body = _fixed("_dta", NAME_BYTES) + _fixed(name, NAME_BYTES) + text.encode("utf-8") + b"\0"
        out += _tag("ch", struct.pack("<I", len(body)) + body)
    return out


def write(variables: Sequence[Var], rows: Sequence[Sequence[Any]], label: str = "", notes: Sequence[str] = (),
          stamp: datetime | None = None) -> bytes:
    """The .dta file (format 118) of these variables and rows; see the module's text."""
    k, n = len(variables), len(rows)
    types = _types(variables, rows)
    stamp = stamp or datetime.now()
    when = f"{stamp.day:02d} {stamp.strftime('%b')} {stamp.year} {stamp.hour:02d}:{stamp.minute:02d}".encode()
    title = _fixed(cut(label), 4 * MAX_LABEL + 1).rstrip(b"\0")
    header = _tag("header", _tag("release", RELEASE) + _tag("byteorder", b"LSF") + _tag("K", struct.pack("<H", k))
                  + _tag("N", struct.pack("<Q", n)) + _tag("label", struct.pack("<H", len(title)) + title)
                  + _tag("timestamp", struct.pack("<B", len(when)) + when))
    parts = [
        ("variable_types", b"".join(struct.pack("<H", t) for t in types)),
        ("varnames", b"".join(_fixed(v["name"], NAME_BYTES) for v in variables)),
        ("sortlist", b"\0\0" * (k + 1)),
        ("formats", b"".join(_fixed(_format(v, t), FORMAT_BYTES) for v, t in zip(variables, types, strict=True))),
        ("value_label_names", b"".join(_fixed(v["name"] if _label_table(v) else "", NAME_BYTES) for v in variables)),
        ("variable_labels", b"".join(_fixed(cut(v.get("label")), LABEL_BYTES) for v in variables)),
        ("characteristics", _notes(notes)),
    ]
    missing = [{float(c): m for c, m in (v.get("missing") or {}).items()} for v in variables]
    data, strls = bytearray(), bytearray()
    for o, row in enumerate(rows, start=1):
        for j, typ in enumerate(types):
            value = row[j]
            if typ == DOUBLE:
                data += _number(value, missing[j])
            elif typ == STRL:
                text = _text_bytes(value)
                if not text:
                    data += b"\0" * 8
                    continue
                data += struct.pack("<Q", (j + 1) + (o << 16))
                strls += b"GSO" + struct.pack("<IQBI", j + 1, o, 130, len(text) + 1) + text + b"\0"
            else:
                data += _text_bytes(value)[:typ].ljust(typ, b"\0")
    parts += [("data", bytes(data)), ("strls", bytes(strls)),
              ("value_labels", b"".join(_tag("lbl", t) for v in variables if (t := _label_table(v)) is not None))]
    start = b"<stata_dta>" + header
    map_size = len(b"<map></map>") + 14 * 8
    offsets = [0, len(start)]
    position = len(start) + map_size
    body = b""
    for name, content in parts:
        offsets.append(position)
        piece = _tag(name, content)
        body += piece
        position += len(piece)
    offsets += [position, position + len(b"</stata_dta>")]
    return start + _tag("map", struct.pack("<14Q", *offsets)) + body + b"</stata_dta>"
