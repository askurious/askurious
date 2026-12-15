"""The element types of Askurious as the translators write them: settings and texts in the form transfer.create
reads (each type's `import_rules` in app/items/), so that every translator writes a single choice the same way.

Texts come per language ({lang: text}) and already in the markup of Askurious (app/survey_import/richtext.py).
"""
import re
from dataclasses import dataclass
from typing import Any

from app.lang import de_en
from app.survey_import.builder import MAX_OPTIONS, Builder

Labels = dict[str, str]
_COLUMN = re.compile(r"[^A-Za-z0-9_]")


@dataclass
class Option:
    code: str
    labels: Labels
    missing: bool = False  # counts as a missing value ("weiß nicht", "keine Angabe")
    text: bool = False  # with a text field ("Anderes, und zwar")
    exclusive: bool = False  # unticks the others ("keine davon")


def _texts(b: Builder, **parts: Labels | dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{lang: {name: text}} from {name: {lang: text}}; a language without a text of its own gets an empty one."""
    out: dict[str, dict[str, Any]] = {lang: {} for lang in b.languages}
    for name, by_lang in parts.items():
        for lang in b.languages:
            value = by_lang.get(lang)
            if value is not None:
                out[lang][name] = value
    return out


def _codes(options: list[Option], columns: bool) -> tuple[list[str], dict[str, str]]:
    """The answer codes here: unique, at most 64 characters, as part of a variable name only letters, digits and _
    (columns: a multiple choice has one column per option). Returns (codes, {code of the file: code here})."""
    out, changed, used = [], {}, set()
    for n, option in enumerate(options, 1):
        code = (option.code or "").strip()[:64]
        if columns:
            code = _COLUMN.sub("_", code).strip("_")
        if not code or code in used:
            code = str(n)
            while code in used:
                code += "_"
        used.add(code)
        out.append(code)
        if code != option.code:
            changed[option.code] = code
    return out, changed


def _cut(b: Builder, rows: list[Any], code: str) -> list[Any]:
    if len(rows) > MAX_OPTIONS:
        b.adapted.append(de_en("{code}: nur die ersten {n} Antwortoptionen oder Aussagen übernommen.",
                               "{code}: only the first {n} answer options or statements carried over.", code=code, n=MAX_OPTIONS))
        return rows[:MAX_OPTIONS]
    return rows


def choice(b: Builder, block: dict[str, Any], kind: str, code: str, question: Labels, options: list[Option],
           mode: str = "optional", randomize: bool = False, display: str = "", layout: str = "vertical",
           ) -> tuple[dict[str, Any], dict[str, str]]:
    """A single choice, multiple choice, ranking or constant sum with these options. Returns (element, {answer code
    of the file: answer code here} for the codes that had to change)."""
    options = _cut(b, options, code)
    codes, changed = _codes(options, columns=kind != "single_choice")
    rows: list[dict[str, Any]] = []
    labels: dict[str, dict[str, str]] = {lang: {} for lang in b.languages}
    for n, (option, new) in enumerate(zip(options, codes, strict=True), 1):
        row: dict[str, Any] = {"id": f"o{n}", "code": new}
        if option.missing:
            row["missing"] = True
        if option.text and kind in ("single_choice", "multiple_choice"):
            row["text"] = True
        if option.exclusive and kind == "multiple_choice":
            row["exclusive"] = True
        rows.append(row)
        for lang in b.languages:
            labels[lang][row["id"]] = option.labels.get(lang, "")
    config: dict[str, Any] = {"options": rows, "layout": layout, "randomize": randomize}
    if display and kind == "single_choice":
        config["display"] = display
    if kind == "constant_sum":
        config["total"] = 100
    texts = _texts(b, question=question)
    for lang in b.languages:
        texts[lang]["options"] = labels[lang]
    item = b.item(block, kind, code, texts, config, mode)
    if changed:
        b.note(de_en("Antwortcodes angepasst: {pairs}.", "Answer codes adjusted: {pairs}.",
                     pairs=", ".join(f"{old or '–'} → {new}" for old, new in list(changed.items())[:8])), item=item)
    return item, changed


def likert(b: Builder, block: dict[str, Any], code: str, question: Labels, statements: list[tuple[str, Labels]],
           scale: list[tuple[str, Labels]], mode: str = "optional", randomize: bool = False,
           endpoints: bool = False) -> dict[str, Any] | None:
    """A Likert scale with these statements and steps; None if the steps do not fit one (2 to 10)."""
    if not 2 <= len(scale) <= 10 or not statements:
        return None
    statements = _cut(b, statements, code)[:300]
    names, _ = _codes([Option(c, {}) for c, _ in statements], columns=True)
    rows = [{"id": f"s{n}", "code": name, "reverse": False} for n, name in enumerate(names, 1)]
    texts = _texts(b, question=question)
    for lang in b.languages:
        texts[lang]["labels"] = [labels.get(lang, "") for _, labels in scale]
        texts[lang]["statements"] = {row["id"]: labels.get(lang, "") for row, (_, labels) in zip(rows, statements, strict=True)}
    config = {"points": len(scale), "anchors": "custom", "labeling": "endpoints" if endpoints else "full",
              "label_display": "each", "randomize": randomize, "statements": rows, "dont_know": False}
    item = b.item(block, "likert", code, texts, config, mode)
    wanted = [str(n) for n in range(1, len(scale) + 1)]
    if [c for c, _ in scale] != wanted:
        b.note(de_en("Die Stufen der Skala haben jetzt die Werte 1 bis {n} (vorher: {codes}).",
                     "The steps of the scale now have the values 1 to {n} (before: {codes}).", n=len(scale),
                     codes=", ".join(c or "–" for c, _ in scale)[:200]), item=item)
    return item


def text(b: Builder, block: dict[str, Any], code: str, question: Labels, mode: str = "optional", multiline: bool = False,
         validation: str = "none", low: float | None = None, high: float | None = None,
         prefix: Labels | None = None, suffix: Labels | None = None) -> dict[str, Any]:
    config = {"multiline": multiline, "max_length": 5000 if multiline else 2000, "validation": validation,
              "min": low if validation != "none" else None, "max": high if validation != "none" else None, "pattern": ""}
    texts = _texts(b, question=question, prefix=prefix or {}, suffix=suffix or {})
    return b.item(block, "text_input", code, texts, config, mode)


def info(b: Builder, block: dict[str, Any], code: str, body: Labels) -> dict[str, Any]:
    return b.item(block, "info", code, _texts(b, question=body), {})


def date(b: Builder, block: dict[str, Any], code: str, question: Labels, mode: str = "optional",
         parts: str = "date") -> dict[str, Any]:
    config = {"parts": parts, "span": "any", "year_min": None, "year_max": None, "minute_step": 5, "dont_know": False}
    return b.item(block, "date_time", code, _texts(b, question=question), config, mode)


def slider(b: Builder, block: dict[str, Any], code: str, question: Labels, rows: list[tuple[str, Labels]],
           low: float = 0, high: float = 100, step: float = 1, mode: str = "optional") -> dict[str, Any]:
    rows = _cut(b, rows, code)[:100] or [("", {})]
    names, _ = _codes([Option(c, {}) for c, _ in rows], columns=True)
    config_rows = [{"id": f"r{n}", "code": name} for n, name in enumerate(names, 1)]
    texts = _texts(b, question=question)
    for lang in b.languages:
        texts[lang]["rows"] = {row["id"]: labels.get(lang, "") for row, (_, labels) in zip(config_rows, rows, strict=True)}
    low, high = (low, high) if low < high else (0, 100)
    config = {"min": low, "max": high, "step": step if step > 0 else 1, "format": "number", "currency": "EUR",
              "show_value": True, "randomize": False, "start": None, "rows": config_rows}
    return b.item(block, "slider", code, texts, config, mode)


def stand_in(b: Builder, block: dict[str, Any], code: str, question: Labels, kind_name: str) -> dict[str, Any]:
    """A question of a type Askurious has nothing near to: a text element with its wording, marked "angepasst"."""
    item = info(b, block, code, question)
    b.note(de_en("Den Typ „{kind}“ gibt es hier nicht; als Text mit dem Originalwortlaut übernommen (angepasst).",
                 "The type “{kind}” does not exist here; carried over as a text with the original wording (adapted).",
                 kind=kind_name), item=item)
    return item


def adapted(b: Builder, item: dict[str, Any], kind_name: str, what: str) -> None:
    """The element stands for a question type of another kind: say what is different."""
    b.note(de_en("Typ „{kind}“ als {what} übernommen (angepasst).", "Type “{kind}” carried over as {what} (adapted).",
                 kind=kind_name, what=what), item=item)
