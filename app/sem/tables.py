"""The tables of the block "Strukturgleichungsmodell" (app/sem/model.py): paths, loadings, reliability and validity,
fit indices, with the orientation marks of the measurement model."""

from collections.abc import Mapping, Sequence
from typing import Any

from app.lang import de_en, english
from app.sem import base as sem
from app.sem.bootstrap import modmed_index
from app.sem.model import GROUP_MIN, MIN_N, PER_PARAMETER, REDUNDANCY_MIN, TIMES
from app.sem.verdicts import _num, _slope_label, cov_row, indirect_row, path_row, simple_slopes

# --- the tables of the block -------------------------------------------------------------------------------------

# orientation marks of the measurement model, not verdicts: AVE (Fornell & Larcker, 1981), composite reliability
# (Hair et al., 2022), HTMT (Henseler et al., 2015, the stricter of their two bounds) and the fit indices (Hu &
# Bentler, 1999)
AVE_MIN, CR_MIN, HTMT_MAX = 0.5, 0.7, 0.85
CFI_MIN, RMSEA_MAX, SRMR_MAX = 0.95, 0.06, 0.08


def path_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{"from", "to", "hyps": [numbers], "std", "ci", "p", "boot_ci", "sig"}] of every path of the model, the
    hypotheses that named it first; the interval of PLS and of an indirect effect from the bootstrap."""
    names = result.get("nodes") or {}
    by_path: dict[tuple[str, str], list[int]] = {}
    for n, entry in sorted((result.get("hyps") or {}).items()):
        for pair in entry.get("paths") or []:
            by_path.setdefault(tuple(pair), []).append(n)
        for pair in entry.get("direct") or []:
            by_path.setdefault(tuple(pair), [])
    rows = []
    for a, b in (result.get("spec") or {}).get("paths") or []:
        row = path_row(result, a, b, boot)
        if row is None:
            continue
        fit = result.get("fit") or {}
        rows.append({"from": names.get(a, (a, a))[1], "to": names.get(b, (b, b))[1], "hyps": by_path.get((a, b), []),
                     "std": row["std"], "ci": row.get("ci"), "p": row.get("p"), "boot_ci": row.get("boot_ci"), "t": row.get("t"),
                     "sig": row.get("p") is not None and row["p"] < 0.05,
                     # PLS (point 13): the effect size f² and the collinearity of the predictors of the target
                     "f2": (fit.get("f2") or {}).get((a, b)), "vif": (fit.get("vif") or {}).get((a, b)),
                     "control": a in (result.get("controls") or {}) and not by_path.get((a, b))})
    # the relations without a direction of the hypotheses (F4), as "A ↔ B" with their (residual) correlation
    by_cov: dict[tuple[str, str], list[int]] = {}
    for n, entry in sorted((result.get("hyps") or {}).items()):
        for pair in entry.get("cov") or []:
            by_cov.setdefault(tuple(pair), []).append(n)
    for a, b in (result.get("spec") or {}).get("cov") or []:
        row = cov_row(result, a, b, boot)
        if row is None:
            continue
        rows.append({"from": names.get(a, (a, a))[1], "to": names.get(b, (b, b))[1], "hyps": by_cov.get((a, b), []),
                     "std": row["std"], "ci": row.get("ci"), "p": row.get("p"), "boot_ci": row.get("boot_ci"),
                     "sig": row.get("p") is not None and row["p"] < 0.05, "cov": True, "residual": row["residual"],
                     # the columns of a path (PLS f², VIF; t) stay empty for a relation without a direction
                     "t": None, "f2": None, "vif": None, "control": False})
    return rows


def moderation_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{"hyps", "label", "kind": "product" | "groups" | "modmed", "std" | "diff", "ci", "p", "lines": [(label,
    slope)], "plot": {"lines": [...]}, "error"}] of the moderations (F2, stage 3): each interaction term with its
    simple slopes, the path in each group with their difference or joint test, the index of a moderated mediation."""
    names = result.get("names") or result.get("nodes") or {}

    def label(v: str) -> str:
        return names.get(v, (v, v))[1]

    rows = []
    for n, entry in sorted((result.get("hyps") or {}).items()):
        grp = entry.get("groups")
        for mod in entry.get("moderations") or []:
            row = path_row(result, mod["xw"], mod["y"], boot)
            if row is None:
                continue
            slopes = simple_slopes(result, mod, boot)
            lines = [(_slope_label(key, text, label(mod["w"])), v) for key, text, v in slopes or []]
            out = {"hyps": [n], "kind": "product", "label": f"{label(mod['x'])} → {label(mod['y'])}",
                   "by": label(mod["w"]), "std": row["std"], "ci": row.get("ci"), "p": row.get("p"),
                   "boot_ci": row.get("boot_ci"), "lines": lines, "plot": _slope_plot(lines),
                   "jn": jn_text(jn_region(result, mod), label(mod["w"]))}
            if entry.get("modmed"):
                idx = modmed_index(result, entry, boot)
                if idx:
                    out["modmed"] = idx
                    if idx.get("conditional"):
                        out["mm_lines"] = [(_slope_label(key, text, label(mod["w"])), v) for key, text, v in idx["conditional"]]
            rows.append(out)
        if grp:
            g = (result.get("group_fits") or {}).get(n) or {"error": "estimate"}
            for pair in g.get("pairs") or [(grp["x"][0], grp["y"][0])]:
                out = {"hyps": [n], "kind": "groups", "label": f"{label(pair[0])} → {label(pair[1])}",
                       "by": label(grp["w"])}
                if g.get("error"):
                    out["error"] = (de_en("zu wenige vollständige Teilnahmen je Gruppe ({counts}, nötig je {need})",
                                          "too few complete participations per group ({counts}, {need} needed in each)",
                                          counts=", ".join(str(k) for k in g["n"]), need=GROUP_MIN)
                                    if g["error"] == "few_groups" else error_text({"error": g["error"]}))
                else:
                    lines = list(zip(g["labels"], g["paths"][pair], strict=True))
                    diff, joint = g["diff"][pair], g["joint"][pair]
                    out.update(diff=diff["est"] if len(lines) == 2 else None, se=diff["se"], z=diff["z"],
                               p=diff["p"] if len(lines) == 2 else joint["p"], chi2=joint.get("chi2"), df=joint.get("df"),
                               n=g["n"], lines=lines, plot=_slope_plot(lines))
                rows.append(out)
                if g.get("error"):
                    break
    return rows


