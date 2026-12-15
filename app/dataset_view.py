"""The page "Datensatz ansehen" (surveys/dataset.html, app/surveys/dataset.py): the data set of a data pool as a table
in the browser, the same columns and rows the CSV download has (export.data_table), page by page.

What the page shows is computed once per data pool and state of the data (results_store.fingerprint: the
participations, the questionnaire, the quality rules and the program) and kept beside the results of the survey
(results_store, NAME), so that turning a page, searching or sorting reads the kept table instead of every
participation again. Like the export table (app/export_tables.py) the file lives at most an hour and a deletion removes
it at once (results_store.forget_files, export_tables.forget). Only the
roles that may download the data set see it (from "Bearbeiten" on, surveys.base.DATA_GET_ENDPOINTS), and the access
log writes it down once per person, survey and day (audit.DAILY).

Concept "Einsehen des aktuellen Datensatzes" (Ralf, 2026-12-15, E1 to E12 as recommended)."""
import re

from app import export, results_store, vignette_positions
from app.lang import de_en

PER_PAGE = (10, 20, 50)
# the file of the kept table (results_store._path): named like the export tables, so that it shares their life:
# removed after an hour by the housekeeping and at once by a deletion (export_tables.sweep and forget)
NAME = "export-table-dataset"
FORMAT = 1
_PAIR = re.compile(r"\s*([^=;]+?)\s*=\s*(.+?)\s*")  # "1 = stimme gar nicht zu", "w = weiblich" of the codebook


def key(survey, pool, scales=False, standard=False):
    """What the kept table is computed from: the fingerprint of the results store plus what the export adds."""
    return f"{results_store.fingerprint(survey, pool)}:{FORMAT}:{int(bool(scales))}:{int(bool(standard))}"


def kept(survey, pool, scales=False, standard=False):
    """The kept table of this data pool if it is still current, else None."""
    found = results_store.load(survey, key(survey, pool, scales, standard), pool, name=NAME)
    return found[0] if found is not None else None


def table(survey, pool, scales=False, standard=False):
    """The table of the data pool: kept, or built and kept. {"columns": [{name, label, group, num}], "groups":
    [{key, name}], "rows": [[value, ...]], "labels": {column: {code: label}}}."""
    found = kept(survey, pool, scales, standard)
    if found is not None:
        return found
    wanted = key(survey, pool, scales, standard)
    built = build(survey, pool, scales, standard)
    results_store.save(survey, wanted, built, pool, name=NAME, basis=lambda: key(survey, pool, scales, standard))
    return built


def build(survey, pool, scales=False, standard=False):
    """The table of the data pool as the CSV download has it, with the value labels of the codebook and the columns
    grouped by block."""
    cols, data = export.data_table(survey, include_incomplete=pool["all"], sources=pool["sources"],
                                   speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=scales,
                                   standard=standard)
    names = [c for c, _ in cols]
    rows = [[_plain(r.get(c)) for c in names] for r in data]
    group_of, groups = column_groups(survey, names)
    columns = [{"name": c, "label": str(label or ""), "group": group_of[c],
                "num": all(isinstance(r[i], (int, float)) and not isinstance(r[i], bool)
                           for r in rows if r[i] not in (None, ""))}
               for i, (c, label) in enumerate(cols)]
    return {"columns": columns, "groups": groups, "rows": rows,
            "labels": value_labels(survey, pool, names, scales, standard)}


