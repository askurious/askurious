"""The long formats of the data (app/export.py): one row per shown alternative (choice tasks, vignettes) and the
tables of loops."""
import csv
import io
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from app import export

Node = dict[str, Any]  # a node of the flow (a loop)


def long_csv(survey: Any, item: Any, include_incomplete: bool = False, separator: str = "comma",
             sources: Any = ("real",), drop_speeders: bool = False) -> str:
    """Long format (item types with long_export): one row per response and shown alternative for choice
    models, e.g. conjoint: response x task x alternative (+ "none"); one row per marker for a map. drop_speeders: without the
    participations the data file marks as speeders (same median, same threshold)."""
    return _long(survey, item.kind.long_columns(item), lambda r: item.kind.long_rows(item, r), include_incomplete,
                 separator, sources, drop_speeders)


def vignettes_long_csv(survey: Any, node: Any, include_incomplete: bool = False, separator: str = "comma",
                       sources: Any = ("real",), drop_speeders: bool = False, open_answers: bool = True) -> str:
    """Long format of a vignette loop (app/vignettes.py): one row per person and vignette shown. open_answers=False
    (a public package without the tick): without the columns of open answers, as data.csv leaves them out."""
    from app import vignettes

    hidden: set[str] = set()
    if not open_answers:
        for it in vignettes._answer_items(survey, node):
            hidden.update(export.open_item_columns(it))
        from app import external

        hidden.update(f"{n['code']}_{v['name']}" for n in external.in_loop(node) for v in external.values(n)
                      if v.get("kind") == "text")
        from app import webservice

        hidden.update(f"{n['code']}_{v['name']}" for n in webservice.in_loop(node) for v in webservice.values(n)
                      if v.get("kind") == "text")
    return _long(survey, vignettes.long_columns(survey, node), lambda r: vignettes.long_rows(survey, node, r),
                 include_incomplete, separator, sources, drop_speeders, hidden)


def loop_long_nodes(survey: Any) -> list[Any]:
    """The loops with a long format of their own: every loop with a table except vignette loops (those have theirs,
    vignettes_long_csv), in flow order."""
    from app import vignettes

    return [n for n in loop_tables(survey) if not vignettes.is_vignettes(n)]


def _loop_answer_items(survey: Any, node: Any) -> list[Any]:
    from app import loops

    return [it for b in loops.blocks_in(survey, node) for it in b.items if it.kind.collects_answer]


def loop_long_columns(survey: Any, node: Node) -> list[str]:
    """position (of the pass for this person), zeile (number of the table row, as the suffix _n of the data file),
    every column of the table in the default language, then the answer columns of the loop's questions and what its
    external sections handed back, without the suffix. A table column named like another column gets _2, _3 …"""
    from app import external

    cols = ["position", "zeile"]
    from app import webservice

    answers = ([c for it in _loop_answer_items(survey, node) for c, _ in it.kind.export_columns(it)]
               + external.long_columns(node) + webservice.long_columns(node))
    taken = {"resp_id", "source", *cols, *answers}
    for c in node.get("columns") or []:
        name, k = c["name"], 2
        while name in taken:
            name = f"{c['name']}_{k}"
            k += 1
        taken.add(name)
        cols.append(name)
    return cols + answers


def loop_long_rows(survey: Any, node: Node, response: Any) -> Iterator[list[Any]]:
    """One row per pass the person went through, in the order shown (`<code>_order` of the data file): position,
    row number, the row's values, the answers given in that pass. A row taken out of the table since keeps its
    answers, with "?" as row number and empty values."""
    from app import loops

    loop = loops.config_node(node)
    columns = loop["columns"]
    default = survey.default_language
    by_id = {r["id"]: r for r in loop["rows"]}
    shown = ((response.layout or {}).get("loops") or {}).get(node["id"]) or []
    items = _loop_answer_items(survey, node)
    answers = response.answers or {}
    from app import external, webservice

    sections = external.long_columns(node)
    services = webservice.long_columns(node)
    for pos, rid in enumerate(shown, start=1):
        row = by_id.get(rid)
        line = [pos, loops.row_number(loop, rid) or "?"]
        line += [loops.value(loop, row, c, default, default) if row else "" for c in columns]
        for it in items:
            answer = answers.get(f"{it.id}#{rid}")
            values = {**it.kind.export_values(it, answer), **it.kind.export_response_values(it, answer, response)}
            line += [values.get(c) for c, _ in it.kind.export_columns(it)]
        returned = external.long_values(node, response, rid)
        line += [returned.get(c) for c in sections]
        called = webservice.long_values(node, response, rid)
        line += [called.get(c) for c in services]
        yield line


def loop_long_csv(survey: Any, node: Node, include_incomplete: bool = False, separator: str = "comma",
                  sources: Any = ("real",), drop_speeders: bool = False, open_answers: bool = True) -> str:
    """Long format of a loop (not a vignette loop): one row per person and pass. open_answers=False (a public
    package without the tick): without the columns of open answers, as data.csv leaves them out."""
    hidden: set[str] = set()
    if not open_answers:
        for it in _loop_answer_items(survey, node):
            hidden.update(export.open_item_columns(it))
        from app import external

        hidden.update(f"{n['code']}_{v['name']}" for n in external.in_loop(node) for v in external.values(n)
                      if v.get("kind") == "text")
        from app import webservice

        hidden.update(f"{n['code']}_{v['name']}" for n in webservice.in_loop(node) for v in webservice.values(n)
                      if v.get("kind") == "text")
    return _long(survey, loop_long_columns(survey, node), lambda r: loop_long_rows(survey, node, r),
                 include_incomplete, separator, sources, drop_speeders, hidden)


