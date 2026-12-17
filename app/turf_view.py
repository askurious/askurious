"""Reach (TURF) on the results: what the section of a MaxDiff analysis and the dialog of a multiple choice question
show, their saved scenarios, the CSV and the Word tables (the computation: app/turf.py).

MaxDiff ("Reichweite (TURF)" on the page of the analysis, below "Auswahl aus Aussagen"): on the kept draws of the
current HB estimate (simulator.turf_section, simulator.hb_result), with the weighting and the segments of the page as the simulator uses them;
without a current HB estimate there are no persons to count, and the section says so. Multiple choice (a dialog under
the list of the question on the results page): reached = the person ticked at least one option of the selection,
among the persons who answered the question, weighted with the weights of the page.

The page sends the selection with GET (nothing stored): `turf` names the question, `turf_mode` (anchor / top / prob),
`turf_k` (top k), `turf_m` (size of the best selection), `turf_s` (own selection), `turf_fix` (held), `turf_ex`
(excluded), `turf_take` ("3,5,7": a selection becomes the own one), `turf_seg` (segment), `turf_load` (a saved
scenario). Nothing is computed until the page asks (the first view shows the form): a search over every combination
takes seconds.

Saved scenarios (MaxDiff) live in item.config["turf"] like those of the simulator (simulator.RESULT_KEYS leaves the key
out of the results cache, the HB key and the design lock): {"scenarios": [...], "prev": the list before the last
change}, statements by their ids."""
import csv
import io
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import numpy as np

from app import turf
from app.lang import de_en

KEY = "turf"
MAX_SCENARIOS = 20
NAME_LEN = 60
DEFAULT_SIZE = 3

MIAOULIS = ("Miaoulis, G., Free, V., & Parsons, H. (1990). TURF: A new planning approach for product line "
            "extensions. Marketing Research, 2(1), 28–40.")
KRIEGER = ("Krieger, A. M., & Green, P. E. (2000). TURF revisited: Enhancements to total unduplicated reach and "
           "frequency analysis. Marketing Research, 12(4), 30–36.")


# --- reading the form -------------------------------------------------------------------------------------------

