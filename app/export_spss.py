"""The data for SPSS, R, jamovi and Stata (app/export.py): a CSV with a syntax file that reads it and sets labels, a
.sav, an .rds, an .omv and a .dta file."""
import csv
import io
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app import brand, dta, export
from app.data_selection import Selection

Columns = Sequence[tuple[str, Any]]  # (column, label) of the export
Rows = list[dict[str, Any]]  # the rows of the export, by column
Meta = dict[str, dict[str, Any]]  # per column what _spss_dictionary found out
Dictionary = tuple[list[tuple[str, Any]], Rows, Meta]
Span = tuple[float | None, float]  # (low, high) of missing codes, low None = LOWEST

# --- SPSS: the data as CSV plus a syntax file that reads it and sets labels --------------------

_SPS_BREAKS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_SPS_LINE_BREAKS = re.compile(r"\r\n|[\r\n\v\f\x85\u2028\u2029]")  # what can end a case in the CSV for SPSS


def _sps_quote(text: Any) -> str:
    """A label as an SPSS string: control characters and line breaks (also \\r of a text field's \\r\\n, and tabs)
    become spaces, the text is cut to 250 characters and only then are its quotes doubled, so the cut can never
    split a doubled quote and leave the string open."""
    return "'" + _SPS_BREAKS.sub(" ", str(text or ""))[:250].replace("'", "''") + "'"


