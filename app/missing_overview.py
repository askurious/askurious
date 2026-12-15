"""The overview of missing values on the page "Qualitätssicherung": per question the share left out, the most frequent
patterns of left-out questions and Little's (1988) MCAR test over the metric questions (app/missing_values.py).

Counted is only what a person was shown: a question a condition, a jump or the end of the path left out is no
missing value (quality.shown, the key "_missing" of quality.values). Small groups are kept from view as everywhere
(app/small_cells.py): a count under 5 reads "< 5", and patterns of fewer than 5 participations are only counted. No
imputation: the estimates of the EM algorithm serve the test only.
"""
from app import missing_values, small_cells, units

TOP_PATTERNS = 5
MAX_VARIABLES = 40  # beyond this Little's test has too many patterns to say much; it is left out then


def build(items, responses, per_person):
    """{"questions", "patterns", "rest", "persons", "little", "little_note", "variables"} over the participations of a
    pool and their values (quality.request_values, same order)."""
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
    little, note, variables = _little(items, given)
    return {"questions": [{k: v for k, v in q.items() if k != "raw"} for q in questions], "sentence": sentence(little),
            "sources": [missing_values.LITTLE_1988, missing_values.DEMPSTER_1977],
            "patterns": patterns, "rest": len(pattern_count) - len(patterns), "persons": len(given),
            "complete": small_cells.small_cell(complete), "little": little, "little_note": note,
            "variables": variables}


def _code(item, key):
    return item.code + (f" #{key.split('#', 1)[1]}" if "#" in key else "")


def metric_columns(items):
    """[(item id, statement id or None, label)] of the metric questions: a number of its own (one value) or the
    statements of a metric Likert matrix (one value each; attention checks and carried statements left out)."""
    from app import quality

    out = []
    for item in items:
        if not item.kind.collects_answer or item.kind.level(item) != "metric":
            continue
        units = quality.scale_units(item)
        if units:
            out += [(item.id, sid, f"{item.code}_{sid}") for group in units for sid, _rev in group]
        elif item.type in ("text_input", "slider") and len(item.kind.export_columns(item)) == 1:
            out.append((item.id, None, item.code))
    return out


def _value(answers, item_id, sid):
    from app import results

    given = answers.get(str(item_id))
    if sid is not None:
        given = given.get(sid) if isinstance(given, dict) else None
        return float(given) if type(given) is int else None
    return results.valid_number(given) if given not in (None, "") else None


def _little(items, given):
    """(result or None, why not, number of variables) of Little's test over the metric questions every participation
    of the pool was shown (a question behind a condition would make its skipped persons missing values)."""
    if not given:
        return None, "", 0
    everyone = set.intersection(*({key for _i, key, _m in keys} for _r, keys in given))
    columns = [c for c in metric_columns(items) if str(c[0]) in everyone] if everyone else []
    if len(columns) < 2:
        return None, "few", len(columns)
    if len(columns) > MAX_VARIABLES:
        return None, "many", len(columns)
    rows = [[_value(r.answers or {}, item_id, sid) for item_id, sid, _l in columns] for r, _keys in given]
    found = missing_values.little(rows)
    if found is None:
        return None, "none" if all(v is not None for row in rows for v in row) else "fail", len(columns)
    return found, "", len(columns)


def _p(p, lang):
    sep = "," if lang == "de" else "."
    if p < 0.001:
        return f"p < {sep}001"
    text = units.fixed(p, units.p_places(p))
    return "p = " + (sep + text[2:] if text.startswith("0.") else text.replace(".", sep))


def sentence(found):
    """Little's test in APA style, in the language of the page, with what it means; "" without a result."""
    from app.lang import de_en, english

    if not found:
        return ""
    lang = "en" if english() else "de"
    stat = (f"χ²({int(found['df'])}, N = {units.number(found['n'], 0, lang)}) = "
            f"{units.decimal_text(found['chi2'], 2, lang=lang)}, {_p(found['p'], lang)}")
    if found["p"] < 0.05:
        return de_en("Littles MCAR-Test: {stat}. Die Werte fehlen nicht völlig zufällig: Wer etwas auslässt, "
                     "unterscheidet sich in den übrigen Antworten; Auswertungen nur der vollständigen Fälle können "
                     "verzerrt sein.", "Little’s MCAR test: {stat}. The values are not missing completely at random: "
                     "who leaves something out differs in the other answers; analyses of the complete cases only may "
                     "be biased.", stat=stat)
    return de_en("Littles MCAR-Test: {stat}. Kein Hinweis darauf, dass die Werte nicht völlig zufällig fehlen; "
                 "bewiesen ist das damit nicht.", "Little’s MCAR test: {stat}. No sign that the values are not missing "
                 "completely at random; this does not prove it.", stat=stat)
