"""A structural equation model as an R script (lavaan, seminr), so that the analysis can be repeated outside
Askurious (app/sem/model.py)."""
from collections.abc import Callable, Iterable, Mapping
from typing import Any, TypeVar

from app import brand
from app.sem import base as sem
from app.sem import model as sem_model  # BOOT_DRAWS read when the script is written (tests set it)
from app.sem.model import SINGLE, TIMES, build, method_of

Spec = dict[str, Any]
K = TypeVar("K")

# --- the model as an R script (lavaan, seminr) -------------------------------------------------------------------

def _r_name(text: str) -> str:
    import re

    name = re.sub(r"[^A-Za-z0-9_]", "_", text)
    return name if name[:1].isalpha() else "v_" + name


_R_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _r_str(text: object) -> str:
    r"""A text as an R string literal in double quotes: backslash and quote escaped, line breaks and tabs written as
    \n \r \t, other control characters left out. Answer codes and group names come from the editor or an
    imported survey file; put in raw, `2", system("…"), "x` ran as R code in the researcher's R session
    (audit 2026-10-13, DA-1)."""
    out = []
    for ch in str(text):
        if ch in _R_ESCAPES:
            out.append(_R_ESCAPES[ch])
        elif ch >= " " and ch != "\x7f":
            out.append(ch)
    return '"' + "".join(out) + '"'


def _r_comment(text: object) -> str:
    """A text for an R comment (also inside the single-quoted lavaan model): one line, without control characters,
    quotes or backslashes that would end the comment or the model string (audit 2026-10-13, DA-1)."""
    text = " ".join(str(text).split())
    return "".join(ch for ch in text if ch >= " " and ch not in "\x7f'\"\\`")


def _r_unique(keys: Iterable[K], make: Callable[[K], str], used: Iterable[str] = ()) -> dict[K, str]:
    """{key: R name} with every name once: names that only differ in characters R does not take ("Größe" and
    "Grüße" both give "Gr__e") get a number (audit 2026-10-12, SEM-10 c). used: names already taken."""
    out, taken = {}, set(used)
    for key in keys:
        base = name = make(key)
        k = 2
        while name in taken:
            name = f"{base}_{k}"
            k += 1
        taken.add(name)
        out[key] = name
    return out


def _r_lines(spec: Spec, names: Mapping[str, str], mark: Mapping[tuple[str, str], list[str]] | None = None,
             number: Any = None) -> dict[str, Any]:
    """The lavaan lines of a model: measurement, regressions with labels p1, p2, ... (the paths `mark` of a
    moderation by groups with one label per group instead: {(x, y): [labels]}), the free covariances of the exogenous
    variables, the covariances of relations without a direction. ({"lines", "labels"}.)"""
    out = []
    for lv, items in spec["latent"].items():
        out.append(f"  {names[lv]} =~ " + " + ".join(_r_name(i) for i in items))
    for h, parts in (spec.get("higher") or {}).items():  # second order (point 8)
        out.append(f"  {names[h]} =~ " + " + ".join(names[p] for p in parts))
    labels, k = {}, 0
    for target in dict.fromkeys(b for _, b in spec["paths"]):
        terms = []
        for a, b in spec["paths"]:
            if b == target:
                if mark and (a, b) in mark:
                    terms.append(f"c({', '.join(mark[(a, b)])})*{names[a]}")
                    continue
                k += 1
                labels[(a, b)] = f"p{k}"
                terms.append(f"p{k}*{names[a]}" if mark is None else names[a])
        out.append(f"  {names[target]} ~ " + " + ".join(terms))
    # the exogenous variables covary freely, as in the app; written out, with fixed.x = FALSE also between observed
    # ones and between a construct and an observed one (audit 2026-10-06, SEM-6)
    endo = sem.endogenous(spec) | sem.lower(spec)
    exo = [v for v in list(spec["latent"]) + list(spec.get("higher") or {}) + spec["observed"] if v not in endo]
    for i in range(len(exo)):
        for j in range(i + 1, len(exo)):
            out.append(f"  {names[exo[i]]} ~~ {names[exo[j]]}")
    # relations without a direction (F4): between exogenous ones written above, else between the residuals
    for a, b in spec.get("cov", ()):
        if a in endo or b in endo:
            out.append(f"  {names[a]} ~~ {names[b]}")
    return {"lines": out, "labels": labels}