def _spss_dictionary(survey: Any, include_incomplete: bool, sources: Any, speeder: Any, speed_real: bool,
                     speed_sources: Any, drop_speeders: bool = False, scales: bool = False,
                     standard: bool = False) -> Dictionary:
    """Columns, rows and per column: type ("int" | "num" | "str"), width, value labels, measurement level.
    Types come from the data: a column is numeric if every value is a number."""
    from app import vignette_positions  # vignette loops by position (concept V8)

    base = export.columns(survey, scales=scales, sources=sources, standard=standard)
    cols = vignette_positions.columns(survey, base)
    data = vignette_positions.rows(survey, export.rows(survey, include_incomplete, sources, speeder, speed_real, speed_sources,
                                                drop_speeders=drop_speeders, scales=scales, standard=standard))
    book = {row[0]: row for row in vignette_positions.codebook(  # German: its types and values are read as keys here
        survey, export.codebook(survey, speeder, speed_real, speed_sources, drop_speeders, scales, cols=base, lang="de",
                         standard=standard), "de")}

    def number(v: Any) -> bool:
        """A value a numeric column keeps exactly: finite, and an integer within 2^53 (float's exact range). Text
        must be written as a plain decimal: answer codes such as "nan", "inf", "1e5" or two long digit strings that
        float() reads alike stay text, so no code is lost or merged (audit storage and calculations 2026-10-28, E-1)."""
        if v in (None, "") or isinstance(v, bool):
            return True
        if isinstance(v, str):
            text = v.strip()
            if not export.PLAIN_NUMBER.fullmatch(text):
                return False
            return "." in text or abs(int(text)) <= export.EXACT_INT
        if isinstance(v, int):
            return abs(v) <= export.EXACT_INT
        try:
            f = float(v)
        except (TypeError, ValueError):
            return False
        return math.isfinite(f) and (not f.is_integer() or abs(f) <= export.EXACT_INT)

    def integer(v: Any) -> bool:
        return v in (None, "") or isinstance(v, bool) or float(str(v)).is_integer()

    def places(v: Any) -> int:
        """Decimals a number is written with (at most MAX_DECIMALS): 84.5 has 1, 0.1234 has 4."""
        text = str(v)
        if "e" in text.lower():
            return MAX_DECIMALS
        return min(len(text.partition(".")[2].rstrip("0")), MAX_DECIMALS)

    value_re = re.compile(r"(-?\d+(?:\.\d+)?)\s*=\s*([^;]+)")
    code_re = re.compile(r"\s*([A-Za-z0-9_]+)\s*=\s*(.+?)\s*")  # "w = weiblich": an answer code of letters

    def text_pairs(values: str | None, given: Iterable[Any]) -> list[tuple[str, str]]:
        """[(code, label)] of a codebook list "w = weiblich; m = männlich" (labels hold no ";", see _label) for a
        text column of answer codes: every entry is such a pair and every value in the data one of the codes."""
        found = [code_re.fullmatch(part) for part in values.split(";")] if values else []
        if not found or not all(found):
            return []
        pairs = [(f.group(1), f.group(2)) for f in found]  # type: ignore[union-attr]  # every f matched: all(found)
        return pairs if {str(v) for v in given} <= {c for c, _ in pairs} else []
    spss_levels = {"nominal": "NOMINAL", "ordinal": "ORDINAL", "metric": "SCALE"}
    item_levels: dict[str, str | None] = {}  # measurement level per question column (ItemType.column_level), loops too
    item_missing: dict[str, Any] = {}  # codes that count as missing per question column (ItemType.missing_codes)
    item_dates: dict[str, str | None] = {}  # columns with dates or times as ISO text (ItemType.date_kind)
    for item in export._items(survey):
        passes = [n for n, _ in (export._loop_rows(item) or [])]
        for c, _ in item.kind.export_columns(item):
            level = item.kind.column_level(item, c)
            gone = item.kind.missing_codes(item, c)
            for col in ([f"{c}_{n}" for n in passes] or [c]):
                item_levels[col] = spss_levels.get(level)
                item_missing[col] = gone
                item_dates[col] = item.kind.date_kind(item, c)
    if standard:  # the KonsortSWD variables: their missing codes −1 … −6 (SPSS takes the first three)
        from app import standard_vars

        for c in standard_vars.NAMES:
            item_missing[c] = standard_vars.MISSING_CODES
            item_levels[c] = "SCALE" if c in standard_vars.NUMBERS else "NOMINAL"
    meta: Meta = {}
    for c, _ in cols:
        values = [r.get(c) for r in data]
        kind = ("int" if all(integer(v) for v in values) else "num") if all(number(v) for v in values) else "str"
        entry = book.get(c)
        free = bool((entry and entry[2] in ("Postleitzahl", "Text")) or c in ("pid", "hauptteilnahme") or c.startswith("url_"))
        # answer codes with a leading zero (AGS "07337047", KldB): text, so the key keeps its zero (audit 2026-10-10, N-10)
        zero = bool(entry and entry[3] and re.search(r"(?:^|;)\s*0\d+\s*=", entry[3]))
        if free or item_dates.get(c) or zero:
            # text by the kind of the question, not by what happens to be in the column: codes and ids of digits
            # keep their leading zeros and long digit strings ("01067", a panel id), and the type of a free-text
            # column does not change with the answers given so far
            kind = "str"
        pairs = [(v, lab.strip()) for v, lab in value_re.findall(entry[3])] if entry and entry[3] else []
        typ = (entry[2] if entry else "") or ""
        # answer codes of letters ("w", "m", "d"): value labels on the text column, as far as a format has them
        coded = (text_pairs(entry[3], [v for v in values if v not in (None, "")])
                 if kind == "str" and entry and not free and not item_dates.get(c) else [])
        if kind == "str":
            level = "NOMINAL"
        elif item_levels.get(c):
            level = item_levels[c]
        elif typ in ("likert", "semantic", "rating", "Skala", "Kaufwahrscheinlichkeit") and pairs:
            level = "ORDINAL"
        elif pairs or typ in ("single_choice", "multiple_choice", "Bedingung", "consent"):
            level = "NOMINAL"
        else:
            level = "SCALE"
        # SPSS takes up to three discrete missing values, or a range and one more (spss_missing)
        every = [float(m) for m in item_missing.get(c, ()) if kind != "str" and number(m)]
        gone, span = spss_missing(every, [float(v) for v in values if v not in (None, "") and number(v)]
                                            + [float(v) for v, _ in pairs])
        # answer codes of letters that count as missing ("k" = keine Angabe): declared on the text column too, in
        # SPSS at most three of up to 8 bytes (audit Datenspeicherung + Berechnungen 2026-10-21, C1)
        texts = ([str(m) for m in item_missing.get(c, ()) if str(m) != ""]
                 if kind == "str" and not item_dates.get(c) and not free else [])
        # numbers: as many decimals as the data have (prices and computed values up to four), as wide as the
        # longest of them (SPSS display format Fw.d; F8.2 showed 84.5678 as 84.57 and could not hold 100000.00)
        given = [v for v in values if v not in (None, "") and not isinstance(v, bool)] if kind != "str" else []
        dec = 0 if kind != "num" else max([places(v) for v in given] + [0])
        width = max([len(f"{float(str(v)):.{dec}f}") for v in given] + [8, dec + 2])
        meta[c] = {"kind": kind, "level": level, "pairs": pairs if kind != "str" else [], "missing": gone, "free": free,
                   "text_pairs": coded,
                   "decimals": dec, "num_width": min(width, 40),
                   "missing_all": every,  # for files without SPSS's limit (R)
                   "missing_range": span,  # (low, high) of spss_missing, low None = LOWEST
                   "missing_text": [m for m in texts if len(m.encode("utf-8")) <= 8][:3],  # SPSS
                   "missing_text_all": texts,  # R, jamovi
                   "date": item_dates.get(c),
                   "width": max([len(str(v)) for v in values if v not in (None, "")] + [8]),
                   "bytes": max([len(str(v).encode("utf-8")) for v in values if v not in (None, "")] + [1])}
    return cols, data, meta