def _slope_plot(lines: Sequence[tuple[str, float]], width: int = 220, height: int = 120) -> dict[str, Any] | None:
    """Lines of the slopes from x = −1 SD to +1 SD in a small picture (y in SD of the outcome, centred)."""
    if not lines:
        return None
    top = max(0.5, max(abs(s) for _, s in lines) * 1.15)
    pad = 10

    def y(v: float) -> float:
        return round(height / 2 - v / top * (height / 2 - pad), 1)

    return {"width": width, "height": height,
            "lines": [{"label": text, "x1": pad, "y1": y(-s), "x2": width - pad, "y2": y(s), "slope": s}
                      for text, s in lines]}


def indirect_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    names = result.get("nodes") or {}
    rows = []
    for n, entry in sorted((result.get("hyps") or {}).items()):
        for t in entry.get("indirect") or []:
            row = indirect_row(result, t[0], t[1], t[2], boot=boot)
            if row:
                rows.append({"hyps": [n], "path": " → ".join(names.get(v, (v, v))[1] for v in t), "std": row["std"],
                             "delta_ci": row.get("ci") if result.get("method") != "pls" else None,
                             "boot_ci": row.get("boot_ci")})
    return rows


VIF_MAX = 5.0  # collinearity: from a VIF of 5 critical (Hair et al., 2022); below 3 ideal
F2_STEPS = (0.02, 0.15, 0.35)  # small, medium, large (Cohen, 1988)


def f2_word(v: float | None) -> str:
    """The size of an f² in words (Cohen, 1988)."""
    if v is None:
        return ""
    if v >= F2_STEPS[2]:
        return de_en("groß", "large")
    if v >= F2_STEPS[1]:
        return de_en("mittel", "medium")
    if v >= F2_STEPS[0]:
        return de_en("klein", "small")
    return de_en("kaum", "negligible")


R2_STEPS = (0.25, 0.50, 0.75)  # weak, moderate, substantial (Hair et al., 2011)


def r2_word(v: float | None) -> str:
    """The size of an R² in words (Hair et al., 2011; what counts as high depends on the field)."""
    if v is None:
        return ""
    if v >= R2_STEPS[2]:
        return de_en("substanziell", "substantial")
    if v >= R2_STEPS[1]:
        return de_en("mittel", "moderate")
    if v >= R2_STEPS[0]:
        return de_en("schwach", "weak")
    return de_en("sehr schwach", "very weak")


