"""Penalty-reward contrast analysis (app/prca.py) on the pages below "Ergebnisse": which columns can be the overall
satisfaction (target) and which the attribute ratings (drivers), the saved settings with one step to undo, the data
of the page with its weights, the split by groups and the rows of the downloads (CSV, results tables, Word). Which
columns qualify and the rows of the data pool come from compare.rating_columns and compare.rows_and_weights, so that
this module imports nothing of the app beyond app/prca.py (import cycles, tests/platform/test_import_cycles.py).

The settings live in the config of the question that holds the target, under "prca" (as the scenarios of the reach,
app/turf_view.py): {"analysis": {"target", "drivers", "low", "high"} or None, "prev": the settings before the last
change, "undo": True while that step can be taken back}. simulator.RESULT_KEYS leaves the key out of the results
cache, the HB key and the design lock: an analysis setting is no change of the questionnaire. The survey file leaves
it out as well (transfer.dump), so it is no difference to a pre-registration either. Columns are named by their
export code, which a duplicate keeps; a driver whose column is gone is left out (and said so).

No request here: the pages read the address and hand over what they need."""
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from app import prca
from app.lang import de_en

KEY = "prca"
TARGET_TYPES = ("likert", "semantic", "rating", "slider", "text_input")  # which columns qualify: compare.rating_columns
MIN_K, MAX_K = 3, 11  # steps of a driver's scale
MAX_DRIVERS = 30
MIN_GROUP = 30  # people in a group before its own model is estimated

BRANDT = ("Brandt, D. R. (1988). How service marketers can identify value-enhancing service elements. Journal of "
          "Services Marketing, 2(3), 35–41. https://doi.org/10.1108/eb024732")
MATZLER = ("Matzler, K., & Sauerwein, E. (2002). The factor structure of customer satisfaction: An empirical test of "
           "the importance grid and the penalty-reward-contrast analysis. International Journal of Service Industry "
           "Management, 13(4), 314–332. https://doi.org/10.1108/09564230210445078")
MIKULIC = ("Mikulić, J., & Prebežac, D. (2011). A critical review of techniques for classifying quality attributes in "
           "the Kano model. Managing Service Quality: An International Journal, 21(1), 46–66. "
           "https://doi.org/10.1108/09604521111100243")
WHITE = ("White, H. (1980). A heteroskedasticity-consistent covariance matrix estimator and a direct test for "
         "heteroskedasticity. Econometrica, 48(4), 817–838. https://doi.org/10.2307/1912934")
SOURCES = (BRANDT, MATZLER, MIKULIC, WHITE)

CATEGORY_NAMES = {"basic": ("Basisfaktor", "Basic factor"), "performance": ("Leistungsfaktor", "Performance factor"),
                  "excitement": ("Begeisterungsfaktor", "Excitement factor"), "unclear": ("unklar", "unclear")}


def category_name(key: str) -> str:
    de, en = CATEGORY_NAMES.get(key, CATEGORY_NAMES["unclear"])
    return de_en(de, en)


# --- the saved settings -------------------------------------------------------------------------------------------

def _box(item: Any) -> dict[str, Any]:
    return dict((item.config or {}).get(KEY) or {})


def saved(item: Any) -> dict[str, Any] | None:
    found = _box(item).get("analysis")
    return dict(found) if isinstance(found, dict) else None


def can_undo(item: Any) -> bool:
    return _box(item).get("undo") is True


def _store(item: Any, analysis: dict[str, Any] | None) -> None:
    item.config = {**(item.config or {}), KEY: {"analysis": analysis, "prev": saved(item), "undo": True}}


def undo_last(item: Any) -> bool:
    box = _box(item)
    if box.get("undo") is not True:
        return False
    item.config = {**item.config, KEY: {"analysis": box.get("prev"), "prev": box.get("analysis"), "undo": True}}
    return True


def _steps(value: Any) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 5 else None


def save(item: Any, form: Any, cols: Sequence[Mapping[str, Any]]) -> str | None:
    """Store the settings of the form on `item`, the holder of the target: None, or the message why not."""
    by_code = {c["code"]: c for c in cols}
    target = form.get("prca_target") or ""
    if target not in by_code or by_code[target]["item"] is not item:
        return de_en("Bitte eine Zielgröße dieser Frage wählen.", "Please choose a target of this question.")
    drivers = []
    for code in form.getlist("prca_driver"):
        if code in by_code and by_code[code]["driver"] and code != target and code not in drivers:
            drivers.append(code)
    if not drivers:
        return de_en("Bitte mindestens ein Merkmal wählen.", "Please choose at least one attribute.")
    if len(drivers) > MAX_DRIVERS:
        return de_en("Höchstens {n} Merkmale.", "At most {n} attributes.", n=MAX_DRIVERS)
    _store(item, {"target": target, "drivers": drivers, "low": _steps(form.get("prca_low")),
                  "high": _steps(form.get("prca_high"))})
    return None