def spss_missing(codes: Sequence[float], values: Iterable[float]) -> tuple[list[float], Span | None]:
    """(discrete, range) of the missing codes of a number column as SPSS can declare them: up to three discrete
    values, or a range (low, high) plus at most one discrete value. More than three codes that are all negative
    (the KonsortSWD codes -1 ... -6 of the x_ variables, -77, -98) become a range, as long as no other value in
    `values` (data and value labels) lies inside it; low is None (LOWEST) when no such value lies below the range.
    Otherwise SPSS gets the first three, and the .sps and the codebook say so (audit Datenspeicherung + Berechnungen
    2026-10-21, C2)."""
    if len(codes) <= 3:
        return list(codes), None
    gone = set(codes)
    others = [v for v in values if v not in gone]
    if all(m < 0 for m in codes):
        def clean(low: float, high: float) -> bool:
            return not any(low <= v <= high for v in others)

        low, high = min(codes), max(codes)
        if clean(low, high):
            return [], (None if not any(v < low for v in others) else low, high)
        for one in codes:  # a range over all but one code, and that one discrete
            rest = [m for m in codes if m != one]
            low, high = min(rest), max(rest)
            if clean(low, high):
                return [one], (None if not any(v < low for v in others) else low, high)
    return list(codes[:3]), None


def spss_short(codes: Iterable[Any]) -> bool:
    """True if SPSS cannot declare all these missing codes of a question (spss_missing): more than three that are not
    all negative numbers, or codes of letters over 8 bytes or more than three of them."""
    def num(v: Any) -> bool:
        try:
            float(v)
            return True
        except (TypeError, ValueError):
            return False

    codes = [str(c) for c in codes]
    if all(num(c) for c in codes):
        return len(codes) > 3 and not all(float(c) < 0 for c in codes)
    return len(codes) > 3 or any(len(c.encode("utf-8")) > 8 for c in codes)


def spss_missing_line(name: str, m: Mapping[str, Any]) -> str | None:
    """The MISSING VALUES line of a column of the .sps (meta of _spss_dictionary), or None."""
    parts = []
    if m.get("missing_range"):
        low, high = m["missing_range"]
        parts.append(f"{'LOWEST' if low is None else format(low, 'g')} THRU {high:g}")
    parts += [f"{v:g}" for v in m["missing"]]
    if m["kind"] == "str":
        parts = [_sps_quote(v) for v in m.get("missing_text") or []]
    return f"MISSING VALUES {name} ({', '.join(parts)})." if parts else None