def r2_table(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """[{"label", "r2", "r2_adj", "word"}] of the explained variables (PLS: with the adjusted R², point 13)."""
    fit = result.get("fit") or {}
    names = result.get("nodes") or {}
    adj = fit.get("r2_adj") or {}
    return [{"label": names.get(v, (v, v))[1], "r2": r2, "r2_adj": adj.get(v), "word": r2_word(r2)}
            for v, r2 in (fit.get("r2") or {}).items() if v in names]


def total_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{"from", "to", "direct", "indirect", "total", "ci"}] of the pairs a route over a variable in between joins
    (two-step check 2026-10-26, E8): the total effect = direct + indirect, its interval from the bootstrap; "stale"
    when a bootstrap is there but from before the total effects. Interaction terms left out."""
    fit = result.get("fit") or {}
    spec = result.get("spec") or {}
    names = result.get("nodes") or {}
    values = {(r["from"], r["to"]): r["std"] for r in fit.get("paths") or [] if r.get("std") is not None}
    if not values:
        return []
    pairs = sem.total_routes(list(values), skip=set(spec.get("products") or {}))
    found = (boot or {}).get("total") or {}
    out = []
    for (a, b), v in sem.total_effects(values, pairs).items():
        if a not in names or b not in names:
            continue
        got = found.get((a, b))
        out.append({"from": names[a][1], "to": names[b][1], **v, "ci": got["ci"] if got else None,
                    "stale": bool(boot) and not got})
    return out


VIF_HINT = 3.0  # formative statements: from 3 possibly overlapping (Becker et al., 2015; Hair et al., 2019)
LOADING_MIN = 0.50  # a weight without significance stays when the loading reaches 0.50 (Hair et al., 2022)
FORMATIVE_MANY = 8  # with more statements small weights without significance become likely (Cenfetelli & Bassellier)
ALPHA = 0.05


def formative_verdict(weight_p: float | None, loading: float | None, loading_p: float | None) -> str | None:
    """Where a formative statement stands (Cenfetelli & Bassellier, 2009; Hair et al., 2022): "weight" (its weight
    is significant: relative contribution), "loading" (loading from 0.50: absolute contribution), "content" (loading
    below 0.50 but significant: keep only for a reason of content), "check" (neither: whether to leave it out, which
    is a question of content validity, Diamantopoulos & Winklhofer, 2001); None without a bootstrap."""
    if weight_p is None:
        return None
    if weight_p < ALPHA:
        return "weight"
    if loading is not None and loading >= LOADING_MIN:
        return "loading"
    if loading_p is not None and loading_p < ALPHA:
        return "content"
    return "check"


def formative_words() -> dict[str, tuple[str, str]]:
    """{verdict key: (word, kind of the mark)} for the page and the Word file."""
    return {"weight": (de_en("behalten · Gewicht signifikant", "keep · weight significant"), "ok"),
            "loading": (de_en("behalten · Ladung ab 0,50", "keep · loading 0.50 or more"), "ok"),
            "content": (de_en("nur mit inhaltlichem Grund behalten", "keep only for a reason of content"), "hint"),
            "check": (de_en("Weglassen prüfen", "consider leaving out"), "bad")}


def formative_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{"lv", "label", "many", "items": [{"code", "text", "weight", "ci", "p", "loading", "loading_ci",
    "loading_p", "vif", "vif_level", "verdict", "sign"}]}] of the formative constructs (PLS mode B, point 9;
    formative check 2026-10-26, E3, E4, E7): weights and loadings with their bootstrap interval and p, the VIF of
    each statement in two levels ("hint" from 3, "high" from 5), the verdict (formative_verdict) and "sign" when
    weight and loading point in opposite directions (Cenfetelli & Bassellier, 2009)."""
    fit = result.get("fit") or {}
    names = result.get("nodes") or {}
    statements = result.get("statements") or {}
    weights = (boot or {}).get("weights") or {}
    loads = (boot or {}).get("loadings") or {}
    out = []
    for lv, vifs in (fit.get("formative") or {}).items():
        items = []
        for r, vif in zip((fit.get("loadings") or {}).get(lv) or [], vifs, strict=True):
            b, bl = weights.get((lv, r["item"])), loads.get((lv, r["item"]))
            p = sem._normal_p(r["weight"] / b["se"]) if b and b.get("se") else None
            lp = sem._normal_p(r["std"] / bl["se"]) if bl and bl.get("se") else None
            level = None if vif is None else "high" if vif >= VIF_MAX else "hint" if vif >= VIF_HINT else None
            items.append({"code": r["item"], "text": statements.get(r["item"], "") or
                          (names.get(r["item"], (r["item"], ""))[1] if r["item"] in names else ""), "weight": r["weight"],
                          "loading": r["std"], "vif": vif, "ci": b["ci"] if b else None, "p": p,
                          "loading_ci": bl["ci"] if bl else None, "loading_p": lp, "vif_level": level,
                          "high_vif": level == "high", "verdict": formative_verdict(p, r["std"], lp),
                          "sign": r["weight"] * r["std"] < 0})
        out.append({"lv": lv, "label": names.get(lv, (lv, lv))[1], "items": items,
                    "many": len(items) > FORMATIVE_MANY})
    return out