def as_int(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _many(args: Any, name: str) -> list[Any]:
    if hasattr(args, "getlist"):
        return list(args.getlist(name))
    value = args.get(name)
    return list(value) if isinstance(value, list | tuple) else ([] if value is None else [value])


def _indices(values: Sequence[Any], n: int) -> list[int]:
    return sorted({i for i in (as_int(v) for v in values) if i is not None and 0 <= i < n})


def default_mode(anchored: bool) -> str:
    return "anchor" if anchored else "top"


def state(args: Any, n: int, anchored: bool, scenario: dict[str, Any] | None = None,
          ids: Sequence[str] = ()) -> dict[str, Any]:
    """The selection the page asks for (or a saved scenario, statements by id): mode, k, size m, own statements,
    held and excluded ones (indices)."""
    if scenario is not None:
        def pick(key: str) -> list[int]:
            return sorted({list(ids).index(x) for x in scenario.get(key) or [] if x in ids})
        mode, k, m = scenario.get("mode"), scenario.get("k"), scenario.get("m")
        own, fixed, excluded = pick("statements"), pick("fixed"), pick("excluded")
    else:
        mode, k, m = args.get("turf_mode"), as_int(args.get("turf_k")), as_int(args.get("turf_m"))
        own = _indices(_many(args, "turf_s"), n)
        fixed, excluded = _indices(_many(args, "turf_fix"), n), _indices(_many(args, "turf_ex"), n)
        take = str(args.get("turf_take") or "")
        if take:
            own = _indices(take.split(","), n)
    mode = mode if mode in turf.MODES and (mode != "anchor" or anchored) else default_mode(anchored)
    k = k if type(k) is int and turf.MIN_K <= k <= turf.MAX_K else turf.DEFAULT_K
    top = min(turf.MAX_SIZE, n) if n else 1
    m = m if type(m) is int and 1 <= m <= top else min(DEFAULT_SIZE, top)
    fixed = [i for i in fixed if i not in excluded]
    return {"mode": mode, "k": k, "m": m, "statements": own, "fixed": fixed, "excluded": excluded}


def params(st: dict[str, Any], item_id: Any) -> list[tuple[str, str]]:
    """The selection as address parameters (hidden fields of the save form and the CSV link)."""
    out = [("turf", str(item_id)), ("turf_mode", st["mode"]), ("turf_k", str(st["k"])), ("turf_m", str(st["m"]))]
    out += [("turf_s", str(i)) for i in st["statements"]]
    out += [("turf_fix", str(i)) for i in st["fixed"]] + [("turf_ex", str(i)) for i in st["excluded"]]
    return out


# --- numbers ----------------------------------------------------------------------------------------------------

def _number(value: float, places: int, lang: str | None) -> str:
    """A figure as units.number writes it (half up, German with a decimal comma and a dot between thousands, a minus
    sign), here without importing units, which sits in a cycle of imports (tests/platform/test_import_cycles.py)."""
    d = Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    text = f"{abs(d):,.{places}f}"
    if lang != "en":
        text = text.replace(",", " ").replace(".", ",").replace(" ", ".")
    return ("−" if d < 0 else "") + text


def _pct(x: float | None, lang: str | None = None) -> str | None:
    return None if x is None else _number(100 * float(x), 1, lang or "de")


def _freq(x: float | None, lang: str | None = None) -> str | None:
    return None if x is None else _number(float(x), 2, lang or "de")


def _shown(found: dict[str, Any], lang: str | None = None) -> dict[str, Any]:
    return {"reach": _pct(found["reach"], lang), "reach_lo": _pct(found["reach_lo"], lang),
            "reach_hi": _pct(found["reach_hi"], lang), "freq": _freq(found["freq"], lang),
            "freq_reached": _freq(found["freq_reached"], lang), "value": found["reach"], "lo": found["reach_lo"],
            "hi": found["reach_hi"], "freq_value": found["freq"],
            "width": _number(100 * float(found["reach"] or 0), 1, "en")}


# --- the computation --------------------------------------------------------------------------------------------

def compute(X: Any, labels: Sequence[str], st: dict[str, Any], weights: Sequence[float] | None = None,
            lang: str | None = None) -> dict[str, Any]:
    """Own selection, best selection of size m with the next best ones, and the ladder of the best selections of
    1 to 10 statements, over X (draws x persons x statements as turf.reached gives it); labels per statement."""
    n = X.shape[2]
    cols = turf.Columns(X, weights)
    out: dict[str, Any] = {"error": None, "own": None, "best": None, "near": [], "ladder": []}
    if not len(cols.M):
        out["error"] = de_en("Keine Person mit Gewicht: ohne Gewichtung ansehen.", "No person with a weight: view without weighting.")
        return out

    def named(selection: Sequence[int]) -> list[dict[str, Any]]:
        return [{"index": i, "label": labels[i] if i < len(labels) else str(i + 1)} for i in selection]

    if st["statements"]:
        out["own"] = {"items": named(st["statements"]), **_shown(turf.summary(X, st["statements"], weights), lang)}
    found = turf.best(cols, st["m"], st["fixed"], st["excluded"])
    if found is None:
        out["error"] = de_en("Die Größe passt nicht zu den festgehaltenen und ausgeschlossenen Aussagen.",
                             "The size does not fit the held and excluded statements.")
    else:
        top = found["found"][0][1]
        out["best"] = {"items": named(top), "take": ",".join(map(str, top)), "method": found["method"],
                       "combos": _number(found["combos"], 0, lang or "de"),
                       **_shown(turf.summary(X, top, weights), lang)}
        out["near"] = [{"items": named(s), "take": ",".join(map(str, s)),
                        **_shown(turf.summary(X, s, weights, draws=0), lang)} for s in turf.near(found["found"])]
    before = 0.0
    for step in turf.ladder(cols, st["fixed"], st["excluded"]):
        value = turf.summary(X, step["selection"], weights, draws=0)
        added = [i for i in step["selection"] if i not in (out["ladder"][-1]["selection"] if out["ladder"] else ())]
        reach = float(value["reach"] or 0)
        out["ladder"].append({"size": step["size"], "selection": step["selection"], "items": named(step["selection"]),
                              "added": named(added), "take": ",".join(map(str, step["selection"])),
                              "method": step["method"], "gain": _pct(reach - before, lang),
                              "gain_width": _number(100 * max(reach - before, 0.0), 1, "en"),
                              "base_width": _number(100 * before, 1, "en"), **_shown(value, lang)})
        before = reach
    out["steps"] = any(s["method"] == "steps" for s in out["ladder"]) or (out["best"] or {}).get("method") == "steps"
    out["persons"] = int(np.count_nonzero(np.asarray(weights, dtype=float))) if weights is not None else X.shape[1]
    out["n"] = n
    return out


# --- multiple choice ----------------------------------------------------------------------------------------------

def _tick(value: Any) -> float | None:
    if value in (0, 1, "0", "1", 0.0, 1.0) and not isinstance(value, bool):
        return float(value)
    return None


def multi_view(item: Any, labels: Sequence[str], rows: Sequence[dict[str, Any]], weights: Sequence[float] | None,
               args: Any, lang: str | None = None) -> dict[str, Any]:
    """The dialog of a multiple choice question: the labels of its options as text, rows of export.rows (with
    weights per row, or None); lang: how numbers are written."""
    options = [o for o in item.kind.options(item, None) if not o.get("missing")]  # "keine Angabe" reaches no one
    cols = [f"{item.code}_{o['code']}" for o in options]
    ticks = [[_tick(r.get(c)) for c in cols] for r in rows]
    X, kept = turf.ticks(ticks)
    own = str(args.get("turf") or "") == str(item.id)
    st = state(args if own else {}, len(options), False)
    st["mode"] = "ticks"
    out: dict[str, Any] = {"item_id": item.id, "kind": "multi", "state": st, "open": own, "result": None,
                           "options": [{"index": i, "label": label, "on": i in st["statements"],
                                        "fixed": i in st["fixed"], "excluded": i in st["excluded"]}
                                       for i, label in enumerate(labels)],
                           "sizes": list(range(1, min(turf.MAX_SIZE, len(options)) + 1)),
                           "max_size": turf.MAX_SIZE, "weighted": weights is not None, "persons": len(kept),
                           "params": params(st, item.id)}
    if own and kept:
        w = None if weights is None else [weights[n] for n in kept]
        out["result"] = compute(X, labels, st, w, lang)
    elif own:
        out["result"] = {"error": de_en("Niemand hat die Frage beantwortet.", "Nobody answered the question.")}
    return out


# --- saved scenarios (MaxDiff) ------------------------------------------------------------------------------------

def saved(item: Any) -> list[dict[str, Any]]:
    return list(((item.config or {}).get(KEY) or {}).get("scenarios") or [])


def can_undo(item: Any) -> bool:
    return ((item.config or {}).get(KEY) or {}).get("prev") is not None


def _store(item: Any, scenarios: list[dict[str, Any]]) -> None:
    item.config = {**(item.config or {}), KEY: {"scenarios": scenarios, "prev": saved(item)}}


def undo_last(item: Any) -> bool:
    box = (item.config or {}).get(KEY) or {}
    if box.get("prev") is None:
        return False
    item.config = {**item.config, KEY: {"scenarios": box["prev"], "prev": box.get("scenarios") or []}}
    return True


def clean(raw: Any) -> dict[str, Any]:
    """The saved scenarios of a survey file: only the known shape, never an error."""
    if not isinstance(raw, dict) or not isinstance(raw.get("scenarios"), list):
        return {"scenarios": [], "prev": None}
    out = []
    for s in raw["scenarios"][:MAX_SCENARIOS]:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not s["name"].strip():
            continue
        row: dict[str, Any] = {"name": s["name"].strip()[:NAME_LEN]}
        for key in ("statements", "fixed", "excluded"):
            row[key] = [x for x in s.get(key) or [] if isinstance(x, str)][:turf.MAX_SIZE * 6]
        row["mode"] = s.get("mode") if s.get("mode") in turf.MODES else "top"
        row["k"] = s["k"] if type(s.get("k")) is int and turf.MIN_K <= s["k"] <= turf.MAX_K else turf.DEFAULT_K
        row["m"] = s["m"] if type(s.get("m")) is int and 1 <= s["m"] <= turf.MAX_SIZE else DEFAULT_SIZE
        if type(s.get("segment")) is int and 1 <= s["segment"] <= 6:
            row["segment"] = s["segment"]
        out.append(row)
    return {"scenarios": out, "prev": None}


def save(item: Any, form: Any) -> tuple[int, None] | tuple[None, str]:
    """Store the selection of the form under its name (the same name replaces it): (index, None) or (None, message)."""
    ids = [s["id"] for s in item.config.get("statements", [])]
    st = state(form, len(ids), True)
    name = (form.get("turf_name") or "").strip()[:NAME_LEN]
    scenarios = saved(item)
    scenario: dict[str, Any] = {"name": name or de_en("Szenario {n}", "Scenario {n}", n=len(scenarios) + 1),
                                "mode": st["mode"], "k": st["k"], "m": st["m"],
                                **{key: [ids[i] for i in st[key]] for key in ("statements", "fixed", "excluded")}}
    segment = as_int(form.get("turf_seg")) or 0
    if 1 <= segment <= 6:
        scenario["segment"] = segment
    names = [s["name"] for s in scenarios]
    if scenario["name"] in names:
        k = names.index(scenario["name"])
        scenarios[k] = scenario
    elif len(scenarios) >= MAX_SCENARIOS:
        return None, de_en("Höchstens {n} Szenarien je Frage: bitte erst eines löschen.",
                           "At most {n} scenarios per question: please delete one first.", n=MAX_SCENARIOS)
    else:
        scenarios.append(scenario)
        k = len(scenarios) - 1
    _store(item, scenarios)
    return k, None


def delete(item: Any, index: int | None) -> str | None:
    scenarios = saved(item)
    if index is None or not 0 <= index < len(scenarios):
        return None
    gone = scenarios.pop(index)
    _store(item, scenarios)
    return str(gone["name"])


# --- files --------------------------------------------------------------------------------------------------------

MODE_NAMES = {"anchor": ("über der Schwelle der Ankerfrage", "above the threshold of the anchor question"),
              "top": ("unter den {k} höchsten Nutzen der Person", "among the person's {k} highest utilities"),
              "prob": ("gewichtete Wahrscheinlichkeit (Logit-Anteil)", "weighted probability (logit share)"),
              "ticks": ("angekreuzt", "ticked")}


def mode_text(st: dict[str, Any], lang: str = "de") -> str:
    de, en = MODE_NAMES.get(st["mode"], MODE_NAMES["top"])
    return (en if lang == "en" else de).format(k=st["k"])


def csv_rows(result: dict[str, Any]) -> list[list[Any]]:
    """The rows of the CSV of a computed selection: own, best, next best and the ladder; shares from 0 to 1."""
    rows: list[list[Any]] = []

    def line(kind: str, size: Any, entry: dict[str, Any], gain: Any = "") -> None:
        rows.append([kind, size, " | ".join(x["label"] for x in entry["items"]),
                     " ".join(str(x["index"] + 1) for x in entry["items"]), _raw(entry.get("value")),
                     _raw(entry.get("lo")), _raw(entry.get("hi")), gain, _raw(entry.get("freq_value"))])

    if result.get("own"):
        line("eigene_auswahl", len(result["own"]["items"]), result["own"])
    if result.get("best"):
        line("beste_auswahl", len(result["best"]["items"]), result["best"])
    for entry in result.get("near") or []:
        line("naechstbeste", len(entry["items"]), entry)
    before = 0.0
    for step in result.get("ladder") or []:
        value = float(step.get("value") or 0)
        line("leiter", step["size"], step, _raw(value - before))
        before = value
    return rows


CSV_HEAD = ["art", "groesse", "auswahl", "nummern", "reichweite", "ci_low", "ci_high", "zuwachs", "haeufigkeit"]


def _raw(value: Any) -> str:
    return "" if value is None else format(float(value), ".6f").rstrip("0").rstrip(".")


def csv_bytes(result: dict[str, Any]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_HEAD)
    writer.writerows(csv_rows(result))
    return ("﻿" + out.getvalue()).encode("utf-8")


DOCX = {
    "de": {"table": "Tabelle {n}", "title": "Reichweite (TURF): {question}, Szenario „{name}“", "size": "Größe",
           "selection": "Auswahl", "reach": "Reichweite", "gain": "Zuwachs", "freq": "Häufigkeit",
           "own": "Eigene Auswahl", "note": "Anmerkung.",
           "body": ("Reichweite in Prozent: Anteil der Personen, die mindestens eine Aussage der Auswahl erreicht ({mode}), "
                    "aus den individuellen Nutzen (Hierarchical Bayes, n = {n}), je Person gemittelt über die behaltenen "
                    "Ziehungen. Häufigkeit: mittlere Zahl der Aussagen der Auswahl, die eine Person erreichen. Je Größe die "
                    "beste Auswahl, die Spalte Auswahl nennt die hinzugekommene Aussage; {method}. In eckigen Klammern: "
                    "95-%-Intervall (Perzentil-Bootstrap über Personen, {draws} Ziehungen). Reichweite zählt Vorlieben in "
                    "der Befragung, keine Käufe."),
           "all": "alle Kombinationen durchgerechnet",
           "steps": "bei zu vielen Kombinationen schrittweise mit Austausch gesucht"},
    "en": {"table": "Table {n}", "title": "Reach (TURF): {question}, Scenario “{name}”", "size": "Size",
           "selection": "Selection", "reach": "Reach", "gain": "Gain", "freq": "Frequency",
           "own": "Own selection", "note": "Note.",
           "body": ("Reach in percent: share of people reached by at least one statement of the selection ({mode}), from "
                    "individual utilities (hierarchical Bayes, n = {n}), per person averaged over the kept posterior "
                    "draws. Frequency: mean number of statements of the selection that reach a person. Per size the best "
                    "selection; the column Selection names the statement added; {method}. In square brackets: 95% "
                    "interval (percentile bootstrap over people, {draws} resamples). Reach counts preferences in the "
                    "survey, not purchases."),
           "all": "all combinations computed",
           "steps": "with too many combinations searched step by step with exchanges"},
}


def word_rows(result: dict[str, Any], lang: str) -> list[list[str]]:
    """The rows of the Word table of a scenario: the own selection, then the ladder; numbers in the file's language."""
    def pct(x: Any) -> str:
        return "–" if x is None else _number(100 * float(x), 1, lang)

    def reach(entry: dict[str, Any]) -> str:
        text = pct(entry.get("value"))
        if entry.get("lo") is not None:
            sep = "; " if lang == "de" else ", "
            text += f" [{pct(entry['lo'])}{sep}{pct(entry['hi'])}]"
        return text

    t = DOCX.get(lang, DOCX["de"])
    rows = []
    if result.get("own"):
        own = result["own"]
        rows.append([t["own"], "; ".join(x["label"] for x in own["items"]), reach(own), "",
                     _number(float(own.get("freq_value") or 0), 2, lang)])
    before = 0.0
    for step in result.get("ladder") or []:
        value = float(step.get("value") or 0)
        rows.append([str(step["size"]), "+ " + "; ".join(x["label"] for x in step["added"] or step["items"]),
                     pct(value), "+" + pct(value - before), _number(float(step.get("freq_value") or 0), 2, lang)])
        before = value
    return rows


def word_note(result: dict[str, Any], st: dict[str, Any], lang: str) -> str:
    t = DOCX.get(lang, DOCX["de"])
    return t["body"].format(mode=mode_text(st, lang), n=result.get("persons"), draws=turf.DRAWS,
                            method=t["steps"] if result.get("steps") else t["all"])