def _r_columns(spec: Spec, observed: Mapping[str, str]) -> list[str]:
    """The data columns of a model in R (indicators and observed variables), without the columns of interaction
    terms, which are built from them."""
    products = spec.get("products") or {}
    out = [_r_name(i) for lv, items in spec["latent"].items() if lv not in products for i in items]
    out += [observed.get(o) or _r_name(o) for o in spec["observed"] if o not in products]
    return list(dict.fromkeys(out))


def _r_invariance(survey: Any, model: Spec, names: Mapping[str, str], observed: Mapping[str, str],
                  en: bool) -> list[str]:
    """R lines for the test of measurement invariance (point 4): the measurement model in the groups, level by level
    (group.equal), compared with the scaled difference test, and the fit of each level."""
    from app import study_plan

    key = study_plan.plan_of(survey)["sem"]["invariance"]
    spec = model["spec"]
    gone = set(spec.get("products") or {}) | set(spec.get("single") or {}) | set(spec.get("formative") or ())
    latent = {lv: items for lv, items in spec["latent"].items() if lv not in gone}
    if not key or not latent:
        return []
    column = "lang" if key == study_plan.LANG_GROUPS else _r_name(key)
    items = [_r_name(i) for its in latent.values() for i in its]
    lines = ["", "# " + ("measurement invariance across the groups of the plan (configural, metric, scalar, strict); "
                         "groups with fewer than 50 complete cases are left out on the results page" if en else
                         "Messinvarianz über die Gruppen des Plans (konfigural, metrisch, skalar, strikt); Gruppen unter "
                         "50 vollständigen Fällen lässt die Ergebnisseite weg"),
             "messung <- '", *[f"  {names[lv]} =~ " + " + ".join(_r_name(i) for i in its) for lv, its in latent.items()], "'",
             f"daten_g <- daten[complete.cases(daten[, c({', '.join(_r_str(c) for c in items + [column])})]), ]",
             f"daten_g <- daten_g[daten_g[[{_r_str(column)}]] %in% names(which(table(daten_g[[{_r_str(column)}]]) >= 50)), ]"]
    steps = [("konfigural", "configural", "NULL"), ("metrisch", "metric", 'c("loadings")'),
             ("skalar", "scalar", 'c("loadings", "intercepts")'),
             ("strikt", "strict", 'c("loadings", "intercepts", "residuals")')]
    for de, eng, equal in steps:
        lines.append(f'fit_{eng} <- cfa(messung, data = daten_g, group = {_r_str(column)}, estimator = "MLM"'
                     + (f", group.equal = {equal}" if equal != "NULL" else "") + ")")
    lines += ['lavTestLRT(fit_configural, fit_metric, fit_scalar, fit_strict, method = "satorra.bentler.2001")',
              'sapply(list(konfigural = fit_configural, metrisch = fit_metric, skalar = fit_scalar, strikt = fit_strict), '
              'fitMeasures, c("chisq", "df", "cfi", "rmsea", "srmr", "cfi.robust", "rmsea.robust"))',
              "# " + ("latent means (scalar model): the rows ~1 of the constructs" if en else
                      "latente Mittelwerte (skalares Modell): die Zeilen ~1 der Konstrukte"),
              'subset(parameterEstimates(fit_scalar), op == "~1" & lhs %in% c('
              + ", ".join(_r_str(names[lv]) for lv in latent) + "))"]
    return lines


def _r_single(spec: Spec, model: str, frame: str, en: bool) -> list[str]:
    """R lines that fix the error variance of each single question of the model at (1 - reliability) of its variance
    (divided by N, as the ML sample covariance), appended to the model string (SEM extensions 2026-10-17, 7)."""
    out = []
    for code, rel in (spec.get("single") or {}).items():
        col = _r_name(code + SINGLE)
        out.append(f'{model} <- paste0({model}, "\\n  {col} ~~ ", (1 - {rel:g}) * var({frame}${col}) * '
                   f'(nrow({frame}) - 1) / nrow({frame}), "*{col}")  # '
                   + (f"reliability {rel:.2f} assumed" if en else f"Reliabilität {rel:.2f} angenommen".replace(".", ",")))
    return out


