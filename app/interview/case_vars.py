"""Fallvariablen of an interview guide: columns the researchers name themselves, with a value per interview or text
(age group, year, site, source …), typed in on "Interviews"/"Texte" or read from a table (.xlsx or .csv: the first
column the identifier, the first row the names). They go into the REFI-QDA project as case variables
(app/interview/qdpx.py, variables). Concept textauswertung-konzept.md, E9 (Ralf 2026-12-16, "wie empfohlen").

Survey.interview["case_vars"] = [{"key": "v1", "name": "Altersgruppe"}, ...] in their order;
Response.interview["case_vars"] = {"v1": "50–59", ...}. A column whose name is cleared goes, with its values."""
import csv
import io

from app import xlsx
from app.lang import de_en

MAX_VARS = 30
NAME_MAX = 60
VALUE_MAX = 200
TABLE_BYTES = 5 * 1024 * 1024
TABLE_ROWS = 5000


class Refused(ValueError):
    """The table cannot be read; the message is for the researcher."""


def clean(raw):
    """The defined variables as a clean list (state of the guide)."""
    out, seen = [], set()
    for v in raw if isinstance(raw, list) else []:
        if not isinstance(v, dict):
            continue
        key, name = str(v.get("key") or ""), " ".join(str(v.get("name") or "").split())[:NAME_MAX]
        if key.startswith("v") and key[1:].isdigit() and key not in seen and name:
            out.append({"key": key, "name": name})
            seen.add(key)
    return out[:MAX_VARS]


def defined(survey):
    return clean((survey.interview or {}).get("case_vars"))


def value(row, key):
    return str(((row.interview or {}).get("case_vars") or {}).get(key) or "")


def _next_key(variables):
    used = [int(v["key"][1:]) for v in variables]
    return f"v{max(used, default=0) + 1}"


def _set_defined(survey, variables):
    survey.interview = {**dict(survey.interview or {}), "case_vars": variables}


def _set_values(row, values):
    """The row's values, only those of `keys` and not empty."""
    row.interview = {**dict(row.interview or {}), "case_vars": values}


def save(survey, form, rows):
    """The grid of the page: names (var_<key>, a new one in var_new) and values (val_<row id>_<key>). Returns an
    error or None. The caller commits."""
    variables = []
    for v in defined(survey):
        name = " ".join(form.get(f"var_{v['key']}", v["name"]).split())[:NAME_MAX]
        if name:
            variables.append({"key": v["key"], "name": name})
    new = " ".join(form.get("var_new", "").split())[:NAME_MAX]
    if new:
        if len(variables) >= MAX_VARS:
            return de_en("Höchstens {n} Fallvariablen.", "At most {n} case variables.", n=MAX_VARS)
        if new.casefold() in {v["name"].casefold() for v in variables}:
            return de_en("Die Fallvariable „{name}“ gibt es schon.", "There is already a case variable “{name}”.", name=new)
        variables.append({"key": _next_key(variables), "name": new})
    _set_defined(survey, variables)
    keys = [v["key"] for v in variables]
    for row in rows:
        old = (row.interview or {}).get("case_vars") or {}
        values = {k: str(form.get(f"val_{row.id}_{k}", old.get(k, "")) or "").strip()[:VALUE_MAX] for k in keys}
        _set_values(row, {k: x for k, x in values.items() if x})
    return None


def read_table(filename, data):
    """The rows of a table (.xlsx, .csv), each a list of texts; Refused if it cannot be read."""
    if not data:
        raise Refused(de_en("Bitte eine Tabelle (.xlsx oder .csv) wählen.", "Please choose a table (.xlsx or .csv)."))
    if len(data) > TABLE_BYTES:
        raise Refused(de_en("Die Tabelle ist größer als 5 MB.", "The table is larger than 5 MB."))
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        try:
            return xlsx.read_sheet(data, 8 * TABLE_BYTES, TABLE_ROWS).rows
        except xlsx.ReadError:
            raise Refused(de_en("Die Excel-Datei lässt sich nicht lesen.", "The Excel file cannot be read.")) from None
    if name.endswith(".csv") or name.endswith(".txt"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        return [row for row, _ in zip(csv.reader(io.StringIO(text), dialect), range(TABLE_ROWS), strict=False)]
    raise Refused(de_en("Nur Tabellen als .xlsx oder .csv.", "Only tables as .xlsx or .csv."))


def take_table(survey, table, rows):
    """The values of `table` (read_table) for the interviews `rows`, matched by identifier in the first column;
    a column name that is new becomes a variable. Returns (values set, [identifiers not found]). The caller commits."""
    if len(table) < 2 or len(table[0]) < 2:
        raise Refused(de_en("Die Tabelle braucht eine Kopfzeile und links die Kennungen.",
                            "The table needs a header row and the identifiers on the left."))
    variables = defined(survey)
    by_name = {v["name"].casefold(): v["key"] for v in variables}
    columns = []
    for head in table[0][1:]:
        name = " ".join(str(head or "").split())[:NAME_MAX]
        if not name:
            columns.append(None)
            continue
        if name.casefold() not in by_name:
            if len(variables) >= MAX_VARS:
                raise Refused(de_en("Höchstens {n} Fallvariablen.", "At most {n} case variables.", n=MAX_VARS))
            variables.append({"key": _next_key(variables), "name": name})
            by_name[name.casefold()] = variables[-1]["key"]
        columns.append(by_name[name.casefold()])
    _set_defined(survey, variables)
    of_label = {str((r.interview or {}).get("label") or "").casefold(): r for r in rows}
    n, missing = 0, []
    for line in table[1:]:
        label = str(line[0] if line else "").strip()
        if not label:
            continue
        row = of_label.get(label.casefold())
        if row is None:
            missing.append(label)
            continue
        values = dict((row.interview or {}).get("case_vars") or {})
        for key, cell in zip(columns, line[1:], strict=False):
            text = str(cell or "").strip()[:VALUE_MAX]
            if key and text:
                values[key] = text
                n += 1
        _set_values(row, values)
    return n, missing
