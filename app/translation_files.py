"""Translations edited outside Askurious: the texts of one target language as a file to hand to a translator, and the
file read back into the same survey (concept uebersetzung-extern-konzept.md, E1-E13).

The file is an Excel table or an XLIFF 1.2 file for translation programs (app/xliff.py), chosen in the dialog
(E1). The Excel file is a form: a key per text (unit and path, as on the page, plus a fingerprint of the source text, the first
12 hex characters of the SHA-256 of the source as translations.norm compares it), the place, the kind, the source, a
column for the translation (the only one left open), the status and a hint. It names the survey and the language; a
file of another survey or language is refused as a whole. What may never leave the page is never in it: validated
versions, standard wordings set per language, and the wording of instruments that may go only to participants
(constructs.NOT_SHARED).

Reading back goes in two steps. `plan` compares every row with the survey as it is now and says per row what would
happen (new, changed, the same, skipped with its reason); nothing is stored. The rows that would be taken travel back
to the page in a signed form field (`sign`), not stored on the server; `apply` checks the signature, plans them anew
against the survey as it is then and stores through translations.save_texts: the rights per text, the length, one
undo step that names the file. An empty cell changes nothing; reading never deletes. A row whose source changed since
the export is still taken, but marked with the source of the export, so it shows as "zu prüfen" with the change."""
import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field

from itsdangerous import BadSignature, URLSafeTimedSerializer

from app import subkeys, translations, undo, xliff, xlsx
from app.items.base import PLACEHOLDER, TEXT_MAX
from app.lang import de_en
from app.models import Survey, utcnow

MAX_FILE = 10 * 1024 * 1024       # bytes of the upload
MAX_UNPACKED = 50 * 1024 * 1024   # bytes of all parts read from it together
MAX_ROWS = 20_000                 # rows of the sheet
TOKEN_AGE = 6 * 3600              # seconds the preview may stay open before "übernehmen"
CARRY_VERSION = 2                 # the form of the signed field (2: the source only for rows changed since the export)
SHOWN = 500                       # rows of the preview listed one by one (the counts hold all)

OPEN = ("missing", "changed", "ai")
EXPORTED = OPEN + ("ok",)         # never "validated" or "default"
MARKER = "askurious-translation"
_MARKER = re.compile(rf"^{MARKER} (\d+) ([A-Za-z-]+)$")
_KEY = re.compile(r"^(?P<unit>[^/\s]+)/(?P<path>\S+) · (?P<fp>[0-9a-f]{12})$")
_UNIT_ID = re.compile(r"^(?P<unit>[^/\s]+)/(?P<path>\S+)#(?P<fp>[0-9a-f]{12})$")  # the id of an XLIFF unit
# states of an XLIFF target: what is missing, to check or translated; a target still "new" or "needs-translation" is
# not taken back (a translation program may have copied the source into it)
XLIFF_STATES = {"missing": "needs-translation", "changed": "needs-review-translation",
                "ai": "needs-review-translation", "ok": "translated"}
UNTRANSLATED = ("new", "needs-translation")
# formatting marks whose difference earns a hint: bold, italic, code, sub, sup, links, tags
_MARKS = re.compile(r"\*\*|(?<!\*)\*(?!\*)|`|~|\^|\]\(|</?[a-zA-Z]+[^>]*>")
KEY, PLACE, KIND, SOURCE, TARGET, STATUS, HINT, FILE = range(8)


def fingerprint(text):
    """The first 12 hex characters of the SHA-256 of the source as it is compared (whitespace and case do not count)."""
    return hashlib.sha256(translations.norm(text).encode("utf-8")).hexdigest()[:12]


def row_key(unit_key, path, source):
    return f"{unit_key}/{path} · {fingerprint(source)}"


def can_import(survey):
    """Reading back is for drafts and surveys in the field (or paused); a closed survey is only exported (E9)."""
    return survey.status != Survey.CLOSED or survey.close_reason == "paused"


# ---- export ---------------------------------------------------------------------------------------------------