def delete(item: Any) -> bool:
    if saved(item) is None:
        return False
    _store(item, None)
    return True


def holders(survey: Any) -> list[Any]:
    """The questions that hold a saved analysis, in the order of the questionnaire (none for a stand-in without
    blocks, as the results tables take one in their tests)."""
    return [i for b in getattr(survey, "blocks", None) or [] for i in b.items if saved(i)]


def rows(survey: Any) -> list[dict[str, Any]]:
    """The lines of the section "Analysen" (without their address, which the page adds): one per saved analysis."""
    out = []
    for item in holders(survey):
        a = saved(item) or {}
        n = len(a.get("drivers") or [])
        out.append({"key": f"prca-{item.id}", "item_id": item.id,
                    "method": de_en("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis"),
                    "question": a.get("target") or item.code, "hint": "",
                    "badges": [(de_en("1 Merkmal", "1 attribute") if n == 1
                                else de_en("{n} Merkmale", "{n} attributes", n=n), "")]})
    return out


# --- the computation ------------------------------------------------------------------------------------------------

def drivers_of(analysis: Mapping[str, Any], cols: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The drivers for prca.analyse and the codes of those whose column is gone or no longer a scale."""
    by_code = {c["code"]: c for c in cols}
    found, gone = [], []
    for code in analysis.get("drivers") or []:
        c = by_code.get(code)
        if c is None or not c["driver"]:
            gone.append(code)
            continue
        found.append({"code": code, "label": c["short"], "lo": c["lo"], "k": c["k"],
                      "low": analysis.get("low"), "high": analysis.get("high")})
    return found, gone


def analyse(analysis: Mapping[str, Any], cols: Sequence[Mapping[str, Any]], data: Sequence[Any],
            row_weights: Sequence[float] | None) -> dict[str, Any]:
    drivers, gone = drivers_of(analysis, cols)
    found = prca.analyse(data, str(analysis.get("target")), drivers, row_weights)
    found["gone"] = gone
    return found


def by_groups(analysis: Mapping[str, Any], cols: Sequence[Mapping[str, Any]], data: Sequence[Any],
              row_weights: Sequence[float] | None, by: Any) -> list[dict[str, Any]]:
    """One model per group of the group variable `by` (app/groupvars.py), groups below MIN_GROUP left out."""
    if by is None:
        return []
    by.prepare(data)
    member = [by.member(r) for r in data]
    out = []
    for code, label in by.groups:
        idx = [i for i, g in enumerate(member) if g == code]
        if len(idx) < MIN_GROUP:
            out.append({"code": code, "label": str(label), "n": len(idx), "few": True, "result": None})
            continue
        part = [data[i] for i in idx]
        wts = [row_weights[i] for i in idx] if row_weights is not None else None
        out.append({"code": code, "label": str(label), "n": len(idx), "few": False,
                    "result": analyse(analysis, cols, part, wts)})
    return out


def view(item: Any, cols: Sequence[Mapping[str, Any]], data: Callable[[], tuple[Any, list[float] | None]], by: Any,
         target: str | None, editor: bool, weighted: bool) -> dict[str, Any]:
    """Everything the page of one analysis shows: the form (saved settings or the target asked for), the result,
    the groups. cols: compare.rating_columns; data: gives the rows of the page and their weights
    (compare.rows_and_weights), read only when there is something to compute."""
    analysis = saved(item)
    own = [c for c in cols if c["item"] is item]
    chosen = (analysis or {}).get("target") or (target if any(c["code"] == target for c in own) else None) \
        or (own[0]["code"] if own else None)
    out: dict[str, Any] = {"item": item, "targets": own, "drivers": [c for c in cols if c["driver"]],
                           "analysis": analysis, "target": chosen, "can_undo": editor and can_undo(item),
                           "editor": editor, "weighted": weighted, "result": None, "groups": [],
                           "chosen": set((analysis or {}).get("drivers") or []), "low": (analysis or {}).get("low"),
                           "high": (analysis or {}).get("high"), "by": by}
    if analysis:
        rows, row_weights = data()
        out["result"] = analyse(analysis, cols, rows, row_weights)
        out["groups"] = by_groups(analysis, cols, rows, row_weights, by)
    return out


def defaults_text() -> str:
    return de_en("Standard: bei 3–4 Stufen die unterste und oberste, bei 5–7 Stufen die zwei untersten und obersten, ab "
                 "8 Stufen die drei untersten und obersten; die Mitte bleibt Referenz.",
                 "Default: with 3–4 steps the lowest and highest, with 5–7 steps the two lowest and highest, from 8 steps "
                 "the three lowest and highest; the middle stays the reference.")


# --- downloads ----------------------------------------------------------------------------------------------------

CSV_HEAD = ("zielgroesse", "merkmal", "label", "stufen", "niedrig_stufen", "hoch_stufen", "n_niedrig", "n_hoch",
            "penalty", "penalty_se", "penalty_ci_low", "penalty_ci_high", "penalty_p", "reward", "reward_se",
            "reward_ci_low", "reward_ci_high", "reward_p", "kategorie", "vif_niedrig", "vif_hoch", "n", "r2")


def csv_rows(target: str, result: Mapping[str, Any]) -> list[list[Any]]:
    """One row per attribute (coefficients on the scale of the target, intervals 95 %)."""
    def part(c: Mapping[str, Any] | None) -> list[Any]:
        return [c["b"], c["se"], c["ci"][0], c["ci"][1], c["p"]] if c else ["", "", "", "", ""]

    out = []
    for a in result.get("attributes") or []:
        pen, rew = a["penalty"], a["reward"]
        out.append([target, a["code"], a["label"], a["k"], a["low"], a["high"], a["n_low"], a["n_high"], *part(pen),
                    *part(rew), a["category"], (pen or {}).get("vif", ""), (rew or {}).get("vif", ""), result["n"],
                    result["r2"]])
    return out


def saved_results(found: Sequence[Any], cols: Sequence[Mapping[str, Any]], data: Sequence[Any],
                  row_weights: Sequence[float] | None) -> list[tuple[Any, dict[str, Any], dict[str, Any]]]:
    """[(holder, settings, result)] of the saved analyses of the questions `found` (holders()) on the rows."""
    return [(item, saved(item) or {}, analyse(saved(item) or {}, cols, data, row_weights)) for item in found]


def number(value: Any, lang: str, places: int = 2) -> str:
    if value is None or value == "":
        return "–"
    text = f"{float(value):.{places}f}".replace("-", "−")
    return text.replace(".", ",") if lang == "de" else text


DOCX = {
    "de": {"table": "Tabelle {n}", "title": "Penalty-Reward-Kontrastanalyse: {target}", "attribute": "Merkmal",
           "penalty": "Penalty [95-%-KI]", "reward": "Reward [95-%-KI]", "category": "Einordnung", "note": "Anmerkung.",
           "body": ("N = {n}; R² = {r2}. Kleinste-Quadrate-Regression der Zielgröße auf je zwei Dummys pro Merkmal "
                    "(niedrige und hohe Bewertung gegen die mittleren Stufen als Referenz){weighted}; robuste "
                    "Standardfehler (HC1). Basisfaktor: nur Penalty signifikant; Leistungsfaktor: beide; "
                    "Begeisterungsfaktor: nur Reward (zweiseitig, α = ,05). Querschnittsdaten zeigen Zusammenhänge, "
                    "keine Wirkungen."), "weighted": ", gewichtet"},
    "en": {"table": "Table {n}", "title": "Penalty-Reward Contrast Analysis: {target}", "attribute": "Attribute",
           "penalty": "Penalty [95% CI]", "reward": "Reward [95% CI]", "category": "Classification", "note": "Note.",
           "body": ("N = {n}; R² = {r2}. Least squares regression of the target on two dummies per attribute (low and "
                    "high rating against the middle steps as reference){weighted}; robust standard errors (HC1). Basic "
                    "factor: only the penalty significant; performance factor: both; excitement factor: only the reward "
                    "(two-sided, α = .05). Cross-sectional data show associations, not effects."),
           "weighted": ", weighted"},
}


def word_rows(result: Mapping[str, Any], lang: str) -> list[list[str]]:
    sep = "; " if lang == "de" else ", "

    def cell(c: Mapping[str, Any] | None) -> str:
        if not c:
            return "–"
        star = "*" if c["sig"] else ""
        return f"{number(c['b'], lang)}{star} [{number(c['ci'][0], lang)}{sep}{number(c['ci'][1], lang)}]"

    names = {k: (v[0] if lang == "de" else v[1]) for k, v in CATEGORY_NAMES.items()}
    return [[a["label"], cell(a["penalty"]), cell(a["reward"]), names[a["category"]]]
            for a in result.get("attributes") or []]


def word_note(result: Mapping[str, Any], lang: str) -> str:
    t = DOCX.get(lang, DOCX["de"])
    r2 = result.get("r2")
    return t["body"].format(n=result.get("n"), r2=number(r2, lang), weighted=t["weighted"] if result.get("weighted") else "")


def table_rows(found: Iterable[tuple[Any, dict[str, Any], dict[str, Any]]]) -> list[dict[str, Any]]:
    """The rows of prca.csv of the results tables."""
    out = []
    for _item, analysis, result in found:
        for row in csv_rows(str(analysis.get("target")), result):
            out.append(dict(zip(CSV_HEAD, row, strict=True)))
    return out