def _r_complete(frame: str, source: str, columns: Iterable[str], en: bool, rows: str | None = None) -> list[str]:
    """R lines that keep in `frame` the rows `rows` of `source` that are complete in the columns of a model
    (listwise, as the app: the products are centred over these cases; audit 2026-10-12, SEM-9 and SEM-3)."""
    quoted = ", ".join(_r_str(c) for c in columns)
    out = ["# " + ("the complete cases of the columns of the model (listwise), as on the results page" if en else
                   "die vollständigen Fälle der Spalten des Modells (listenweise), wie auf der Ergebnisseite")]
    if rows:
        out.append(f"{frame} <- {source}[{rows}, ]")
        source = frame
    out.append(f"{frame} <- {source}[complete.cases({source}[, c({quoted})]), ]")
    return out


def _r_products(spec: Spec, observed: Mapping[str, str], en: bool, frame: str = "daten") -> list[str]:
    """R lines that build the columns of the interaction terms in the data frame `frame` as the app does (double mean
    centred products, Lin et al., 2010; in R with semTools::indProd), over the complete cases of the model, which
    `frame` holds (_r_complete)."""
    products = spec.get("products") or {}
    if not products:
        return []
    out = ["library(semTools)", "# " + ("interaction terms (moderation): products of the centred indicators, centred "
                                        "again, over the complete cases of the model, as in the app" if en else
                                        "Wechselwirkungen (Moderation): Produkte der zentrierten Indikatoren, erneut "
                                        "zentriert, über die vollständigen Fälle des Modells, wie in der App")]

    def col(code: str) -> str:
        return observed.get(code) or _r_name(code)

    for name, part in products.items():
        pairs = part["pairs"]
        if part["kind"] == "oo":
            a, b, c = col(pairs[0][0]), col(pairs[0][1]), col(name)
            out += [f"{frame}${c} <- ({frame}${a} - mean({frame}${a})) * ({frame}${b} - mean({frame}${b}))",
                    f"{frame}${c} <- {frame}${c} - mean({frame}${c})"]
            continue
        first, second = [p[0] for p in pairs], [p[1] for p in pairs]
        match = part["kind"] == "ll"
        var1 = list(dict.fromkeys(first))
        var2 = list(dict.fromkeys(second))
        quote = (lambda codes: ", ".join(_r_str(col(c)) for c in codes))
        made = ", ".join(_r_str(_r_name(f"{a}{TIMES}{b}")) for a, b in pairs)
        out.append(f"{frame} <- indProd({frame}, var1 = c({quote(var1)}), var2 = c({quote(var2)}), match = "
                   f"{'TRUE' if match else 'FALSE'}, meanC = TRUE, residualC = FALSE, doubleMC = TRUE, namesProd = c({made}))")
    return out + [""]


def _r_conditional(model: Spec, names: Mapping[str, str], labels: Mapping[tuple[str, str], str],
                   observed: Mapping[str, str], en: bool) -> list[str]:
    """R lines with the simple slopes of each interaction term and the conditional indirect effects of a moderated
    mediation, standardised from the model-implied SDs as on the results page (audit 2026-10-12, SEM-4, SEM-10 a,
    decision 8): w one SD below and above its mean, a 0/1 moderator at 0 and 1."""
    out = []
    for n, entry in sorted((model.get("hyps") or {}).items()):
        mods = entry.get("moderations") or []
        if len(mods) != 1 or entry.get("errors"):
            continue
        mod = mods[0]
        main, inter = labels.get((mod["x"], mod["y"])), labels.get((mod["xw"], mod["y"]))
        if not main or not inter:
            continue
        w = names[mod["w"]]
        if (model["vars"].get(mod["w"]) or {}).get("coding"):
            at, where = f"c(0, 1) - mean(daten_m${observed.get(mod['w']) or _r_name(mod['w'])})", "w = 0, w = 1"
        else:
            at, where = f'c(-1, 1) * sd_["{w}"]', "−1 SD, +1 SD"
        out += ["", f"# H{n}: " + (f"simple slopes ({where}), standardised with the model-implied SDs (cov.all)" if en
                                   else f"einfache Steigungen ({where}), standardisiert mit den modellimplizierten SDs "
                                   "(cov.all)"),
                'sd_ <- sqrt(diag(lavInspect(fit, "cov.all")))', "co <- coef(fit)", f"stellen <- {at}",
                f'(co["{main}"] + co["{inter}"] * stellen) * sd_["{names[mod["x"]]}"] / sd_["{names[mod["y"]]}"]']
        t = entry.get("modmed")
        if t:
            stage, x, m, y, _ = t
            other = labels.get((m, y)) if stage == "a" else labels.get((x, m))
            if other:  # the moderated path times the other one, in SD of y per SD of x
                out += ["# " + ("conditional indirect effects (standardised)" if en else
                                "bedingte indirekte Effekte (standardisiert)"),
                        f'(co["{main}"] + co["{inter}"] * stellen) * co["{other}"] * sd_["{names[x]}"] / sd_["{names[y]}"]']
    return out