def spss_zip(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), speeder: Any = None,
             speed_real: bool = True, speed_sources: Any = None, drop_speeders: bool = False, scales: bool = False,
             standard: bool = False) -> bytes:
    """A ZIP with <name>.dat and <name>.sps (SPSS syntax: GET DATA, variable and value labels,
    measurement levels). Variable names as in the .sav file (sav.spss_names: reserved words and names over 64
    bytes renamed, listed at the top of the syntax and in the codebook). GET DATA reads one case per line
    (/DELCASE=LINE), so line breaks in typed texts become spaces in this file; the data export keeps them.
    The data file holds the typed answers as they are, for SPSS (an apostrophe before "=…" would be part of the
    value there), so it is called .dat, not .csv: a double click does not open it in Excel or LibreOffice, which
    read "=HYPERLINK(…)" as a formula (audit 2026-10-18, INJ-2). The comma-separated content is unchanged."""
    import zipfile

    from app import sav

    cols, data, meta = _spss_dictionary(survey, include_incomplete, sources, speeder, speed_real, speed_sources, drop_speeders,
                                        scales, standard)
    base = export.filename(survey, "spss")[:-4]
    spss = sav.spss_names([c for c, _ in cols])

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=",", lineterminator="\r\n")
    writer.writerow([spss[c] for c, _ in cols])
    for row in data:
        # read by SPSS, not a spreadsheet (hence .dat): no guard against formulas, one line per case
        writer.writerow([_SPS_LINE_BREAKS.sub(" ", v) if isinstance(v, str) else v
                         for v in (export._cell(row.get(c), False, safe=False) for c, _ in cols)])

    lines = ["* SPSS syntax for the " + brand.name() + " export (encoding UTF-8).",
             "* Put this file next to the .dat file and run it (Run > All); adjust the path if needed.",
             # the .dat carries typed answers as they are (no guard against formulas): said where the researcher reads it
             "* Die .dat-Datei (durch Kommas getrennt) ist für SPSS gedacht: Excel oder LibreOffice lesen getippte Antworten, die mit = + - oder @ beginnen, als Formeln.",
             "* Für eine Tabellenkalkulation bitte den Datenexport (CSV) verwenden.",
             "* Zeilenumbrüche in getippten Texten stehen in dieser Datei als Leerzeichen (SPSS liest je Zeile einen Fall);"
             " vollständig im Datenexport (CSV) und in der .sav-Datei."]
    renamed = [(c, spss[c]) for c, _ in cols if spss[c] != c]
    if renamed:
        lines += ["* Für SPSS umbenannt (Schlüsselwort, über 64 Zeichen oder doppelt; siehe Codebuch):"]
        lines += [f"*   {c} -> {name}." for c, name in renamed]
    lines += ["SET DECIMAL=DOT UNICODE=ON.", "",
             "GET DATA /TYPE=TXT", f"  /FILE='{base}.dat'", "  /ENCODING='UTF8'", "  /DELCASE=LINE",
             "  /DELIMITERS=\",\"", "  /QUALIFIER='\"'", "  /ARRANGEMENT=DELIMITED", "  /FIRSTCASE=2", "  /VARIABLES="]
    # "1987-05-23" and "14:30" are read as a date and a time (SPSS then computes with them); a month and a date
    # with a time stay text, SPSS has no input format for "1987-05" and "1987-05-23T14:30"
    date_fmt = {"date": "SDATE10", "time": "TIME5"}
    for n, (c, _) in enumerate(cols):
        m = meta[c]
        if m["date"] in date_fmt:
            m["level"] = "SCALE"
        # string widths count bytes (umlauts take two), so the longest answer is never cut
        number_fmt = f"F{m['num_width']}.{m['decimals']}" if m["kind"] != "str" else None
        lines.append(f"    {spss[c]} " + (date_fmt.get(m["date"]) or number_fmt or f"A{min(max(m['bytes'], 8), 32767)}")
                     + ("." if n == len(cols) - 1 else ""))
    lines += ["", "VARIABLE LABELS"]
    labels = [f"  {spss[c]} {_sps_quote(label)}" for c, label in cols if label]
    lines += [(l + ("." if n == len(labels) - 1 else "")) for n, l in enumerate(labels)] or ["  resp_id 'resp_id'."]
    value_blocks = [f"  /{spss[c]} " + " ".join(f"{v} {_sps_quote(lab)}" for v, lab in meta[c]["pairs"])
                    for c, _ in cols if meta[c]["pairs"]]
    # answer codes of letters: the values quoted, as SPSS wants them for a string variable
    value_blocks += [f"  /{spss[c]} " + " ".join(f"{_sps_quote(v)} {_sps_quote(lab)}" for v, lab in meta[c]["text_pairs"])
                     for c, _ in cols if meta[c]["text_pairs"]]
    levels: dict[str, list[str]] = {"NOMINAL": [], "ORDINAL": [], "SCALE": []}
    for c, _ in cols:
        levels[meta[c]["level"]].append(spss[c])
    if value_blocks:
        value_blocks[-1] += "."
        lines += ["", "VALUE LABELS"] + value_blocks
    for level, names in levels.items():
        if names:
            lines += ["", f"VARIABLE LEVEL {' '.join(names)} ({level})."]
    gone = [line for line in (spss_missing_line(spss[c], meta[c]) for c, _ in cols) if line]
    if gone:
        lines += [""] + gone
    # more missing codes than SPSS can declare (C2): said where the researcher reads the syntax
    short = [spss[c] for c, _ in cols if len(meta[c]["missing_all"]) > len(meta[c]["missing"]) and not meta[c]["missing_range"]]
    short += [spss[c] for c, _ in cols if len(meta[c]["missing_text_all"]) > len(meta[c]["missing_text"])]
    if short:
        lines += ["* Mehr Fehlend-Codes, als SPSS deklarieren kann (höchstens drei; siehe Codebuch): " + ", ".join(short) + "."]
    lines += ["", "EXECUTE.", ""]

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{base}.dat", "\ufeff" + buf.getvalue())
        z.writestr(f"{base}.sps", "\ufeff" + "\n".join(lines))
    return out.getvalue()