def loop_table_name(loop: Node) -> str:
    """The file name of a loop's table in the packages (Zenodo, pre-registration) and in the codebook's note."""
    return f"{loop['code']}_table.csv"


def loop_table_rows(survey: Any, loop: Node, languages: bool = True) -> list[list[Any]]:
    """The table of a loop node as [header, row, ...]: one row per pass,
    "zeile" first (the number of the suffix _n and of <code>_order), then every column in table order, the
    internal ones too, in the default language. A current plan adds "im_plan" (0/1) and "deck" (D-optimal subset,
    app/loop_plan.py), a vignette loop "deck"; every further language adds the visible columns as <name>_<lang>,
    empty where nothing is translated (decisions.md, "Schleifentabelle als eigene Datei", 2026-10-08).
    languages=False: without the translations (the copy button of the Export tab)."""
    from app import loop_plan, loops, vignettes

    default = survey.default_language
    columns = loop.get("columns") or []
    rows = loop.get("rows") or []
    others = [lg for lg in survey.languages if lg != default] if languages else []
    shown = [c for c in columns if not c.get("hidden")]
    decks: list[Any] = []
    plan = vignettes.is_vignettes(loop)
    if plan:
        decks = (loop.get("plan") or {}).get("decks_rows") or [] if vignettes.plan_current(survey, loop) else []
    elif loop.get("mode") == "plan" and loop_plan.current(survey, loop):
        decks = loop_plan.settings(loop).get("decks_rows") or []
    deck_of = {rid: n for n, deck in enumerate(decks, start=1) for rid in deck}
    head = ["zeile"] + [c["name"] for c in columns]
    if decks and not plan:
        head.append("im_plan")
    if decks:
        head.append("deck")
    head += [f"{c['name']}_{lg}" for lg in others for c in shown]
    seen: set[str] = set()  # a column named like one of these (zeile, deck, kurz_en): the later one gets _2, _3 …
    for i, name in enumerate(head):
        n, unique = 1, name
        while unique in seen:
            n += 1
            unique = f"{name}_{n}"
        head[i] = unique
        seen.add(unique)
    out: list[list[Any]] = [head]
    for n, row in enumerate(rows, start=1):
        line: list[Any] = [n] + [loops.value(loop, row, c, default, default) for c in columns]
        if decks and not plan:
            line.append(1 if row["id"] in deck_of else 0)
        if decks:
            line.append(deck_of.get(row["id"], ""))
        line += [(row.get("values") or {}).get(c["id"], {}).get(lg, "") for lg in others for c in shown]
        out.append(line)
    return out


def loop_table_csv(survey: Any, loop: Node, separator: str = "comma") -> str:
    """loop_table_rows() as CSV in the writing of the data and the codebook (UTF-8 with BOM, CRLF)."""
    buf = io.StringIO()
    buf.write("﻿")
    writer = csv.writer(buf, delimiter=";" if separator == "semicolon" else ",", lineterminator="\r\n")
    for row in loop_table_rows(survey, loop):
        writer.writerow([export.safe_text(v) for v in row])
    return buf.getvalue()


def loop_table_tsv(survey: Any, loop: Node) -> str:
    """loop_table_rows() without the translations as tab separated text, as Excel puts cells on the clipboard: pastes
    into Excel and Word as a table whatever the separator of the CSV files (decisions.md, "Schleifentabelle
    auffindbar", 2026-10-10)."""
    def cell(v: Any) -> str:
        v = str(v)
        return '"' + v.replace('"', '""') + '"' if any(ch in v for ch in '\t\n\r"') else v

    return "".join("\t".join(cell(export.safe_text(v)) for v in row) + "\r\n"
                   for row in loop_table_rows(survey, loop, languages=False))


def loop_tables(survey: Any) -> list[Any]:
    """The loop nodes with a table to export, in flow order."""
    from app import loops

    return [n for n in loops.nodes(survey) if n.get("columns") and n.get("rows")]


def long_pool(survey: Any, include_incomplete: bool = False, sources: Any = ("real",), drop_speeders: bool = False, *,
              responses: Any = None) -> list[tuple[int, Any]]:
    """[(resp_id, response)] of the long formats: resp_id counts the whole pool, so it stays the same with and
    without the speeders."""
    from app import quality

    pool = responses if responses is not None else export._responses(survey, include_incomplete, sources)
    # both read only where drop_speeders is set
    speed: Any = export.Speed(survey, sources, responses=pool) if drop_speeders else None
    patterns: Any = quality.context(survey, export._items(survey), pool) if drop_speeders else None
    out = []
    for n, r in enumerate(pool, start=1):
        if drop_speeders and (speed.speeder(r)
                              or quality.request_values(survey, r, patterns)["qc_flags"] >= patterns["rules"]["min"]):
            continue  # marked by quality control, as qc_marked in the data file
        out.append((n, r))
    return out


def _long(survey: Any, columns: Iterable[str], rows_of: Callable[[Any], Iterable[Any]], include_incomplete: bool,
          separator: str, sources: Any, drop_speeders: bool, hidden: Iterable[str] = ()) -> str:
    semicolon = separator == "semicolon"
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=";" if semicolon else ",", lineterminator="\r\n")
    columns = list(columns)
    keep = [i for i, c in enumerate(columns) if c not in hidden]  # hidden: columns a public file leaves out
    writer.writerow(["resp_id", "source"] + [columns[i] for i in keep])
    for n, r in long_pool(survey, include_incomplete, sources, drop_speeders):
        for row in rows_of(r):
            row = list(row)
            writer.writerow([n, r.source] + [export._cell(row[i], semicolon) for i in keep])
    return buf.getvalue()
