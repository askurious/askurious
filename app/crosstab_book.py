"""The cross tables of a survey as a book of tables ("Kreuztabellen mit Signifikanz (Tabellenband)", decisions E4.1 to
E4.9): every question of the results in the rows, the columns "Gesamt" and the groups of up to three group variables
side by side, each group with its significance letter (app/column_letters.py).

The rows of a question by its kind (E4.8): single choice and categories with one category per answer (nominal) the base
n and per answer the count and the column percentage; ordered answers the same and the median; multiple choice and
categories with several per answer per option the persons asked ("gefragt", those who saw the option and answered the
question), the count and the percentage; numbers and scale scores n, M and SD. Under a row of percentages, medians or
means a row "signifikant höher als" names, per cell, the columns of the same group variable it lies significantly
above. A group with fewer than compare.MIN_GROUP answers keeps its counts, without percentages, means or letters (E4.7);
"Gesamt" has no letter. Weighted, the percentages, M and SD are weighted and the counts stay counts; there are no letters
then (E4.6).

model() builds the tables from the comparisons of app/compare.py (already with their letters, compare.with_letters) as
plain rows, the same for the Excel file (workbook: a sheet of contents and notes, a sheet with all group variables side
by side when there are several, and one sheet per group variable; app/xlsx.py) and the request of the interface
(api_queries.crosstabs). Plain Python: no web, no database."""
from collections.abc import Mapping, Sequence
from typing import Any

from app import column_letters as cl
from app import xlsx
from app.lang import de_en

Block = dict[str, Any]
Row = dict[str, Any]  # {"kind", "label", "value", "cells": [one value per column]}
Key = tuple[Any, ...]

COUNTED = ("base", "asked", "count", "n")  # rows of numbers of answers or persons (a small cell rule may hide them)


def _key(b: Mapping[str, Any]) -> Key:
    return b["kind"], b.get("code"), b.get("pass"), b.get("sub"), bool(b.get("coding"))


def _by_key(blocks: Sequence[Block] | None) -> dict[Key, Block]:
    return {_key(b): b for b in blocks or []}


class _Column:
    """One column of a table: "Gesamt" or a group of a group variable, with where to find its blocks."""

    def __init__(self, label: str, letter: str = "", code: str | None = None, var: int | None = None,
                 few: bool = False, n: int | None = None) -> None:
        self.label, self.letter, self.code, self.var, self.few, self.n = label, letter, code, var, few, n

    def describe(self) -> dict[str, Any]:
        return {"label": self.label, "letter": self.letter, "group": self.code, "variable": self.var,
                "few": self.few, "n": self.n}


def _columns(variables: Sequence[Mapping[str, Any]], offsets: Sequence[int]) -> list[_Column]:
    cols = [_Column(de_en("Gesamt", "Total"))]
    for v, (var, start) in enumerate(zip(variables, offsets, strict=True)):
        for n, g in enumerate(var.get("groups") or []):
            cols.append(_Column(g["label"], cl.letter(start + n), str(g["code"]), v, bool(g.get("few")), g.get("n")))
    return cols


def _letters_of(var: Mapping[str, Any], start: int) -> dict[str, str]:
    return cl.names_of([str(g["code"]) for g in var.get("groups") or []], start)


class _Cell:
    """Where the values of one column come from for one block: the block and the index of the group in it."""

    def __init__(self, block: Block | None, index: int | None, few: bool, names: Mapping[str, str], percent: int) -> None:
        self.block, self.index, self.few, self.names, self.percent = block, index, few, names, percent

    def ok(self) -> bool:
        return self.block is not None and self.index is not None

    def shown(self) -> bool:  # percentages, means and letters only for groups shown on their own
        return self.ok() and not self.few

    def letters(self, pairs: Sequence[Any] | None, code: str | None) -> str:
        if not self.shown() or not pairs or code is None:
            return ""
        return cl.letters(pairs, self.names, self.percent).get(code, "")