def redundancy_table(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{"label", "global", "kind", "n", "path", "r2", "ci", "ok", "error"}] of the redundancy analyses
    (formative check 2026-10-26, E1, E2): "ok" when the path reaches REDUNDANCY_MIN (Chin, 1998; Hair et al.,
    2022); the interval from the bootstrap."""
    names = result.get("nodes") or {}
    labels = result.get("labels") or {}
    found = (boot or {}).get("redundancy") or {}
    out = []
    for r in result.get("redundancy") or []:
        b = found.get(r["lv"])
        out.append({"label": names.get(r["lv"], (r["lv"], r["lv"]))[1], "global": r["global"],
                    "global_label": labels.get(r["global"], r["global"]), "n": r.get("n"),
                    "path": r.get("path"), "r2": r.get("r2"), "ci": b["ci"] if b else None,
                    "ok": r.get("path") is not None and r["path"] >= REDUNDANCY_MIN, "error": r.get("error")})
    return out


def redundancy_missing(result: Mapping[str, Any]) -> list[str]:
    """[label] of the formative constructs without a redundancy analysis (no global measure chosen)."""
    names = result.get("nodes") or {}
    done = {r["lv"] for r in result.get("redundancy") or []}
    return [names.get(lv, (lv, lv))[1] for lv in (result.get("fit") or {}).get("formative") or {} if lv not in done]


def htmt_interval(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> dict[tuple[str, str], float]:
    """{(label a, label b): upper bound} of the one-sided 95 % bootstrap interval of each HTMT (Franke & Sarstedt,
    2019): below 0.85 the two constructs are told apart (point 13). Empty without a bootstrap."""
    names = result.get("nodes") or {}
    return {(names.get(a, (a, a))[1], names.get(b, (b, b))[1]): v["upper95"]
            for (a, b), v in ((boot or {}).get("htmt") or {}).items() if v.get("upper95") is not None}


PREDICT_WORDS = {"high": ("hoch", "high"), "medium": ("mittel", "medium"), "low": ("gering", "low"),
                 "none": ("keine", "none")}


def predict_table(result: Mapping[str, Any]) -> dict[str, Any] | None:
    """PLSpredict for the page (point 13): {"items": [...], "constructs": [(label, word)], "folds"} or None."""
    found = result.get("predict")
    if not found:
        return None
    names = result.get("nodes") or {}
    statements = result.get("statements") or {}
    words = {k: (v[1] if english() else v[0]) for k, v in PREDICT_WORDS.items()}
    return {"items": [{**i, "text": statements.get(i["item"], ""), "label": names.get(i["construct"], (i["construct"],) * 2)[1],
                       "better": i["rmse"] < i["rmse_lm"]} for i in found["items"]],
            "constructs": [(names.get(v, (v, v))[1], words[w]) for v, w in found["constructs"].items()],
            "folds": found.get("folds")}


def htmt_mixed(result: Mapping[str, Any]) -> list[tuple[str, str]]:
    """[(label a, label b)] of the construct pairs whose correlations between their statements have mixed signs: they
    cancel in the mean of the original HTMT, which can then look better than the measurement is (audit 2026-10-23,
    R-M1). Interaction terms left out, as in measurement_table."""
    fit = result.get("fit") or {}
    names = result.get("nodes") or {}
    products = set((result.get("spec") or {}).get("products") or {})
    return [(names.get(a, (a, a))[1], names.get(b, (b, b))[1])
            for a, b in (fit.get("quality") or {}).get("htmt_mixed") or [] if not {a, b} & products]


LOADING_REFL = 0.70  # a reflective statement: loading from 0.70 (Hair et al., 2022)
LOADING_DROP = 0.40  # below it leave the statement out; between 0.40 and 0.70 only when CR and AVE rise without it
REL_MAX = 0.95  # α or CR above it: the statements say almost the same (Hair et al., 2019)
ALPHA_MIN = 0.70


def measurement_table(result: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str, float | None]]]:
    """[{"name", "label", "items": [{"code", "text", "std", "level"}], "alpha", "rho_a", "ave", "cr", "htmt_max",
    "flags"}] and the HTMT pairs [(a, b, value)]. "level" of a loading: "low" below LOADING_DROP, "mid" up to
    LOADING_REFL (two-step check 2026-10-26, E8); flags "rel_high" when α or CR exceed REL_MAX, "alpha" below 0.70."""
    fit = result.get("fit") or {}
    quality = fit.get("quality") or {}
    names = result.get("nodes") or {}
    statements = result.get("statements") or {}
    htmt = quality.get("htmt") or {}
    out = []
    products = (result.get("spec") or {}).get("products") or {}
    htmt = {pair: v for pair, v in htmt.items() if not set(pair) & set(products)}
    # an interaction term, a single question, a formative construct (its own table): not here
    single = set((result.get("spec") or {}).get("single") or {}) | set((result.get("spec") or {}).get("formative") or ())
    for lv, rows in (fit.get("loadings") or {}).items():
        if lv in products or lv in single:
            continue
        mine = [v for (a, b), v in htmt.items() if lv in (a, b) and v is not None]
        ave, cr = quality.get("ave", {}).get(lv), quality.get("cr", {}).get(lv)
        alpha, rho = (quality.get("alpha") or {}).get(lv), (quality.get("rho_a") or {}).get(lv)
        flags = []
        if alpha is not None and alpha < ALPHA_MIN:
            flags.append("alpha")
        if any(v is not None and v > REL_MAX for v in (alpha, cr)):
            flags.append("rel_high")
        if ave is not None and ave < AVE_MIN:
            flags.append("ave")
        if cr is not None and cr < CR_MIN:
            flags.append("cr")
        if mine and max(mine) > HTMT_MAX:
            flags.append("htmt")
        out.append({"name": lv, "label": names.get(lv, (lv, lv))[1],
                    "items": [{"code": r["item"], "text": statements.get(r["item"], ""), "std": r["std"],
                               "weight": r.get("weight"), "level": _loading_level(r["std"])} for r in rows],
                    "alpha": alpha, "rho_a": rho, "ave": ave, "cr": cr, "htmt_max": max(mine) if mine else None,
                    "flags": flags})
    for h, rows in (fit.get("higher") or {}).items():  # second order (point 8): the subscales as its indicators
        hq = (fit.get("higher_quality") or {}).get(h) or {}  # PLS: stage 2 of the two-stage approach
        flags = (["ave"] if hq.get("ave") is not None and hq["ave"] < AVE_MIN else []) + \
                (["cr"] if hq.get("cr") is not None and hq["cr"] < CR_MIN else [])
        label = (de_en("{h} (höhere Ordnung)", "{h} (higher order)", h=names.get(h, (h, h))[1]) if result.get("method") == "pls"
                 else de_en("{h} (zweite Ordnung)", "{h} (second order)", h=names.get(h, (h, h))[1]))
        out.append({"name": h, "label": label,
                    "items": [{"code": names.get(r["item"], (r["item"], r["item"]))[1], "text": "", "std": r["std"],
                               "weight": r.get("weight"), "level": _loading_level(r["std"])} for r in rows],
                    "alpha": hq.get("alpha"), "rho_a": hq.get("rho_a"), "ave": hq.get("ave"), "cr": hq.get("cr"),
                    "htmt_max": None, "flags": flags})
    pairs = [(names.get(a, (a, a))[1], names.get(b, (b, b))[1], v) for (a, b), v in htmt.items()]
    return out, pairs


def trace_view(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The "Rechenweg" of an estimate (trace 2026-10-26): [{"state", "text", "anchor"}] from the data over the
    algorithm to the checks, and "spark": the points of a small line of the largest weight change per PLS iteration
    (log scale), or None."""
    fit = result.get("fit") or {}
    pls = result.get("method") == "pls"
    steps = [{"state": "ok", "anchor": "", "text": de_en("Daten: {n} vollständige Teilnahmen von {a}; die Aussagen standardisiert",
                                                          "Data: {n} complete participations of {a}; statements standardised",
                                                          n=result.get("n"), a=result.get("n_all"))
              if pls else de_en("Daten: N = {n}", "Data: N = {n}", n=result.get("n"))}]
    trace = fit.get("trace") or {}
    if pls:
        it = fit.get("iterations") or len(trace.get("changes") or [])
        scheme = de_en("Pfadgewichtung", "path weighting") if trace.get("scheme") != "factor" else de_en("Faktorgewichtung", "factor weighting")
        steps.append({"state": "ok" if fit.get("converged") else "warn", "anchor": "", "text": de_en(
            "PLS-Algorithmus ({s}): {k} Iterationen, bis sich kein Gewicht mehr um 10⁻⁷ änderte",
            "PLS algorithm ({s}): {k} iterations, until no weight changed by 10⁻⁷ any more", s=scheme, k=it)})
        if fit.get("stages"):
            steps.append({"state": "ok", "anchor": "", "text": de_en(
                "Konstrukte höherer Ordnung zweistufig: Stufe 1 schätzte die Teile, Stufe 2 nahm ihre Werte als Indikatoren",
                "Higher-order constructs in two stages: stage 1 estimated the parts, stage 2 took their scores as indicators")})
    else:
        est = ("WLSMV" if result.get("ordinal") else "FIML (MLR)" if result.get("missing") == "fiml" else
               de_en("Maximum Likelihood, robuste Standardfehler", "maximum likelihood, robust standard errors"))
        steps.append({"state": "ok" if fit.get("converged", True) else "warn", "anchor": "",
                      "text": de_en("Schätzung: {e}, konvergiert", "Estimation: {e}, converged", e=est)})
    checks = step_checks(result, boot) if result.get("mode") != "measurement" else None
    if checks:
        warn = sum(1 for s_, _ in checks["one"] if s_ == "warn")
        steps.append({"state": "warn" if warn else "ok", "anchor": "sem-step1", "text": de_en(
            "Schritt 1 · Messmodell: {k} Hinweise", "Step 1 · measurement model: {k} notes", k=warn) if warn else
            de_en("Schritt 1 · Messmodell: alle Kriterien erfüllt", "Step 1 · measurement model: all criteria met")})
        steps.append({"state": "", "anchor": "sem-step2", "text": de_en("Schritt 2 · Strukturmodell", "Step 2 · structural model")})
    if boot:
        steps.append({"state": "warn" if boot.get("unsure") else "ok", "anchor": "sem", "text": de_en(
            "Bootstrap: {d} Ziehungen, {f} ohne Lösung", "Bootstrap: {d} draws, {f} without a solution",
            d=boot.get("draws"), f=boot.get("failed") or 0)})
    else:
        steps.append({"state": "", "anchor": "sem", "text": de_en("Bootstrap: noch nicht gerechnet", "Bootstrap: not run yet")})
    if pls and result.get("mode") != "measurement":
        pred = result.get("predict")
        steps.append({"state": "ok" if pred else "", "anchor": "sem-predict" if pred else "", "text": de_en(
            "PLSpredict: {f} Teile", "PLSpredict: {f} folds", f=pred.get("folds")) if pred else
            de_en("PLSpredict: entfällt (Interaktionen oder keine Pfade)", "PLSpredict: not possible (interactions or no paths)")})
    spark = None
    changes = [c for c in trace.get("changes") or [] if c and c > 0]
    if len(changes) >= 2:
        import math

        logs = [math.log10(c) for c in changes]
        top, low = max(logs), min(min(logs), math.log10(trace.get("tol") or 1e-7))
        span = (top - low) or 1.0
        w = 116 / (len(logs) - 1)
        spark = " ".join(f"{2 + k * w:.1f},{2 + 20 * (top - v) / span:.1f}" for k, v in enumerate(logs))
    return {"steps": steps, "spark": spark}