def exportable(rows, scope="open"):
    """[(unit, field)] of the overview `rows` that go into a file: "open" what is missing, to check or unchecked AI;
    "all" also what is translated. Never validated versions, standard wordings or instruments whose wording may go
    only to participants (constructs.NOT_SHARED)."""
    states = OPEN if scope == "open" else EXPORTED
    return [(u, f) for u in rows if translations.may_go_to_ai(u) for f in u.fields if f["status"] in states]


def counts(rows):
    """{"open": n, "all": n}: what each choice of the export dialog would put into the file."""
    return {"open": len(exportable(rows, "open")), "all": len(exportable(rows, "all"))}


def _places(survey):
    """{group key: name of the block} for the column "Ort"."""
    return {f"block:{b.id}": (b.title() or f"Block {n}") for n, b in enumerate(survey.blocks)}


def _place(u, places):
    if u.group == "general":
        return de_en("Allgemein", "General")
    where = places.get(u.group, "")
    return f"{where} · {u.item.code}" if u.item is not None else where


def _hint(u, f):
    out = []
    if PLACEHOLDER.search(f["source"]):
        out.append(de_en("{{…}} unverändert lassen", "leave {{…}} as they are"))
    if f["rich"] or _MARKS.search(f["source"]):
        out.append(de_en("Formatierung (**fett**, *kursiv*, Links) beibehalten",
                         "keep the formatting (**bold**, *italic*, links)"))
    if f["rich"] == "gaps":
        out.append(de_en("Lücken [ ] beibehalten", "keep the gaps [ ]"))
    if len(f["source"]) > TEXT_MAX // 4:
        out.append(de_en("höchstens {n} Zeichen", "at most {n} characters", n=TEXT_MAX))
    if u.admin:
        out.append(de_en("nur die Rolle „Admin“ übernimmt diesen Text", "only the role “Admin” takes this text"))
    if u.note:
        out.append(u.note)
    return "; ".join(out)


def export_rows(survey, lang, scope):
    """The rows of the sheet "Texte": [key, place, kind, source, translation, status, hint]."""
    rows, _ = translations.overview(survey, lang, write=False)
    labels, places = translations.status_labels(), _places(survey)
    return [[row_key(u.key, f["path"], f["source"]), _place(u, places), f["role"], f["source"], f["target"],
             labels[f["status"]], _hint(u, f)] for u, f in exportable(rows, scope)]


def _info(survey, lang, names, n):
    """The sheet "Info", in German and English whatever the page's language: the translator may read either."""
    source, target = names.get(survey.default_language, survey.default_language), names.get(lang, lang)
    return [
        ["Befragung / Survey", f"{survey.title} ({survey.id})"],
        ["Ausgangssprache / Source language", source],
        ["Zielsprache / Target language", target],
        ["Stand / Exported", utcnow().strftime("%Y-%m-%d %H:%M UTC")],
        ["Texte / Texts", n],
        ["", ""],
        ["Regeln / Rules", ""],
        ["1", "Ändern Sie nur die Spalte „Übersetzung“. / Change only the column “Translation”."],
        ["2", "Lassen Sie Platzhalter wie {{name}} genau so stehen. / Leave placeholders such as {{name}} exactly "
              "as they are."],
        ["3", "Löschen Sie keine Zeilen; eine leere Zelle ändert nichts. / Do not delete rows; an empty cell "
              "changes nothing."],
    ]