def spss_sav(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), speeder: Any = None,
             speed_real: bool = True, speed_sources: Any = None, drop_speeders: bool = False, scales: bool = False,
             standard: bool = False) -> bytes:
    """The data as an SPSS system file (.sav) with variable labels, value labels and measurement levels.
    Variable names follow the export codes (made valid for SPSS where needed, sav.spss_names); texts are kept up to
    32767 bytes (very long strings), longer ones are cut with a note in the label, JSON lists over that (marker
    positions, drawn lines) are left empty instead: cut JSON cannot be read."""
    cols, data, meta = _spss_dictionary(survey, include_incomplete, sources, speeder, speed_real, speed_sources, drop_speeders,
                                        scales, standard)
    return sav_file(cols, data, meta, survey.title)


def sav_file(cols: Columns, data: Rows, meta: Meta, file_label: Any = "") -> bytes:
    """The .sav file of spss_sav from columns, rows and their dictionary (_spss_dictionary); also for the merged waves
    (app/waves.py). Changes `data` where SPSS needs other values (dates, texts too long)."""
    from app import sav

    spss = sav.spss_names([c for c, _ in cols])

    def too_long(v: Any) -> bool:
        return isinstance(v, str) and len(v.encode("utf-8")) > sav.MAX_LONG

    variables = []
    for c, label in cols:
        m = meta[c]
        if m["kind"] == "str" and any(too_long(r.get(c)) for r in data):
            json_cut = False
            for r in data:
                if too_long(r.get(c)) and r[c][:1] in ("[", "{"):
                    r[c], json_cut = None, True
            label = (f"{label or c} [leer, wo länger als {sav.MAX_LONG} Byte: vollständig in der CSV]" if json_cut
                     else f"{label or c} [Texte über {sav.MAX_LONG} Byte gekürzt: vollständig in der CSV]")
        var = {"name": spss[c], "label": label or "", "measure": m["level"].lower(),
               "kind": "str" if m["kind"] == "str" else "num", "decimals": m["decimals"], "print_width": m["num_width"]}
        if m["date"]:  # a date variable: a number with a date format, so SPSS sorts and computes with it
            for r in data:
                r[c] = sav.date_number(m["date"], r.get(c))
            var.update(kind="num", decimals=0, measure="scale", date=m["date"])
        elif m["kind"] == "str":
            codes = [len(v.encode("utf-8")) for v, _ in m["text_pairs"]]
            var["width"] = min(max([m["bytes"], *codes]), sav.MAX_LONG)
            var["value_labels"] = dict(m["text_pairs"])
            var["missing"] = m.get("missing_text") or []  # answer codes of letters (C1)
        else:
            var["value_labels"] = {float(v): lab for v, lab in m["pairs"]}
            var["missing"] = m["missing"]
            var["missing_range"] = m.get("missing_range")  # more than three negative codes (C2)
        variables.append(var)
    return sav.write(variables, [[r.get(c) for c, _ in cols] for r in data], file_label=file_label)


def r_rds(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), speeder: Any = None,
          speed_real: bool = True, speed_sources: Any = None, drop_speeders: bool = False, scales: bool = False,
          standard: bool = False) -> bytes:
    """The data as an R file (.rds, read with readRDS()): a data frame whose columns carry their description
    (attribute "label") and, for coded answers, their value labels in the form R packages for SPSS files expect (class
    haven_labelled). Types and value labels are those of the SPSS export. Codes that count as missing are NA, the usual
    reading of declared missing values in R (the CSV keeps them); ISO dates become Date, texts stay whole (R has no
    limit on their length)."""
    cols, data, meta = _spss_dictionary(survey, include_incomplete, sources, speeder, speed_real, speed_sources, drop_speeders,
                                        scales, standard)
    return rds_file(cols, data, meta)