def lavaan_syntax(survey: Any) -> str | None:
    """The lines of the main model in lavaan syntax, as the R script writes them (SEM extensions 2026-10-17, point
    18): to paste into the SEM modules of JASP and jamovi (SEMLj) or into R. None without a model."""
    script = r_script(survey, "daten.rds", "en")
    if not script:
        return None
    lines = script.split("\n")
    try:
        start = lines.index("modell <- '") + 1
        end = lines.index("'", start)
    except ValueError:
        return None
    return "\n".join(line.strip() for line in lines[start:end])


def r_script(survey: Any, rds_name: str, lang: str = "de") -> str | None:
    """An R script that reads the .rds export and fits the model of the plan with lavaan (and, for PLS, seminr), so
    that the numbers can be checked and taken further (concept E11). None when the survey has no model."""
    model = build(survey)
    if model is None or model.get("error"):
        return None
    spec = model["spec"]
    en = lang == "en"
    group_models = model.get("groups") or {}
    every_spec = [spec] + [g["spec"] for g in group_models.values()]
    latent = _r_unique(dict.fromkeys(lv for s in every_spec for lv in list(s["latent"]) + list(s.get("higher") or {})),
                       lambda lv: "F_" + _r_name(lv))
    products = {k: v for s in every_spec for k, v in (s.get("products") or {}).items()}
    dummy_of = {node: (code, value) for code, info in model["vars"].items() for node, _, value in info.get("dummies") or ()}
    codes = list(dict.fromkeys(o for s in every_spec for o in s["observed"]))
    # columns of the export keep their names; what the script makes (products, dummies, 0/1 codings) gets a name of
    # its own that no other column has
    made = [c for c in codes if c in products or c in dummy_of or (model["vars"].get(c) or {}).get("coding")]
    observed = {c: _r_name(c) for c in codes if c not in made}
    taken = set(observed.values()) | {_r_name(i) for s in every_spec for items in s["latent"].values() for i in items}
    observed.update(_r_unique(made, lambda c: _r_name(c) + ("_01" if c not in products and c not in dummy_of else ""),
                              used=taken))
    recode = []
    for code in made:
        if code in products:  # an interaction of two numbers: its column is built below
            continue
        name = observed[code]
        if code in dummy_of:  # one group of a variable with more than two: 1 for it, 0 for the others (stage 3)
            source, value = dummy_of[code]
            column = _r_name(source)
            recode.append(f'daten${name} <- ifelse(is.na(daten${column}), NA, as.numeric(as.character(daten${column}) == {_r_str(value)}))')
            continue
        info = model["vars"][code]
        zero, one = info["coding"]
        column = _r_name(code)
        recode.append(f'daten${name} <- ifelse(as.character(daten${column}) == {_r_str(one)}, 1, '
                      f'ifelse(as.character(daten${column}) == {_r_str(zero)}, 0, NA))  # {_r_comment(info.get("coded", ""))}')
    names = {**latent, **observed}
    lines = [f"# {'Structural equation model of the survey' if en else 'Strukturgleichungsmodell der Befragung'} "
             f"„{_r_comment(survey.title)}“ ({_r_comment(brand.name())})",
             "# " + ("Data: the R export (.rds) of the same data pool; missing values are NA, cases with gaps in the "
                     "columns of a model are left out (listwise), as on the results page." if en else
                     "Daten: der R-Export (.rds) desselben Datenpools; fehlende Werte sind NA, Fälle mit Lücken in den "
                     "Spalten eines Modells fallen weg (listenweise), wie auf der Ergebnisseite."),
             '# install.packages(c("lavaan", "seminr"))', "# lavaan: " + _r_comment(sem.ROSSEEL), "",
             "library(lavaan)", f'daten <- readRDS({_r_str(rds_name)})',
             "# " + ("numbers without their value labels (haven_labelled), as lavaan and seminr expect them" if en else
                     "Zahlen ohne Wertelabels (haven_labelled), wie lavaan und seminr sie erwarten"),
             "daten[] <- lapply(daten, function(x) if (is.numeric(x)) as.numeric(x) else x)", ""]
    # a single question with a fixed reliability (point 7): its own column for the construct of one indicator
    singles = {code: rel for s_ in every_spec for code, rel in (s_.get("single") or {}).items()}
    for code in singles:
        recode.append(f"daten${_r_name(code + SINGLE)} <- daten${_r_name(code)}  # "
                      + ("single question as a construct" if en else "Einzelfrage als Konstrukt"))
    lines += recode + ([""] if recode else [])
    if spec.get("missing") == "fiml":  # point 2: every case with at least one value in the model
        quoted = ", ".join(_r_str(c) for c in _r_columns(spec, observed))
        lines += ["# " + ("every case with at least one value in the columns of the model: full information ML "
                          "(missing = \"ml\"), as on the results page" if en else
                          "jeder Fall mit mindestens einem Wert in den Spalten des Modells: Full Information ML "
                          "(missing = \"ml\"), wie auf der Ergebnisseite"),
                  f"daten_m <- daten[rowSums(!is.na(daten[, c({quoted})])) > 0, ]", ""]
    else:
        lines += _r_complete("daten_m", "daten", _r_columns(spec, observed), en) + [""]
    lines += _r_products(spec, observed, en, "daten_m")
    found = _r_lines(spec, names)
    model_lines, labels = found["lines"], found["labels"]
    for n, (x, m, y) in enumerate(spec["indirect"], 1):
        model_lines.append(f"  ind{n} := {labels[(x, m)]}*{labels[(m, y)]}  # {_r_comment(f'{x} -> {m} -> {y}')}")
    for n, (stage, x, m, y, xw) in enumerate(spec.get("modmed") or (), 1):
        # the index of moderated mediation (Hayes, 2015): a3·b or a·b3 (audit 2026-10-12, SEM-10 a)
        inter, other = (labels[(xw, m)], labels[(m, y)]) if stage == "a" else (labels[(xw, y)], labels[(x, m)])
        model_lines.append(f"  imm{n} := {inter}*{other}  # {_r_comment(f'{xw}: {x} -> {m} -> {y}')}")
    lines += ["modell <- '", *model_lines, "'", *_r_single(spec, "modell", "daten_m", en), "",
              "# " + ("as on the results page: ML, robust errors and Satorra-Bentler test (MLM); fixed.x = FALSE: "
                      "variances and covariances of observed exogenous variables are estimated, as in the app" if en else
                      "wie auf der Ergebnisseite: ML, robuste Standardfehler und Satorra-Bentler-Test (MLM); fixed.x = "
                      "FALSE: Varianzen und Kovarianzen beobachteter exogener Größen werden geschätzt, wie in der App"),
              "# " + ("CFI, TLI and RMSEA: lavaan's cfi, tli, rmsea are the normal-theory values the page shows" if en else
                      "CFI, TLI und RMSEA: lavaans cfi, tli, rmsea sind die normaltheoretischen Werte der Seite"),
              ('fit <- sem(modell, data = daten_m, ordered = TRUE, estimator = "WLSMV")' if spec.get("ordinal") else
               'fit <- sem(modell, data = daten_m, estimator = "MLR", missing = "ml", fixed.x = FALSE)'
               if spec.get("missing") == "fiml" else 'fit <- sem(modell, data = daten_m, estimator = "MLM", fixed.x = FALSE)'),
              'summary(fit, fit.measures = TRUE, standardized = TRUE, rsquare = TRUE)',
              'fitMeasures(fit, c("chisq", "df", "pvalue", "chisq.scaled", "pvalue.scaled", "cfi", "tli", "rmsea", '
              '"rmsea.ci.lower", "rmsea.ci.upper", "srmr", "cfi.robust", "tli.robust", "rmsea.robust"))',
              "# " + ("the largest residual correlations, as the diagnosis on the results page" if en else
                      "die größten Residualkorrelationen, wie die Diagnose auf der Ergebnisseite"),
              'residuals(fit, type = "cor")$cov',
              "# " + ("modification indices only to understand the misfit; freeing paths after them fits the model to "
                      "chance (MacCallum et al., 1992)" if en else
                      "Modifikationsindizes nur, um den Misfit zu verstehen; Pfade danach freizugeben passt das Modell an "
                      "den Zufall an (MacCallum et al., 1992)"),
              "# modindices(fit, sort. = TRUE, maximum.number = 10)"]
    lines += _r_conditional(model, names, labels, observed, en)
    if spec["indirect"] or spec.get("modmed"):
        # the interval of the standardised indirect effect, as the page bootstraps it (audit 2026-10-06, SEM-5)
        lines += ["", "# " + ("indirect effects and indices of moderated mediation (rows :=): percentile bootstrap of "
                              "the standardised values (std.all), as on the results page; ML without the robust "
                              "correction, a draw without a solution is NA and left out. Other random draws than the "
                              "app's: the bounds differ a little." if en else
                              "indirekte Effekte und Indizes der moderierten Vermittlung (Zeilen :=): Perzentil-Bootstrap "
                              "der standardisierten Werte (std.all), wie auf der Ergebnisseite; ML ohne robuste "
                              "Korrektur, eine Ziehung ohne Lösung ist NA und fällt weg. Andere Zufallsziehungen als in "
                              "der App: Die Grenzen weichen etwas ab."),
                  "set.seed(1)",
                  ('fit_ml <- sem(modell, data = daten_m, ordered = TRUE, estimator = "WLSMV", se = "none", '
                   'test = "none")' if spec.get("ordinal") else
                   'fit_ml <- sem(modell, data = daten_m, missing = "ml", fixed.x = FALSE)' if spec.get("missing") == "fiml"
                   else 'fit_ml <- sem(modell, data = daten_m, fixed.x = FALSE)'),
                  "std <- standardizedSolution(fit_ml)",
                  f"boot_std <- bootstrapLavaan(fit_ml, R = {sem_model.BOOT_DRAWS}, FUN = function(f) standardizedSolution(f, "
                  "se = FALSE, zstat = FALSE, pvalue = FALSE, ci = FALSE)$est.std)",
                  'ind <- std$op == ":="',
                  "data.frame(" + ("effect" if en else "effekt") + " = std$lhs[ind], beta = std$est.std[ind], "
                  "t(apply(boot_std[, ind, drop = FALSE], 2, quantile, probs = c(0.025, 0.975), na.rm = TRUE)))"]
    for number, g in group_models.items():
        # a moderation by groups: the model without the moderator in each group, loadings equal, x -> y compared
        gspec = g["spec"]
        info = model["vars"].get(g["w"]) or {}
        levels = list(info.get("groups") or info.get("coding") or ("0", "1"))
        column = _r_name(g["w"])
        pairs = [(x, y) for x in g["x"] for y in g["y"]]
        mark = {}
        for j, pair in enumerate(pairs, 1):
            tag = f"{number}" if len(pairs) == 1 else f"{number}_{j}"
            mark[pair] = ([f"a{tag}", f"b{tag}"] if len(levels) == 2 else [f"g{k}_{tag}" for k in range(1, len(levels) + 1)])
        found = _r_lines(gspec, names, mark=mark, number=number)
        if len(levels) == 2:
            tests = [f"  d{tag[1:]} := {b} - {a}" for tag, (a, b) in ((lab[0], lab) for lab in mark.values())]
            ask = f'subset(parameterEstimates(fit_h{number}), label %in% c({", ".join(chr(34) + t + chr(34) for lab in mark.values() for t in lab + ["d" + lab[0][1:]])}))'
        else:
            tests = []
            ask = "lavTestWald(fit_h{n}, constraints = \"{c}\")".format(
                n=number, c="; ".join(f"{lab[0]} == {other}" for lab in mark.values() for other in lab[1:]))
        quoted = ", ".join(_r_str(v) for v in levels)
        frame = f"daten_h{number}"
        lines += ["", f"# H{number}: " + ("moderation by groups: the same model in each group with equal loadings, the "
                                         "path compared (Wald test)" if en else
                                         "Moderation durch Gruppen: dasselbe Modell in jeder Gruppe mit gleichen "
                                         "Ladungen, der Pfad verglichen (Wald-Test)"),
                  f"modell_h{number} <- '", *found["lines"], *tests, "'",
                  *_r_complete(frame, "daten", _r_columns(gspec, observed), en,
                               rows=f"as.character(daten${column}) %in% c({quoted})"),
                  *_r_single(gspec, f"modell_h{number}", frame, en),
                  *_r_products(gspec, observed, en, frame),
                  f'fit_h{number} <- sem(modell_h{number}, data = {frame}, group = {_r_str(column)}, '
                  f'group.label = c({quoted}), group.equal = "loadings", estimator = "MLM", fixed.x = FALSE)',
                  ask]
    lines += _r_invariance(survey, model, names, observed, en)
    if getattr(survey, "sampling", None) is not None:  # a diary study: entries nested in persons (point 10)
        import re

        # without the labels (they would make the levels equal) and the defined effects (":=", ind1 = p1*p2)
        bare = [re.sub(r"\bp\d+\*", "", line) for line in found["lines"] if ":=" not in line]
        lines += ["", "# " + ("Diary study: the entries are nested in persons. A two-level model (lavaan, cluster = "
                              "\"person\"): the same paths within persons (level 1) and between them (level 2). Level 2 "
                              "needs enough persons (rule of thumb: 50 or more); not on the results page." if en else
                              "Tagebuchstudie: Die Einträge sind in Personen geschachtelt. Ein Zweiebenen-Modell (lavaan, "
                              "cluster = \"person\"): dieselben Pfade innerhalb der Personen (Ebene 1) und zwischen ihnen "
                              "(Ebene 2). Ebene 2 braucht genug Personen (Faustregel: 50 und mehr); nicht auf der "
                              "Ergebnisseite."),
                  "modell_2e <- '", "level: 1", *bare, "level: 2", *bare, "'",
                  'fit_2e <- sem(modell_2e, data = daten_m, cluster = "person")',
                  "summary(fit_2e, fit.measures = TRUE, standardized = TRUE)"]
    if method_of(survey) == "pls":
        lines += ["", "# " + ("the same model with PLS-SEM (seminr)" if en else "dasselbe Modell mit PLS-SEM (seminr)")]
        if not spec["paths"]:  # the measurement model alone: seminr needs a structural model (SEM-10 b)
            lines.append("# " + ("seminr estimates no model without paths; the measurement model of all scales is the "
                                 "confirmatory factor analysis above (lavaan). The app's PLS weights without paths: "
                                 "factor weighting, every construct with every other." if en else
                                 "seminr schätzt kein Modell ohne Pfade; das Messmodell aller Skalen rechnet oben lavaan "
                                 "(konfirmatorische Faktorenanalyse). Die PLS-Gewichte der App ohne Pfade: "
                                 "Faktorgewichtung, jedes Konstrukt mit jedem anderen."))
            return "\n".join(lines) + "\n"
        lines += ["library(seminr)", "messung <- constructs("]
        formative = set(spec.get("formative") or ())  # mode B (point 9)
        parts = [f'  composite("{latent[lv]}", c({", ".join(chr(34) + _r_name(i) + chr(34) for i in items)})'
                 + (", weights = mode_B)" if lv in formative else ")")
                 for lv, items in spec["latent"].items() if lv not in products]
        parts += [f'  composite("{observed[o]}", single_item("{observed[o]}"))' for o in spec["observed"]
                  if o not in products]
        # constructs of a higher order (higher-order constructs 2026-10-26): seminr's two_stage is the embedded
        # variant (repeated indicators in stage 1); the app uses the disjoint one, so the numbers can differ slightly
        for h, lows in (spec.get("higher") or {}).items():
            dims = ", ".join(chr(34) + latent[l] + chr(34) for l in lows)
            parts.append(f'  higher_composite("{latent[h]}", c({dims}), method = two_stage'
                         + (", weights = mode_B)" if h in formative else ")"))
        # interactions in two stages, as in the app (Hair et al., 2022)
        for name, part in (spec.get("products") or {}).items():
            names[name] = f"{names[part['x']]}*{names[part['w']]}"
            parts.append(f'  interaction_term(iv = "{names[part["x"]]}", moderator = "{names[part["w"]]}", '
                         'method = two_stage)')
        lines += [",\n".join(parts), ")", "struktur <- relationships("]
        if spec.get("cov"):
            lines.append("# " + ("relations without a direction are not part of a PLS model; the app reports the "
                                 "correlation of the construct scores" if en else
                                 "Zusammenhänge ohne Richtung kennt ein PLS-Modell nicht; die App berichtet die "
                                 "Korrelation der Konstruktwerte"))
        lines += [",\n".join(f'  paths(from = "{names[a]}", to = "{names[b]}")' for a, b in spec["paths"]), ")",
                  "# " + ("the complete cases of the model (daten_m): seminr would otherwise replace missing values "
                          "by the mean (audit 2026-10-12, SEM-3)" if en else
                          "die vollständigen Fälle des Modells (daten_m): seminr ersetzte fehlende Werte sonst durch den "
                          "Mittelwert (Audit 2026-10-12, SEM-3)"),
                  "pls <- estimate_pls(data = daten_m, measurement_model = messung, structural_model = struktur)",
                  "summary(pls)", f"summary(bootstrap_model(pls, nboot = {sem_model.BOOT_DRAWS}, seed = 1))",
                  "# " + ("f², adjusted R² and VIF as on the results page: summary(pls)$fSquare, $paths, $vif_antecedents"
                          if en else "f², korrigiertes R² und VIF wie auf der Ergebnisseite: summary(pls)$fSquare, "
                          "$paths, $vif_antecedents"),
                  "# " + ("PLSpredict (10 folds, earliest antecedents; other random folds than the app's)" if en else
                          "PLSpredict (10 Teile, früheste Einflussgrößen; andere Zufallsteilung als in der App)"),
                  "summary(predict_pls(pls, technique = predict_EA, noFolds = 10))"]
        lines += _r_redundancy(model, latent, en)
    return "\n".join(lines) + "\n"