def _locate(col: _Column, blocks: Mapping[Key, Block], few_blocks: Mapping[Key, Block], key: Key,
            names: Mapping[str, str], percent: int) -> _Cell:
    if col.var is None:  # "Gesamt": the one group of the totals
        found = blocks.get(key)
        return _Cell(found, 0 if found is not None and found.get("groups") else None, False, {}, percent)
    found = (few_blocks if col.few else blocks).get(key)
    codes = [str(c) for c, _ in (found or {}).get("groups") or []]
    return _Cell(found, codes.index(col.code) if col.code in codes else None, col.few, names, percent)


def _pct(share: Any) -> float | None:
    return None if share is None else round(100 * share, 1)


def _num(value: Any, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def _with_letters(rows: list[Row], label: str, values: list[str]) -> None:
    if any(values):
        rows.append({"kind": "letters", "label": label, "value": None, "cells": values})


def _higher() -> str:
    return de_en("signifikant höher als", "significantly higher than")


def _nominal(cells: Sequence[_Cell], cols: Sequence[_Column], master: Block) -> list[Row]:
    rows: list[Row] = [{"kind": "base", "label": de_en("Basis (n)", "Base (n)"), "value": None,
                        "cells": [c.block["n"][c.index] if c.ok() else None for c in cells]}]  # type: ignore[index]
    for line in master.get("rows") or []:
        found = [next((r for r in (c.block or {}).get("rows") or [] if r["value"] == line["value"]), None)
                 if c.ok() else None for c in cells]
        rows.append({"kind": "count", "label": line["label"], "value": line["value"],
                     "cells": [(r["cells"][c.index] if r else 0) if c.ok() else None for c, r in zip(cells, found, strict=True)]})
        rows.append({"kind": "share", "label": "%", "value": line["value"],
                     "cells": [(_pct(r["shares"][c.index]) if r else 0.0) if c.shown() else None
                               for c, r in zip(cells, found, strict=True)]})
        _with_letters(rows, _higher(), [c.letters(r.get("pairs") if r else None, col.code)
                                        for c, r, col in zip(cells, found, cols, strict=True)])
    return rows


def _multi(cells: Sequence[_Cell], cols: Sequence[_Column], master: Block) -> list[Row]:
    rows: list[Row] = []
    asked: list[list[Any]] = []
    for line in master.get("rows") or []:
        found = [next((r for r in (c.block or {}).get("rows") or [] if r["value"] == line["value"]), None)
                 if c.ok() else None for c in cells]
        asked.append([(r["base"][c.index] if r else None) if c.ok() else None for c, r in zip(cells, found, strict=True)])
        rows.append({"kind": "asked", "label": de_en("{o}: gefragt", "{o}: asked", o=line["label"]), "value": line["value"],
                     "cells": asked[-1]})
        rows.append({"kind": "count", "label": line["label"], "value": line["value"],
                     "cells": [(r["cells"][c.index] if r else 0) if c.ok() else None for c, r in zip(cells, found, strict=True)]})
        rows.append({"kind": "share", "label": "%", "value": line["value"],
                     "cells": [(_pct(r["shares"][c.index]) if r else 0.0) if c.shown() else None
                               for c, r in zip(cells, found, strict=True)]})
        _with_letters(rows, _higher(), [c.letters(r.get("pairs") if r else None, col.code)
                                        for c, r, col in zip(cells, found, cols, strict=True)])
    if asked and all(a == asked[0] for a in asked):  # the same persons asked for every option: one row of the base
        rows = [r for r in rows if r["kind"] != "asked"]
        rows.insert(0, {"kind": "asked", "label": de_en("Basis: gefragt", "Base: asked"), "value": None,
                        "cells": asked[0]})
    return rows


def _ordinal(cells: Sequence[_Cell], cols: Sequence[_Column], master: Block) -> list[Row]:
    per = [c.block["per"][c.index] if c.ok() else None for c in cells]  # type: ignore[index]
    rows: list[Row] = [{"kind": "base", "label": de_en("Basis (n)", "Base (n)"), "value": None,
                        "cells": [p["n"] if p else None for p in per]}]
    for lv in master.get("levels") or []:
        value = lv["value"]
        label = f"{value} {lv['label']}".strip() if lv.get("label") else str(value)
        rows.append({"kind": "count", "label": label, "value": value,
                     "cells": [(p.get("counts") or {}).get(value, 0) if p else None for p in per]})
        rows.append({"kind": "share", "label": "%", "value": value,
                     "cells": [_pct((p.get("shares") or {}).get(value) or 0) if p and c.shown() else None
                               for c, p in zip(cells, per, strict=True)]})
        _with_letters(rows, _higher(), [c.letters(((c.block or {}).get("level_pairs") or {}).get(value), col.code)
                                        for c, col in zip(cells, cols, strict=True)])
    rows.append({"kind": "median", "label": de_en("Median", "Median"), "value": None,
                 "cells": [p.get("median") if p and c.shown() else None for c, p in zip(cells, per, strict=True)]})
    _with_letters(rows, _higher(), [c.letters((c.block or {}).get("pairs"), col.code)
                                    for c, col in zip(cells, cols, strict=True)])
    return rows


def _metric(cells: Sequence[_Cell], cols: Sequence[_Column], master: Block) -> list[Row]:
    per = [c.block["per"][c.index] if c.ok() else None for c in cells]  # type: ignore[index]
    rows: list[Row] = [
        {"kind": "n", "label": "n", "value": None, "cells": [p["n"] if p else None for p in per]},
        {"kind": "mean", "label": "M", "value": None,
         "cells": [_num(p["mean"]) if p and c.shown() else None for c, p in zip(cells, per, strict=True)]}]
    _with_letters(rows, _higher(), [c.letters((c.block or {}).get("pairs"), col.code)
                                    for c, col in zip(cells, cols, strict=True)])
    rows.append({"kind": "sd", "label": "SD", "value": None,
                 "cells": [_num(p["sd"]) if p and c.shown() else None for c, p in zip(cells, per, strict=True)]})
    return rows


KINDS = {"nominal": _nominal, "multi": _multi, "ordinal": _ordinal, "metric": _metric, "scale": _metric}


def _whole(rows: list[Row]) -> list[Row]:
    """Counts as whole numbers (they are numbers of answers, summed as floats by group_tests.count)."""
    for row in rows:
        if row["kind"] in COUNTED:
            row["cells"] = [int(v) if isinstance(v, float) and v.is_integer() else v for v in row["cells"]]
    return rows


def _block_head(b: Block, several: bool) -> str:
    if b.get("coding"):
        return de_en("Kategorien", "Categories") + (f" · {b.get('code')}" if b.get("code") else "")
    if b["kind"] == "scale":
        return str(b.get("label") or "")
    if b["kind"] == "multi":
        return f"_{b['pass']}" if b.get("pass") else ""
    return f"{b.get('code')} {b.get('label') or ''}".strip() if several else ""


def _tables(items: Sequence[Mapping[str, Any]], total: Mapping[int, Sequence[Block]],
            variables: Sequence[Mapping[str, Any]], cols: Sequence[_Column], names: Sequence[Mapping[str, str]],
            percent: int) -> list[dict[str, Any]]:
    out = []
    for entry in items:
        masters = list(total.get(entry["item_id"]) or [])
        if not masters:
            continue
        per_var = [(_by_key((v.get("items") or {}).get(entry["item_id"])), _by_key((v.get("few_items") or {}).get(entry["item_id"])))
                   for v in variables]
        blocks = []
        for master in masters:
            if master["kind"] not in KINDS:  # a sensitive question (kind "rrt"): an estimate per group, no cross table
                continue
            key = _key(master)
            cells = [_locate(col, _by_key([master]) if col.var is None else per_var[col.var][0],
                             {} if col.var is None else per_var[col.var][1], key,
                             names[col.var] if col.var is not None else {}, percent) for col in cols]
            blocks.append({"kind": master["kind"], "code": master.get("code"), "pass": master.get("pass"),
                           "head": _block_head(master, len(masters) > 1),
                           "rows": _whole(KINDS[master["kind"]](cells, cols, master))})
        out.append({"item_id": entry["item_id"], "code": entry["code"], "question": entry["question"], "blocks": blocks})
    return out


def notes(percent: int, weighted: bool, lettered: bool, min_group: int) -> list[str]:
    """The notes of the tables: test, correction, level (E4.4), weighting (E4.6), small groups (E4.7), bases."""
    out = [de_en("Spalte „Gesamt“: alle Teilnahmen des Datenpools, auch ohne Zuordnung zu einer Gruppe; sie hat keinen "
                 "Buchstaben und wird nicht getestet.",
                 "Column “Total”: all participations of the data pool, also those without a group; it has no letter "
                 "and is not tested.")]
    if weighted:
        out.append(de_en("Gewichtet: Prozente, Mediane, M und SD mit den Gewichten, die Anzahlen (n) ungewichtet. "
                         "Signifikanzbuchstaben gibt es nur in der ungewichteten Ansicht, weil die Tests ungewichtete "
                         "Daten brauchen.",
                         "Weighted: percentages, medians, M and SD with the weights, the counts (n) unweighted. "
                         "Significance letters are given in the unweighted view only, because the tests need unweighted "
                         "data."))
    else:
        out.append(de_en("Signifikanzbuchstaben: Jede Gruppe hat einen Buchstaben; ein Buchstabe in der Zeile "
                         "„signifikant höher als“ nennt die Gruppen derselben Gruppenvariable, über denen der Wert "
                         "darüber signifikant liegt (zweiseitig, Niveau {p} %). Prozente: z-Test für zwei Anteile; "
                         "Mittelwerte: Welch-t-Test; Median geordneter Antworten: Mann-Whitney-U. Die p-Werte der "
                         "Paarvergleiche einer Zeile sind nach Holm (1979) korrigiert.",
                         "Significance letters: every group has a letter; a letter in the row “significantly higher "
                         "than” names the groups of the same group variable that the value above lies significantly "
                         "above (two-sided, level {p}%). Percentages: z test of two proportions; means: Welch's t-test; "
                         "median of ordered answers: Mann-Whitney U. The p values of the pairwise comparisons of a row "
                         "are adjusted after Holm (1979).", p=percent))
        if not lettered:
            out.append(de_en("Kein Paarvergleich ergab hier einen Unterschied, oder es gab keine zwei Gruppen zum "
                             "Vergleichen.", "No pairwise comparison showed a difference here, or there were no two "
                             "groups to compare."))
    out.append(de_en("Gruppen mit weniger als {n} Antworten: nur Anzahlen, keine Prozente, Mittelwerte oder Tests.",
                     "Groups with fewer than {n} answers: counts only, no percentages, means or tests.", n=min_group))
    out.append(de_en("Mehrfachauswahl: Basis jeder Option sind alle, die sie gesehen und die Frage beantwortet haben "
                     "(gefragt).", "Multiple choice: the base of every option is everyone who saw it and answered the "
                     "question (asked)."))
    return out


def model(items: Sequence[Mapping[str, Any]], total: Mapping[int, Sequence[Block]],
          variables: Sequence[Mapping[str, Any]], percent: int, weighted: bool = False) -> dict[str, Any]:
    """The cross tables of the questions `items` ([{"item_id", "code", "question"}] in the order of the results) by the
    group variables side by side. total: {item id: blocks} over all rows (compare.totals); variables: per group
    variable {"key", "title", "code", "groups" (compare.compute), "items" (its blocks), "few_items" (the blocks of its
    small groups, counts only)}. Returns {"columns", "variables" (with their first column and width), "tables"}."""
    offsets, start = [], 0
    for var in variables:
        offsets.append(start)
        start += len(var.get("groups") or [])
    cols = _columns(variables, offsets)
    names = [_letters_of(var, s) for var, s in zip(variables, offsets, strict=True)]
    tables = _tables(items, total, variables, cols, names, percent)
    lettered = any(r["kind"] == "letters" for t in tables for b in t["blocks"] for r in b["rows"])
    heads, first = [], 1
    for var in variables:
        width = len(var.get("groups") or [])
        heads.append({"key": var.get("key"), "title": var.get("title"), "code": var.get("code"), "first": first,
                      "width": width, "compared": not var.get("too_few")})
        first += width
    return {"columns": [c.describe() for c in cols], "variables": heads, "tables": tables, "level": percent,
            "weighted": weighted, "lettered": lettered}


# --- the Excel file -----------------------------------------------------------------------------------------------

def _sheet(name: str, title: str, book: Mapping[str, Any], lines: Sequence[str]) -> tuple[Any, ...]:
    """One sheet of the tables: the title, the notes, three rows of heads (group variables, groups, letters) and the
    tables, a head row per question."""
    cols = book["columns"]
    width = len(cols) + 1
    rows: list[list[Any]] = [[line] for line in lines] + [[""]]
    styles: dict[int, int] = {1: xlsx.TITLE}
    merge = [f"A{r}:{xlsx.column(width - 1)}{r}" for r in range(2, len(lines) + 2)] if width > 1 else []
    head = len(rows) + 2  # the row of the first head: the title is row 1
    top: list[Any] = ["", ""] + [""] * (len(cols) - 1)
    for v in book["variables"]:
        top[v["first"] + 1] = f"{v['code']}: {v['title']}" if v.get("code") else v["title"]
        if v["width"] > 1:
            merge.append(f"{xlsx.column(v['first'] + 1)}{head}:{xlsx.column(v['first'] + v['width'])}{head}")
    rows.append(top)
    rows.append([""] + [c["label"] + (f" (n = {c['n']})" if c.get("few") else "") for c in cols])
    rows.append([""] + [f"({c['letter']})" if c["letter"] else "" for c in cols])
    styles.update({head: xlsx.HEADER, head + 1: xlsx.HEADER, head + 2: xlsx.HEADER})
    for table in book["tables"]:
        rows.append([""])
        rows.append([f"{table['code']}: {table['question']}"])
        styles[len(rows) + 1] = xlsx.HEADER
        merge.append(f"A{len(rows) + 1}:{xlsx.column(width - 1)}{len(rows) + 1}")
        for b in table["blocks"]:
            if b["head"]:
                rows.append([b["head"]])
                styles[len(rows) + 1] = xlsx.HEADER
            rows += [[r["label"], *r["cells"]] for r in b["rows"]]
    return (name, [title], rows, [48] + [14] * len(cols),
            {"page": True, "styles": styles, "merge": merge, "heights": {1: 24}})


def workbook(title: str, basis: Sequence[str], sheets: Sequence[tuple[str, Mapping[str, Any]]],
             note_lines: Sequence[str]) -> bytes:
    """The Excel file: a sheet "Inhalt" with the data basis, the notes and the contents (each entry jumps to its sheet),
    then the sheets of tables (name, model)."""
    contents = de_en("Inhalt", "Contents")
    rows: list[list[Any]] = [[line] for line in basis] + [[""]] + [[line] for line in note_lines] + [[""]]
    rows.append([de_en("Blatt", "Sheet"), de_en("Gruppenvariablen", "Group variables")])
    start = len(rows) + 1
    names = [n for n, _ in sheets]
    for name, book in sheets:
        rows.append([name, "; ".join(f"{v['code']}: {v['title']}" if v.get("code") else str(v["title"])
                                     for v in book["variables"])])
    styles = {1: xlsx.TITLE, start: xlsx.HEADER}
    links = {f"A{start + 1 + i}": n for i, n in enumerate(names)}
    merge = [f"A{r}:B{r}" for r in range(2, start - 1)]
    first = (contents, [title], rows, [34, 110], {"page": True, "styles": styles, "links": links, "merge": merge,
                                                 "heights": {1: 24}})
    return xlsx.workbook([first] + [_sheet(name, title, book, note_lines) for name, book in sheets])
