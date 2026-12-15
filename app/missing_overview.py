"""The overview of missing values on the page "Qualitätssicherung": per question the share left out, the most frequent
patterns of left-out questions and Little's (1988) MCAR test over the metric questions (app/missing_values.py).

Counted is only what a person was shown: a question a condition, a jump or the end of the path left out is no
missing value (quality.shown, the key "_missing" of quality.values). Small groups are kept from view as everywhere
(app/small_cells.py): a count under 5 reads "< 5", and patterns of fewer than 5 participations are only counted. No
imputation: the estimates of the EM algorithm serve the test only.
"""
import math

from app import missing_values, small_cells

TOP_PATTERNS = 5
MAX_VARIABLES = 40  # beyond this Little's test has too many patterns to say much; it is left out then


def build(items, responses, per_person, scale_units=lambda _item: ()):
    """{"questions", "patterns", "rest", "persons", "little", "little_note", "variables"} over the participations of a
    pool and their values (quality.request_values, same order); scale_units: the statements of a Likert question
    as quality.scale_units gives them (passed in, so that this module stays below app.quality)."""
    by_id = {i.id: i for i in items}
    given = [(r, v["_missing"]) for r, v in zip(responses, per_person, strict=True) if v.get("_missing") is not None]
    shown, left = {}, {}
    pattern_count = {}
    for _r, keys in given:
        gone = []
        for _item_id, key, missing in keys:
            shown[key] = shown.get(key, 0) + 1
            if missing:
                left[key] = left.get(key, 0) + 1
                gone.append(key)
        if gone:
            pattern_count[tuple(gone)] = pattern_count.get(tuple(gone), 0) + 1
    questions = []
    for key, n in shown.items():
        item = by_id.get(int(key.split("#")[0]))
        if item is None:
            continue
        k = left.get(key, 0)
        questions.append({"key": key, "code": _code(item, key), "shown": n, "missing": small_cells.small_cell(k),
                          "share": k / n if k >= small_cells.MIN_CELL or k == 0 else None, "raw": k})
    questions.sort(key=lambda q: (-q["raw"] / q["shown"], q["code"]))
    codes = {q["key"]: q["code"] for q in questions}
    ordered = sorted(pattern_count.items(), key=lambda kv: -kv[1])
    patterns = [{"codes": [codes.get(k, k) for k in keys], "n": n} for keys, n in ordered
                if n >= small_cells.MIN_CELL][:TOP_PATTERNS]
    complete = sum(1 for _r, keys in given if not any(m for _i, _k, m in keys))
    little, note, variables = _little(items, given, scale_units)
    return {"questions": [{k: v for k, v in q.items() if k != "raw"} for q in questions], "sources": [missing_values.LITTLE_1988, missing_values.DEMPSTER_1977],
            "patterns": patterns, "rest": len(pattern_count) - len(patterns), "persons": len(given),
            "complete": small_cells.small_cell(complete), "little": little, "little_note": note,
            "variables": variables}


def _code(item, key):
    return item.code + (f" #{key.split('#', 1)[1]}" if "#" in key else "")


def metric_columns(items, scale_units):
    """[(item id, statement id or None, label)] of the metric questions: a number of its own (one value) or the
    statements of a metric Likert matrix (one value each; attention checks and carried statements left out)."""
    out = []
    for item in items:
        if not item.kind.collects_answer or item.kind.level(item) != "metric":
            continue
        groups = scale_units(item)
        if groups:
            out += [(item.id, sid, f"{item.code}_{sid}") for group in groups for sid, _rev in group]
        elif item.type in ("text_input", "slider") and len(item.kind.export_columns(item)) == 1:
            out.append((item.id, None, item.code))
    return out


def _number(v):
    """A typed number as a float (a decimal comma too); None for text, an empty answer or a value that is not finite."""
    if v in (None, "") or isinstance(v, bool):
        return None
    try:
        number = float(str(v).replace(",", ".")) if not isinstance(v, (int, float)) else float(v)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _value(answers, item_id, sid):
    given = answers.get(str(item_id))
    if sid is not None:
        given = given.get(sid) if isinstance(given, dict) else None
        return float(given) if type(given) is int else None
    return _number(given)


def _little(items, given, scale_units):
    """(result or None, why not, number of variables) of Little's test over the metric questions every participation
    of the pool was shown (a question behind a condition would make its skipped persons missing values)."""
    if not given:
        return None, "", 0
    everyone = set.intersection(*({key for _i, key, _m in keys} for _r, keys in given))
    columns = [c for c in metric_columns(items, scale_units) if str(c[0]) in everyone] if everyone else []
    if len(columns) < 2:
        return None, "few", len(columns)
    if len(columns) > MAX_VARIABLES:
        return None, "many", len(columns)
    rows = [[_value(r.answers or {}, item_id, sid) for item_id, sid, _l in columns] for r, _keys in given]
    found = missing_values.little(rows)
    if found is None:
        return None, "none" if all(v is not None for row in rows for v in row) else "fail", len(columns)
    return found, "", len(columns)