def _r_redundancy(model: Spec, latent: Mapping[str, Any], en: bool) -> list[str]:
    """R lines (seminr) of the redundancy analyses of the formative constructs (formative check 2026-10-26): each on
    its own complete cases, as on the results page."""
    out = []
    for k, e in enumerate(model.get("redundancy") or [], 1):
        parts = e.get("parts") or []  # a formative construct of a higher order: its parts, then two stages
        items = [i for l in parts for i in model["spec"]["latent"][l]] if parts else model["spec"]["latent"][e["lv"]]
        glob = "G_" + _r_name(e["global"])
        cols = ", ".join(_r_str(_r_name(c)) for c in list(items) + list(e["glob_items"]))
        quoted = ", ".join(chr(34) + _r_name(i) + chr(34) for i in items)
        if len(e["glob_items"]) == 1:
            target = f'composite("{glob}", single_item("{_r_name(e["glob_items"][0])}"))'
        else:
            target = f'composite("{glob}", c({", ".join(chr(34) + _r_name(i) + chr(34) for i in e["glob_items"])}))'
        out += ["", "# " + (f"redundancy analysis of {latent[e['lv']]} with the global measure {e['global']} "
                            "(convergent validity, sufficient from a path of 0.70; Chin, 1998; Cheah et al., 2018)" if en else
                            f"Redundanzanalyse von {latent[e['lv']]} mit dem Globalmaß {e['global']} "
                            "(Konvergenzvalidität, ausreichend ab einem Pfad von 0,70; Chin, 1998; Cheah et al., 2018)"),
                f"daten_r{k} <- daten[complete.cases(daten[, c({cols})]), ]",
                (f'messung_r{k} <- constructs(' + ", ".join(
                    f'composite("{latent[l]}", c({", ".join(chr(34) + _r_name(i) + chr(34) for i in model["spec"]["latent"][l])}))'
                    for l in parts) + f', higher_composite("{latent[e["lv"]]}", c({", ".join(chr(34) + latent[l] + chr(34) for l in parts)}), '
                 f'method = two_stage, weights = mode_B), {target})' if parts else
                 f'messung_r{k} <- constructs(composite("{latent[e["lv"]]}", c({quoted}), weights = mode_B), {target})'),
                f'struktur_r{k} <- relationships(paths(from = "{latent[e["lv"]]}", to = "{glob}"))',
                f"pls_r{k} <- estimate_pls(data = daten_r{k}, measurement_model = messung_r{k}, structural_model = struktur_r{k})",
                f"summary(pls_r{k})$paths",
                f"summary(bootstrap_model(pls_r{k}, nboot = {sem_model.BOOT_DRAWS}, seed = 1))$bootstrapped_paths"]
    return out