def export_xlsx(survey, lang, scope, names):
    """(bytes, file name) of the Excel file for `lang`; names: the names of the languages (surveys.LANGUAGE_NAMES)."""
    rows = export_rows(survey, lang, scope)
    source, target = names.get(survey.default_language, survey.default_language), names.get(lang, lang)
    header = [de_en("Kennung", "Key"), de_en("Ort", "Place"), de_en("Art", "Kind"),
              de_en("{lang} (Ausgangstext)", "{lang} (source)", lang=source),
              de_en("{lang} (Übersetzung)", "{lang} (translation)", lang=target),
              de_en("Status", "Status"), de_en("Hinweis", "Hint"), f"{MARKER} {survey.id} {lang}"]
    form = {"columns": {KEY: xlsx.KEY, PLACE: xlsx.WRAPPED, KIND: xlsx.WRAPPED, SOURCE: xlsx.WRAPPED,
                        TARGET: xlsx.EDIT, STATUS: xlsx.WRAPPED, HINT: xlsx.WRAPPED},
            "hidden": {FILE}, "protect": True}
    data = xlsx.workbook([
        (de_en("Texte", "Texts"), header, rows, [24, 18, 18, 50, 50, 14, 32, 4], form),
        ("Info", ["Askurious", ""], _info(survey, lang, names, len(rows)), [34, 90],
         {"page": True, "styles": {1: xlsx.TITLE}}),
    ])
    return data, f"uebersetzung-{survey.id}-{lang}.xlsx"


def _rules():
    return ("Askurious. Ändern Sie nur die Übersetzungen (target). Lassen Sie Platzhalter wie {{name}} genau so "
            "stehen. Löschen Sie keine Einheiten; eine leere Übersetzung ändert nichts. / Change only the "
            "translations (target). Leave placeholders such as {{name}} exactly as they are. Do not delete units; "
            "an empty translation changes nothing.")


def export_xliff(survey, lang, scope, names):
    """(bytes, file name) of the XLIFF 1.2 file for `lang` (E1): the same texts as the Excel file, each a unit whose
    id is the key with its fingerprint (unit/path#fingerprint). names: unused, the languages go in as their codes
    (the same call as export_xlsx)."""
    rows, _ = translations.overview(survey, lang, write=False)
    places, labels = _places(survey), translations.status_labels()
    units = [xliff.Unit(f"{u.key}/{f['path']}#{fingerprint(f['source'])}", f["source"],
                        f["target"] if f["status"] != "missing" else "", XLIFF_STATES[f["status"]],
                        ((de_en("Ort", "Place"), _place(u, places)), (de_en("Art", "Kind"), f["role"]),
                         ("Status", labels[f["status"]]), (de_en("Hinweis", "Hint"), _hint(u, f))))
             for u, f in exportable(rows, scope)]
    data = xliff.write(f"{MARKER} {survey.id} {lang}", survey.default_language, lang, _rules(), units)
    return data, f"uebersetzung-{survey.id}-{lang}.xlf"


EXPORTS = {"xlsx": export_xlsx, "xliff": export_xliff}


# ---- reading back ---------------------------------------------------------------------------------------------


class Refused(ValueError):
    """The file as a whole cannot be read back; the text says why (in the language of the page)."""


@dataclass
class Row:
    line: int            # the row in the file, from 1
    unit: str = ""
    path: str = ""
    fp: str = ""
    source: str = ""     # the source as the file has it
    text: str = ""       # the translation
    broken: str = ""     # why the row cannot be read (no key, a formula)