def _loading_level(v: float) -> str | None:
    if v is None or v < 0:
        return None  # a negative loading has its own mark
    return "low" if v < LOADING_DROP else "mid" if v < LOADING_REFL else None


def step_checks(result: Mapping[str, Any], boot: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The two steps of the evaluation (two-step check 2026-10-26, E1, E2): first the measurement model, then the
    structural model (Hair et al., 2022). {"one": [(state, text)], "two": [...], "one_warn": bool}; state "ok",
    "warn" or "" (a number to read, not a criterion). Counts only, no overall verdict."""
    fit = result.get("fit") or {}
    cb = result.get("method") != "pls"
    mtable, _ = measurement_table(result)
    reflective = [c for c in mtable if c.get("ave") is not None]
    one, two = [], []

    def count(ok: int, total: int, text: str) -> None:
        if total:
            one.append(("ok" if ok == total else "warn", text.format(k=ok, n=total)))

    items = [i for c in reflective for i in c["items"] if i.get("std") is not None]
    count(sum(1 for i in items if i["std"] >= LOADING_REFL), len(items),
          de_en("Ladungen ab 0,70: {k} von {n}", "loadings from 0.70: {k} of {n}"))
    count(sum(1 for c in reflective if not {"alpha", "cr", "rel_high"} & set(c["flags"])), len(reflective),
          de_en("α und CR zwischen 0,70 und 0,95: {k} von {n}", "α and CR between 0.70 and 0.95: {k} of {n}"))
    count(sum(1 for c in reflective if "ave" not in c["flags"]), len(reflective),
          de_en("AVE ab 0,50: {k} von {n}", "AVE from 0.50: {k} of {n}"))
    upper = (boot or {}).get("htmt") or {}
    htmt = {pair: v for pair, v in ((fit.get("quality") or {}).get("htmt") or {}).items() if v is not None
            and not set(pair) & set((result.get("spec") or {}).get("products") or {})}
    if htmt:
        ok = sum(1 for pair, v in htmt.items()
                 if (upper[pair].get("upper95") if upper.get(pair) else v) < HTMT_MAX)
        count(ok, len(htmt), de_en("HTMT unter 0,85: {k} von {n} Paaren", "HTMT below 0.85: {k} of {n} pairs"))
    red = [r for r in redundancy_table(result, boot) if r.get("path") is not None]
    count(sum(1 for r in red if r["ok"]), len(red),
          de_en("Redundanzanalyse ab 0,70: {k} von {n}", "redundancy analysis from 0.70: {k} of {n}"))
    ftable = formative_table(result, boot)
    fitems = [i for c in ftable for i in c["items"]]
    count(sum(1 for i in fitems if i["vif_level"] != "high"), len(fitems),
          de_en("formative Aussagen mit VIF unter 5: {k} von {n}", "formative statements with a VIF below 5: {k} of {n}"))
    check = [i["code"] for i in fitems if i["verdict"] == "check"]
    if check:
        one.append(("warn", de_en("Weglassen prüfen: {c}", "consider leaving out: {c}", c=", ".join(check))))
    # step 2
    vifs = [v for v in (fit.get("vif") or {}).values() if v is not None]
    if vifs:
        bad = sum(1 for v in vifs if v >= VIF_MAX)
        two.append(("warn" if bad else "ok", de_en("VIF der Einflussgrößen unter 5: {k} von {n}",
                                                   "VIF of the predictors below 5: {k} of {n}", k=len(vifs) - bad, n=len(vifs))))
    rows = [r for r in (path_row(result, r["from"], r["to"], boot) for r in fit.get("paths") or []) if r]
    if rows and (cb or boot):
        sig = sum(1 for r in rows if r.get("p") is not None and r["p"] < ALPHA)
        two.append(("", de_en("Pfade mit p < ,05: {k} von {n}", "paths with p < .05: {k} of {n}", k=sig, n=len(rows))))
    elif rows:
        two.append(("", de_en("Pfade: Bootstrap fehlt", "paths: no bootstrap yet")))
    for r in r2_table(result):
        two.append(("", f"R² {r['label']} {_num(r['r2'], 'en' if english() else 'de')} · {r['word']}"))
    pred = predict_table(result)
    if pred and pred["items"]:
        better = sum(1 for i in pred["items"] if i["better"])
        two.append(("ok" if better == len(pred["items"]) else "", de_en(
            "PLSpredict: {k} von {n} Aussagen besser als ein lineares Modell",
            "PLSpredict: {k} of {n} statements better than a linear model", k=better, n=len(pred["items"]))))
    return {"one": one, "two": two, "one_warn": any(s == "warn" for s, _ in one)}


def weak_measurement(table: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The constructs of measurement_table whose measurement does not carry the paths (UI/UX audit 2026-10-09, X54):
    CR under CR_MIN or a statement with a negative loading (often a statement not reversed).
    [{"label", "cr", "low": bool, "negative": [codes]}], empty if every construct holds."""
    out = []
    for c in table:
        negative = [i["code"] for i in c["items"] if i.get("std") is not None and i["std"] < 0]
        if "cr" in c["flags"] or negative:
            out.append({"label": c["label"], "cr": c["cr"], "low": "cr" in c["flags"], "negative": negative})
    return out


def fit_marks(fit: Mapping[str, Any] | None) -> dict[str, bool]:
    """{"cfi": True/False, ...}: whether each index meets the orientation of Hu & Bentler (1999)."""
    if not fit or fit.get("method") != "ml" or not fit.get("df"):
        return {}
    rob = fit.get("robust_fit") or {}
    return {"cfi": fit.get("cfi") is not None and fit["cfi"] >= CFI_MIN,
            "tli": fit.get("tli") is not None and fit["tli"] >= CFI_MIN,
            "rmsea": fit.get("rmsea") is not None and fit["rmsea"] <= RMSEA_MAX,
            "srmr": fit.get("srmr") is not None and fit["srmr"] <= SRMR_MAX,
            "cfi_r": rob.get("cfi") is not None and rob["cfi"] >= CFI_MIN,
            "tli_r": rob.get("tli") is not None and rob["tli"] >= CFI_MIN,
            "rmsea_r": rob.get("rmsea") is not None and rob["rmsea"] <= RMSEA_MAX}


def residual_table(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The largest residual correlations of the covariance-based model (sem.RESIDUAL_TOP), [{"a", "b", "text_a",
    "text_b", "value", "large"}] with the statements' texts; large: above sem.RESIDUAL_MARK. Empty for PLS."""
    fit = result.get("fit") or {}
    if fit.get("method") != "ml":
        return []
    statements = result.get("statements") or {}
    products = (result.get("spec") or {}).get("products") or {}
    made = {i for items in (result.get("spec") or {}).get("latent", {}).values() for i in items if TIMES in i}
    out = []
    for a, b, v in fit.get("residuals") or []:
        if a in made or b in made or a in products or b in products:  # product indicators are not questions
            continue
        out.append({"a": a, "b": b, "text_a": statements.get(a, ""), "text_b": statements.get(b, ""), "value": v,
                    "large": round(abs(v), 2) > sem.RESIDUAL_MARK})  # as shown: −0,10 is not above 0,10
    return out[:5]


def jn_region(result: Mapping[str, Any], mod: Mapping[str, str]) -> dict[str, Any] | None:
    """The Johnson-Neyman region of a moderation by a number or construct (covariance-based): where w lies (in SD of
    w from its mean, model-implied SD) the path x -> y is significant at .05. {"kind", "bounds": [SD, ...]} (see
    sem.slope_region) or None (PLS, a 0/1 moderator, no errors)."""
    fit = result.get("fit") or {}
    if fit.get("method") != "ml" or (result.get("binary") or {}).get(mod["w"]):
        return None
    sd = (fit.get("latent_sd") or {}).get(mod["w"])
    pairs = [(mod["x"], mod["y"]), (mod["xw"], mod["y"])]
    v = sem.path_cov(fit, pairs)
    est = {(r["from"], r["to"]): r["est"] for r in fit.get("paths") or []}
    if v is None or not sd or any(p not in est for p in pairs):
        return None
    found = sem.slope_region(est[pairs[0]], est[pairs[1]], v[0, 0], v[0, 1], v[1, 1])
    return {"kind": found["kind"], "bounds": [b / sd for b in found["bounds"]]}


JN_RANGE = 3.0  # Johnson-Neyman bounds beyond ±3 SD of the moderator are named as such: hardly anyone lies there


def jn_text(region: Mapping[str, Any] | None, w: str) -> str:
    """The Johnson-Neyman region in words for the page."""
    if not region:
        return ""

    def at(v: float) -> str:
        shown = f"{v:+.2f}".replace("-", "−")
        if not english():
            shown = shown.replace(".", ",")
        return shown + (de_en(" (außerhalb ±3 SD)", " (beyond ±3 SD)") if abs(v) > JN_RANGE else "")

    kind, b = region["kind"], region["bounds"]
    if kind == "all":
        return de_en("Der Pfad ist für jeden Wert von {w} signifikant.", "The path is significant for every value of {w}.", w=w)
    if kind == "none":
        return de_en("Der Pfad ist für keinen Wert von {w} signifikant.", "The path is significant for no value of {w}.", w=w)
    if kind == "outside":
        return de_en("Der Pfad ist signifikant, wo {w} unter {a} SD oder über {b} SD liegt.",
                     "The path is significant where {w} lies below {a} SD or above {b} SD.", w=w, a=at(b[0]), b=at(b[1]))
    if kind == "inside":
        return de_en("Der Pfad ist signifikant, wo {w} zwischen {a} SD und {b} SD liegt.",
                     "The path is significant where {w} lies between {a} SD and {b} SD.", w=w, a=at(b[0]), b=at(b[1]))
    if kind == "above":
        return de_en("Der Pfad ist signifikant, wo {w} über {a} SD liegt.", "The path is significant where {w} lies above {a} SD.",
                     w=w, a=at(b[0]))
    return de_en("Der Pfad ist signifikant, wo {w} unter {a} SD liegt.", "The path is significant where {w} lies below {a} SD.",
                 w=w, a=at(b[0]))


def error_text(result: Mapping[str, Any]) -> str:
    """Why there is no estimate, in words."""
    reason = result.get("error")
    if reason == "few":
        if result.get("method") == "pls":
            return de_en("Zu wenige vollständige Teilnahmen: {n} von mindestens {need} (Festlegung von Askurious: "
                         "mindestens {min}, und zehnmal so viele wie die meisten Pfade, die auf ein Konstrukt zeigen).",
                         "Too few complete participations: {n} of at least {need} (set by Askurious: at least {min}, "
                         "and ten times the largest number of paths pointing at one construct).",
                         n=result.get("n", 0), need=result.get("need"), min=MIN_N)
        return de_en("Zu wenige vollständige Teilnahmen: {n} von mindestens {need} (Festlegung von Askurious: "
                     "mindestens {min}, und {k} je frei geschätztem Parameter).",
                     "Too few complete participations: {n} of at least {need} (set by Askurious: at least {min}, and "
                     "{k} per freely estimated parameter).",
                     n=result.get("n", 0), need=result.get("need"), min=MIN_N, k=PER_PARAMETER)
    texts: dict[Any, tuple[str, str]] = {
        "covpath": ("Zwischen zwei Größen stehen ein Pfad und ein Zusammenhang ohne Richtung zugleich; das lässt sich "
                    "nicht schätzen.", "Two variables are linked by a path and by a relationship without a direction "
                    "at once; that cannot be estimated."),
        "converge": ("Die Schätzung hat keine Lösung gefunden (keine Konvergenz). Oft hilft ein Konstrukt mit mehr "
                     "Aussagen oder ein einfacheres Modell.", "The estimation found no solution (no convergence). A "
                     "construct with more statements or a simpler model often helps."),
        "cyclic": ("Die Hypothesen bilden einen Kreis (A wirkt auf B und B auf A); das Modell schätzt nur Wirkungen "
                   "in eine Richtung.", "The hypotheses form a circle (A affects B and B affects A); the model only "
                   "estimates effects in one direction."),
        "singular": ("Zwei Spalten des Modells hängen genau voneinander ab (z. B. dieselbe Aussage zweimal).",
                     "Two columns of the model depend exactly on each other (e.g. the same statement twice)."),
        "constant": ("Eine Aussage oder Frage des Modells streut nicht: Alle antworten gleich.",
                     "A statement or question of the model does not vary: everybody answers the same."),
        "indicators": ("Ein Konstrukt braucht mindestens zwei Aussagen.", "A construct needs at least two statements."),
        "ordinal_metric": ("Für geordnete Kategorien (WLSMV) darf jede Frage des Modells höchstens zehn verschiedene "
                           "Antworten haben; hier hat eine mehr (z. B. ein Alter in Jahren). Im Studienplan „als Zahlen "
                           "(ML)“ wählen oder die Frage aus dem Modell nehmen.",
                           "For ordered categories (WLSMV) every question of the model may have at most ten different "
                           "answers; one here has more (e.g. an age in years). Choose “as numbers (ML)” in the research "
                           "plan or take the question out of the model."),
        "ordinal_model": ("Geordnete Kategorien (WLSMV) gehen nicht mit Einzelfragen mit Reliabilität, formativen "
                          "Konstrukten oder einer einzelnen Frage, die erklärt wird und selbst weiter wirkt (Mittler).",
                          "Ordered categories (WLSMV) do not go with single questions with a reliability, formative "
                          "constructs or a single question that is explained and acts further itself (mediator)."),
        "extreme": ("Die Schätzung ist gekippt: Sie liefert unmögliche Werte (standardisierte Pfade weit über 1, ein R² "
                    "unter 0 oder ein negatives χ²). Meist sind die Antworten ohne Zusammenhänge, etwa Test- oder "
                    "Zufallsdaten, oder zwei Einflussgrößen messen fast dasselbe. Mit echten Daten oder einem "
                    "einfacheren Modell neu rechnen.",
                    "The estimate has collapsed: it gives impossible values (standardised paths far above 1, an R² "
                    "below 0 or a negative χ²). Usually the answers have no relations, e.g. test or random data, or "
                    "two predictors measure almost the same. Compute again with real data or a simpler model."),
    }
    de, en = texts.get(reason, ("Das Modell ließ sich nicht schätzen.", "The model could not be estimated."))
    return en if english() else de