def _plain(value):
    """A cell as the CSV writes it (export._cell): yes/no as 1/0, a whole float without ".0", the rest as text."""
    if value is None or isinstance(value, (int, str)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return int(value) if value.is_integer() and abs(value) < 1e15 else value
    return str(value)


def value_labels(survey, pool, names, scales=False, standard=False):
    """{column: {code: label}} from the codebook ("1 = stimme gar nicht zu; 2 = …"); a column whose list is no
    list of codes (a note, a range) has none."""
    base = export.columns(survey, scales=scales, sources=pool["sources"], standard=standard)
    book = vignette_positions.codebook(survey, export.codebook(
        survey, export.threshold(survey), True, pool["sources"], pool["drop"], scales, cols=base, standard=standard),
        None)
    wanted, out = set(names), {}
    for row in book:
        if row[0] not in wanted or not row[3]:
            continue
        found = [_PAIR.fullmatch(part) for part in str(row[3]).split(";")]
        if found and all(found):
            out[row[0]] = {f.group(1): f.group(2) for f in found}
    return out


def column_groups(survey, names):
    """({column: group key}, [{key, name}]): the columns of a block's elements (with their loop and option suffixes)
    in the block's group; the columns before the first question ("Kenndaten": id, status, times, quality) and the
    rest after them (scale scores, model columns, standard variables) in groups of their own. Empty groups are left
    out, the order is that of the data set."""
    owner, titles = {}, {}
    for n, block in enumerate(survey.blocks, 1):
        titles[f"b{block.id}"] = block.title() or de_en("Block {n}", "Block {n}", n=n)
        for item in block.items:
            for c, _ in item.kind.export_columns(item):
                owner[c] = f"b{block.id}"
    prefixes = sorted(owner, key=len, reverse=True)
    group_of, seen_question = {}, False
    for c in names:
        found = owner.get(c) or next((owner[p] for p in prefixes if c.startswith(p + "_")), None)
        if found is not None:
            seen_question = True
        group_of[c] = found or ("rest" if seen_question else "meta")
    titles["meta"] = de_en("Kenndaten", "Key data")
    titles["rest"] = de_en("Weitere Spalten", "Further columns")
    order = list(dict.fromkeys(group_of[c] for c in names))
    order = (["meta"] if "meta" in order else []) + [g for g in order if g not in ("meta", "rest")] \
        + (["rest"] if "rest" in order else [])
    return group_of, [{"key": g, "name": titles[g]} for g in order]


def shown(value, labels):
    """A value as the table shows it: its label where the codebook has one, else as it is; None when empty."""
    if value in (None, ""):
        return None
    if labels:
        return labels.get(str(value), labels.get(_code(value), value))
    return value


def _code(value):
    """1.0 as "1": the codes of the codebook are written without decimals."""
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _sort_key(value):
    """Numbers before texts, both before empty cells (empty last in both directions, see page)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (0, value, "")
    return (1, 0, str(value).casefold())


def page(found, query="", sort=None, desc=False, number=1, per=20, labels=True):
    """One page of the table: the rows that contain `query` (in a code or a label, any case), sorted by the column
    `sort`, as the page shows them. {"columns", "groups", "rows": [{"n", "cells"}], "total", "matched", "page",
    "pages", "per"}; "n" is the row's place in the whole table (1 = first)."""
    per = per if per in PER_PAGE else 20
    names = [c["name"] for c in found["columns"]]
    every = [found["labels"].get(c) for c in names]
    books = every if labels else [None] * len(names)
    rows = list(enumerate(found["rows"], 1))
    needle = (query or "").strip().casefold()
    if needle:
        rows = [(n, r) for n, r in rows if any(
            needle in str(v).casefold() or (b is not None and needle in str(shown(v, b)).casefold())
            for v, b in zip(r, every, strict=True) if v not in (None, ""))]
    if sort in names:
        i = names.index(sort)
        filled = [x for x in rows if x[1][i] not in (None, "")]
        empty = [x for x in rows if x[1][i] in (None, "")]
        filled.sort(key=lambda x: _sort_key(x[1][i]), reverse=bool(desc))
        rows = filled + empty
    pages = max(1, -(-len(rows) // per))
    number = min(max(1, number), pages)
    part = rows[(number - 1) * per:number * per]
    return {"columns": found["columns"], "groups": found["groups"],
            "rows": [{"n": n, "cells": [shown(v, b) for v, b in zip(r, books, strict=True)]} for n, r in part],
            "total": len(found["rows"]), "matched": len(rows), "page": number, "pages": pages, "per": per}