def _read_error(code):
    return {
        "size": de_en("Die Datei ist ausgepackt größer als {n} MB.", "The file is larger than {n} MB when unpacked.",
                      n=MAX_UNPACKED // (1024 * 1024)),
        "rows": de_en("Die Datei hat mehr als {n} Zeilen.", "The file has more than {n} rows.", n=MAX_ROWS),
    }.get(code, de_en("Die Datei ließ sich nicht als Excel-Tabelle (.xlsx) lesen.",
                      "The file could not be read as an Excel table (.xlsx)."))


def _rows_of(sheet):
    out = []
    for n, cells in enumerate(sheet.rows[1:], start=2):
        cells = cells + [""] * (FILE + 1 - len(cells))
        if not any(c.strip() for c in cells):
            continue
        m = _KEY.match(cells[KEY].strip())
        if m is None:
            out.append(Row(n, broken=de_en("Die Kennung fehlt oder wurde geändert.", "The key is missing or was changed.")))
        elif (n - 1, TARGET) in sheet.formulas:
            out.append(Row(n, m["unit"], m["path"], m["fp"], cells[SOURCE],
                           broken=de_en("Die Zelle enthält eine Formel; sie wird nicht berechnet.",
                                        "The cell holds a formula; it is not computed.")))
        else:
            out.append(Row(n, m["unit"], m["path"], m["fp"], cells[SOURCE], cells[TARGET]))
    return out


def _check_marker(marker, survey, lang):
    """Refused unless `marker` names `survey` and `lang` (E4)."""
    m = _MARKER.match((marker or "").strip())
    if m is None:
        raise Refused(de_en("Diese Datei stammt nicht aus „Exportieren“ des Reiters „Übersetzung“.",
                            "This file does not come from “Export” of the tab “Translation”."))
    if int(m[1]) != survey.id or m[2] != lang:
        raise Refused(de_en("Diese Datei gehört zu einer anderen Befragung oder Sprache ({sid}, {lang}); nichts eingelesen.",
                            "This file belongs to another survey or language ({sid}, {lang}); nothing read in.",
                            sid=m[1], lang=m[2]))


def _read_xlsx(data, survey, lang):
    try:
        sheet = xlsx.read_sheet(data, MAX_UNPACKED, MAX_ROWS)
    except xlsx.ReadError as e:
        raise Refused(_read_error(e.code)) from e
    head = sheet.rows[0] if sheet.rows else []
    _check_marker(head[FILE] if len(head) > FILE else "", survey, lang)
    return _rows_of(sheet)


def _read_xliff(data, survey, lang):
    try:
        info, units = xliff.read(data, MAX_ROWS)
    except xliff.ReadError as e:
        raise Refused(de_en("Die Datei hat mehr als {n} Einheiten.", "The file has more than {n} units.", n=MAX_ROWS)
                      if e.code == "units" else
                      de_en("Die Datei ließ sich nicht als XLIFF 1.2 lesen.", "The file could not be read as XLIFF 1.2.")) from e
    _check_marker(info["original"], survey, lang)
    out = []
    for n, u in enumerate(units, start=1):
        m = _UNIT_ID.match(u.id.strip())
        if m is None:
            out.append(Row(n, broken=de_en("Die Kennung fehlt oder wurde geändert.", "The key is missing or was changed.")))
        else:
            out.append(Row(n, m["unit"], m["path"], m["fp"], u.source, "" if u.state in UNTRANSLATED else u.target))
    return out


READERS = {".xlsx": _read_xlsx, ".xlf": _read_xliff, ".xliff": _read_xliff}


def read_file(data, filename, survey, lang):
    """The rows of a file read back ([Row]), checked to belong to `survey` and `lang`; Refused otherwise. A row of
    an XLIFF file counts its units from 1."""
    reader = next((r for ext, r in READERS.items() if (filename or "").lower().endswith(ext)), None)
    if reader is None:
        raise Refused(de_en("Bitte eine .xlsx- oder .xlf-Datei aus „Exportieren“ wählen.",
                            "Please choose an .xlsx or .xlf file from “Export”."))
    if len(data) > MAX_FILE:
        raise Refused(de_en("Die Datei ist größer als {n} MB.", "The file is larger than {n} MB.", n=MAX_FILE // (1024 * 1024)))
    return reader(data, survey, lang)


@dataclass
class Line:
    """One row of the preview."""
    line: int
    where: str
    outcome: str                  # "new", "changed", "same", "skipped"
    text: str = ""
    reason: str = ""
    hints: list = field(default_factory=list)
    diff: object = None           # old → new as marked HTML (translations.diff_html) for "changed"
    stale: bool = False           # the source changed since the export: will be "zu prüfen"


@dataclass
class Plan:
    lines: list = field(default_factory=list)
    counts: dict = field(default_factory=lambda: {"new": 0, "changed": 0, "same": 0, "skipped": 0})
    take: list = field(default_factory=list)       # [(unit key, path, text)] for save_texts
    based_on: dict = field(default_factory=dict)   # {(unit key, path): source at the export} of stale rows
    carry: list = field(default_factory=list)      # the rows to take, for the signed field

    @property
    def shown(self):
        """The rows of the preview listed one by one: what changes and what is skipped, at most SHOWN."""
        return [x for x in self.lines if x.outcome != "same"][:SHOWN]

    @property
    def more(self):
        return max(0, sum(1 for x in self.lines if x.outcome != "same") - SHOWN)


def _names(text):
    return Counter(m.group(1) for m in PLACEHOLDER.finditer(text or ""))


def _refusal(survey, user, u, f, row, text):
    """Why `row` is not taken, or ""."""
    if f["status"] == "validated":
        return de_en("Validierte Fassung; wird nicht übersetzt.", "Validated version; not translated.")
    if f["status"] == "default":
        return de_en("Vorgabe, die je Sprache gesetzt wird.", "Standard wording, set per language.")
    if not translations.may_go_to_ai(u):
        return de_en("Der Wortlaut dieses Instruments darf nicht weitergegeben werden.",
                     "The wording of this instrument may not be passed on.")
    if not translations.may_change(survey, u, user):
        return de_en("Nur die Rolle „Admin“ übernimmt diesen Text.", "Only the role “Admin” takes this text.")
    if _names(f["source"]) != _names(text):
        missing = sorted((_names(f["source"]) - _names(text)).keys())
        extra = sorted((_names(text) - _names(f["source"])).keys())
        return de_en("Platzhalter passen nicht zum Ausgangstext (fehlt: {a}; zu viel: {b}).",
                     "Placeholders do not match the source (missing: {a}; extra: {b}).",
                     a=", ".join("{{" + n + "}}" for n in missing) or "–", b=", ".join("{{" + n + "}}" for n in extra) or "–")
    if f["rich"] == "gaps" and f["source"].count("[") != text.count("["):
        return de_en("Die Lücken [ ] passen nicht zum Ausgangstext.", "The gaps [ ] do not match the source.")
    if len(text) > TEXT_MAX:
        return de_en("Der Text ist {n} Zeichen lang; erlaubt sind höchstens {max}.",
                     "The text is {n} characters long; at most {max} are allowed.", n=len(text), max=TEXT_MAX)
    return ""


def _line(plan, survey, user, u, f, row, places):
    text = row.text.strip()
    where = f"{_place(u, places)} · {f['role']}"
    reason = _refusal(survey, user, u, f, row, text)
    if reason:
        return Line(row.line, where, "skipped", text, reason)
    hints, stale = [], fingerprint(f["source"]) != row.fp
    if Counter(_MARKS.findall(f["source"])) != Counter(_MARKS.findall(text)):
        hints.append(de_en("Formatierung weicht vom Ausgangstext ab.", "The formatting differs from the source."))
    if stale:
        hints.append(de_en("Ausgangstext seit dem Export geändert: wird „zu prüfen“.",
                           "Source changed since the export: will be “to check”."))
    old = (f["target"] or "").strip() if f["status"] != "missing" else ""
    if old == text and not stale:
        return Line(row.line, where, "same", text)
    plan.take.append((u.key, f["path"], text))
    # the signed field carries key, path, fingerprint and translation; the source of the export only where it
    # changed since (based_on needs it), so the field stays small and holds no texts that are not needed
    plan.carry.append([u.key, f["path"], row.fp, row.text, *([row.source] if stale else [])])
    if stale:
        # the source of the export, if the file still has it as exported; else nothing to compare with
        plan.based_on[(u.key, f["path"])] = row.source if fingerprint(row.source) == row.fp else ""
    if not old:
        return Line(row.line, where, "new", text, hints=hints, stale=stale)
    return Line(row.line, where, "changed", text, hints=hints, stale=stale, diff=translations.diff_html(old, text))


def plan(survey, lang, rows, user):
    """What reading `rows` back would do (Plan); stores nothing."""
    overview, _ = translations.overview(survey, lang, write=False)
    found = {(u.key, f["path"]): (u, f) for u in overview for f in u.fields}
    places, seen, out = _places(survey), set(), Plan()
    for row in rows:
        if row.broken:
            out.lines.append(Line(row.line, row.unit and f"{row.unit}/{row.path}", "skipped", row.text, row.broken))
        elif not row.text.strip():
            continue  # an empty cell changes nothing (E7)
        elif (row.unit, row.path) in seen:
            out.lines.append(Line(row.line, f"{row.unit}/{row.path}", "skipped", row.text,
                                  de_en("Dieser Text steht schon weiter oben in der Datei.",
                                        "This text is already further up in the file.")))
        elif (row.unit, row.path) not in found:
            out.lines.append(Line(row.line, f"{row.unit}/{row.path}", "skipped", row.text,
                                  de_en("Diesen Text gibt es in der Befragung nicht mehr.",
                                        "This text no longer exists in the survey.")))
        else:
            u, f = found[(row.unit, row.path)]
            out.lines.append(_line(out, survey, user, u, f, row, places))
        seen.add((row.unit, row.path))
    for x in out.lines:
        out.counts[x.outcome] += 1
    return out


# ---- the signed field between the preview and "übernehmen" ------------------------------------------------------


def _serializer():
    return URLSafeTimedSerializer(subkeys.subkey("translation-file"), salt="translation-file")


def sign(survey, lang, user, filename, carried):
    """The rows to take as a signed text for the form of the preview: bound to the survey, the language and the
    person, valid for TOKEN_AGE seconds."""
    return _serializer().dumps({"v": CARRY_VERSION, "s": survey.id, "l": lang, "u": user.id, "n": filename[:200],
                                "r": carried})


def _expired():
    return Refused(de_en("Die Vorschau ist abgelaufen oder ungültig; bitte die Datei erneut einlesen.",
                         "The preview has expired or is invalid; please read in the file again."))


def _carried_row(n, entry):
    """A Row of an entry of the signed field: [unit, path, fingerprint, translation] and, for a source changed since
    the export, that source as a fifth entry."""
    if not isinstance(entry, list) or len(entry) not in (4, 5) or not all(isinstance(x, str) for x in entry):
        raise _expired()
    unit, path, fp, text, *source = entry
    return Row(n, unit, path, fp, source[0] if source else "", text)


def unsign(token, survey, lang, user):
    """(file name, [Row]) of a signed field of `sign`; Refused if it is broken, too old, of an earlier form (a field
    signed before CARRY_VERSION) or someone else's."""
    try:
        data = _serializer().loads(token or "", max_age=TOKEN_AGE)
    except BadSignature as e:  # SignatureExpired is one too
        raise _expired() from e
    if not isinstance(data, dict) or data.get("v") != CARRY_VERSION or not isinstance(data.get("r"), list):
        raise _expired()
    if data.get("s") != survey.id or data.get("l") != lang or data.get("u") != user.id:
        raise Refused(de_en("Die Vorschau gehört zu einer anderen Befragung oder Sprache.",
                            "The preview belongs to another survey or language."))
    rows = [_carried_row(n, entry) for n, entry in enumerate(data["r"], start=2)]
    return data.get("n") or "", rows


def apply(survey, lang, rows, user, filename, names):
    """Store what `plan` takes of `rows`, as one undo step named after the file. Returns the number of texts taken.
    Part of the caller's transaction."""
    todo = plan(survey, lang, rows, user)
    if not todo.take:
        return 0
    name = names.get(lang, lang)
    results = translations.save_texts(
        survey, lang, todo.take, user, based_on=todo.based_on,
        step_name=undo.both("Übersetzung ({name}) eingelesen: {file}", "Translation ({name}) read in: {file}",
                            name=name, file=filename))
    return sum(1 for *_, state in results if state == "ok")


def file_bytes(stream):
    """At most MAX_FILE + 1 bytes of an upload: enough to tell that it is too large."""
    return stream.read(MAX_FILE + 1) if stream else b""