def rds_file(cols: Columns, data: Rows, meta: Meta) -> bytes:
    """The .rds file of r_rds from columns, rows and their dictionary (_spss_dictionary); also for the merged waves
    (app/waves.py). Codes that count as missing become None in `data`."""
    from app import rds

    variables = []
    for c, label in cols:
        m = meta[c]
        var = {"name": c, "label": label or "", "kind": "date" if m["date"] == "date" else m["kind"]}
        if m["kind"] == "str" and m["text_pairs"] and not m["date"]:
            # a labelled character column (haven_labelled); codes that count as missing are NA, as for numbers (C1)
            var["value_labels"] = {v: lab for v, lab in m["text_pairs"] if v not in m["missing_text_all"]}
        if m["kind"] == "str" and m["missing_text_all"]:
            for r in data:
                if r.get(c) in m["missing_text_all"]:
                    r[c] = None
        if m["kind"] != "str":
            # every code that counts as missing (also "not shown", -77), not only the three SPSS can declare
            var["value_labels"] = {float(v): lab for v, lab in m["pairs"] if float(v) not in m["missing_all"]}
            if m["missing_all"]:
                for r in data:
                    if r.get(c) not in (None, "") and float(r[c]) in m["missing_all"]:
                        r[c] = None
        variables.append(var)
    return rds.write(variables, [[r.get(c) for c, _ in cols] for r in data])


def stata_dta(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), speeder: Any = None,
              speed_real: bool = True, speed_sources: Any = None, drop_speeders: bool = False, scales: bool = False,
              standard: bool = False) -> bytes:
    """The data as a Stata file (.dta, format 118, Stata 14 and later; app/dta.py) with variable labels, value labels
    and missing values. Types and value labels are those of the SPSS export; see dta_file."""
    cols, data, meta = _spss_dictionary(survey, include_incomplete, sources, speeder, speed_real, speed_sources,
                                        drop_speeders, scales, standard)
    return dta_file(cols, data, meta, survey.title)


def dta_file(cols: Columns, data: Rows, meta: Meta, file_label: Any = "") -> bytes:
    """The .dta file of stata_dta from columns, rows and their dictionary (_spss_dictionary). Names made valid for
    Stata (dta.stata_names: at most 32 characters of letters, digits and "_"), the renamed ones listed in the notes
    of the file and in the codebook; labels cut to 80 characters. Codes that count as missing become
    the extended missing values .a, .b, … in their order, their value labels name the code ("weiß nicht [-1]");
    dates become Stata dates (%td, %tm, %tc), texts stay whole (strL over 2045 bytes). Answer codes of letters stay
    text: Stata labels numbers only, their meaning is in the codebook."""
    names = dta.stata_names([c for c, _ in cols])
    variables, coded = [], []
    for c, label in cols:
        m = meta[c]
        var: dict[str, Any] = {"name": names[c], "label": label or c}
        if m["date"]:
            var.update(kind="num", format=dta.DATE_FORMATS[m["date"]])
            for r in data:
                r[c] = dta.date_value(m["date"], r.get(c))
        elif m["kind"] == "str":
            var["kind"] = "str"
            if m["text_pairs"]:
                coded.append(names[c])
        else:
            codes = list(dict.fromkeys(m["missing_all"]))[:len(dta.LETTERS)]
            var.update(kind="num", value_labels={float(v): lab for v, lab in m["pairs"]},
                       missing={code: n for n, code in enumerate(codes)})
            if m["kind"] == "num":
                var["format"] = f"%{min(m['num_width'], 20)}.{m['decimals']}f"
        variables.append(var)
    notes = [f"{brand.name()}: Fehlend-Codes stehen als .a, .b, … in ihrer Reihenfolge, die Wertelabels nennen den Code "
             "(z. B. „weiß nicht [-1]“); Missing codes are .a, .b, … in their order, the value labels name the code."]
    renamed = [f"{c} -> {names[c]}" for c, _ in cols if names[c] != c]
    if renamed:
        notes.append("Für Stata umbenannt / renamed for Stata: " + "; ".join(renamed))
    if coded:
        notes.append("Antwortcodes aus Buchstaben als Text, Bedeutung im Codebuch / answer codes of letters kept as "
                     "text, their meaning in the codebook: " + ", ".join(coded))
    return dta.write(variables, [[r.get(c) for c, _ in cols] for r in data], label=str(file_label or ""), notes=notes)


MAX_DECIMALS = 4  # the most decimals a number column of the SPSS export is shown with (prices, computed values)


OMV_FACTOR_LEVELS = 30  # a text column with at most this many distinct values becomes a nominal factor in jamovi


def jamovi_omv(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), speeder: Any = None,
               speed_real: bool = True, speed_sources: Any = None, drop_speeders: bool = False, scales: bool = False,
               standard: bool = False) -> bytes:
    """The data as a jamovi file (.omv) with descriptions, levels (value labels), measurement levels and
    missing values. Types and levels are those of the SPSS export; answer codes of letters become a nominal text
    column whose levels show the labels. Free texts, ids and text columns with many distinct values become ID
    columns. jamovi reads at most 511 bytes of a text: longer texts are cut with a note in the description, JSON
    lists over that (marker positions, drawn lines) are left empty instead."""
    from app import omv

    cols, data, meta = _spss_dictionary(survey, include_incomplete, sources, speeder, speed_real, speed_sources, drop_speeders,
                                        scales, standard)

    def too_long_json(v: Any) -> bool:
        return isinstance(v, str) and v[:1] in ("[", "{") and len(v.encode("utf-8")) > omv.MAX_STRING

    variables = []
    for c, label in cols:
        m = meta[c]
        var = {"name": c, "label": label or "", "measure": {"SCALE": "continuous"}.get(m["level"], m["level"].lower())}
        if m["kind"] == "str":
            if any(too_long_json(r.get(c)) for r in data):
                for r in data:
                    if too_long_json(r.get(c)):
                        r[c] = None
                var["label"] = f"{label or c} [leer, wo länger als {omv.MAX_STRING} Byte: vollständig in der CSV]"
            if any(isinstance(r.get(c), str) and len(r[c].encode("utf-8")) > omv.MAX_STRING for r in data):
                var["label"] = f"{var['label'] or c} [Texte über {omv.MAX_STRING} Byte gekürzt (Grenze von jamovi): vollständig in der CSV]"
            distinct = {r.get(c) for r in data if r.get(c) not in (None, "")}
            coded = bool(m["text_pairs"]) and len(m["text_pairs"]) <= OMV_FACTOR_LEVELS
            var["kind"] = ("text" if coded else "id" if m["free"] or c in export.PUBLIC_TIME_COLUMNS
                           or len(distinct) > OMV_FACTOR_LEVELS else "text")
            if coded:
                var["value_labels"] = dict(m["text_pairs"])
            var["missing"] = m["missing_text_all"]  # answer codes of letters that count as missing (C1)
        else:
            var["kind"] = m["kind"]
            var["value_labels"] = {int(float(v)): lab for v, lab in m["pairs"] if float(v).is_integer()}
            var["missing"] = m["missing_all"]  # jamovi has no limit of three missing values, unlike SPSS
        variables.append(var)
    return omv.write(variables, [[r.get(c) for c, _ in cols] for r in data])


# Only file-format consumers need flat rows (app/export.py wraps to_csv and csv_file the same way)
from app.export_tables import file_format as _file_format  # noqa: E402

_spss_dictionary = _file_format(_spss_dictionary)


# --- the formats, by name ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DataFormat:
    """A file of the data set for a statistics program: how it is made and how it is sent."""
    build: Callable[..., bytes]  # (survey, **Selection.kwargs()) -> the file
    mimetype: str
    stem: str  # the kind of export.filename
    ext: str


# one entry per format the export page and the program access offer (design pattern review 2026-12-18, E7: a register
# of formats instead of one route body each)
FORMATS = {
    "spss": DataFormat(spss_zip, "application/zip", "spss", "zip"),
    "sav": DataFormat(spss_sav, "application/x-spss-sav", "spss", "sav"),
    "omv": DataFormat(jamovi_omv, "application/octet-stream", "jamovi", "omv"),
    "rds": DataFormat(r_rds, "application/octet-stream", "r", "rds"),
    "dta": DataFormat(stata_dta, "application/x-stata-dta", "stata", "dta"),
}


def data_file(name: str, survey: Any, selection: Selection) -> tuple[bytes, str, str]:
    """(file, mimetype, file name) of the data set in the format `name` (FORMATS)."""
    form = FORMATS[name]
    return form.build(survey, **selection.kwargs()), form.mimetype, f"{export.filename(survey, form.stem)[:-4]}.{form.ext}"
