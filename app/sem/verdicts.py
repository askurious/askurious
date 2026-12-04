"""The hypotheses of a structural equation model (app/sem/model.py): their verdicts and the sentences for the report."""
from collections.abc import Mapping, Sequence
from typing import Any

from app.lang import de_en, english
from app.sem import base as sem
from app.sem.bootstrap import joint_test, modmed_index
from app.sem.model import GROUP_MIN, wanted

# --- the hypotheses ---------------------------------------------------------------------------------------------

def _num(v: float | None, lang: str, d: int = 2) -> str:
    from app.hypotheses import _de_lang

    return _de_lang(v, d, lang)


def _p(p: float | None, lang: str) -> str:
    from app.hypotheses import _p_lang

    return _p_lang(p, lang)


def _ci(lo: float | None, hi: float | None, lang: str, level: str = "95") -> str:
    if lang == "en":
        return f"{level}% CI [{_num(lo, lang)}, {_num(hi, lang)}]"
    return f"{level}-%-KI [{_num(lo, lang)}; {_num(hi, lang)}]"


def fit_sentence(fit: Mapping[str, Any] | None, lang: str = "de") -> str:
    """The fit of a covariance-based model in APA style."""
    if not fit or fit.get("method") != "ml" or not fit.get("df"):
        return ""
    parts = [f"χ²({fit['df']}) = {_num(fit['chi2'], lang)}, {_p(fit['p'], lang)}"]
    if fit.get("estimator") == "wlsmv":  # the mean- and variance-adjusted test and indices (point 3)
        name = "WLSMV-χ²" if lang == "de" else "WLSMV χ²"
        parts = [f"{name}({fit['df']}) = {_num(fit['scaled']['chi2'], lang)}, {_p(fit['scaled']['p'], lang)}"]
    elif fit.get("scaled") and fit["scaled"].get("chi2") is not None:
        name = "Satorra-Bentler χ²" if lang == "en" else "Satorra-Bentler-χ²"
        parts.append(f"{name}({fit['df']}) = {_num(fit['scaled']['chi2'], lang)}, {_p(fit['scaled']['p'], lang)}")
    if fit.get("cfi") is not None:
        parts.append(f"CFI = {_num(fit['cfi'], lang)}")
    if fit.get("tli") is not None:
        parts.append(f"TLI = {_num(fit['tli'], lang)}")
    if fit.get("rmsea") is not None:
        lo, hi = fit["rmsea_ci"]
        parts.append(f"RMSEA = {_num(fit['rmsea'], lang, 3)}, " + _ci(lo, hi, lang, "90").replace(
            _num(lo, lang), _num(lo, lang, 3)).replace(_num(hi, lang), _num(hi, lang, 3)))
    parts.append(f"SRMR = {_num(fit['srmr'], lang, 3)}")
    rob = fit.get("robust_fit") or {}
    if rob.get("cfi") is not None and rob.get("rmsea") is not None:  # beside the normal-theory values (Brosseau-Liard)
        lo, hi = rob["rmsea_ci"]
        word = "robust" if lang == "en" else "robuster"
        tail = (", " + _ci(lo, hi, lang, "90").replace(_num(lo, lang), _num(lo, lang, 3)).replace(_num(hi, lang), _num(hi, lang, 3))
                if lo is not None else "")
        parts.append(f"{word} CFI = {_num(rob['cfi'], lang)}"
                     + (f", {word} TLI = {_num(rob['tli'], lang)}" if rob.get("tli") is not None else "")
                     + f", {word} RMSEA = {_num(rob['rmsea'], lang, 3)}{tail}")
    return ", ".join(parts)


def _verdict(p: float | None, value: float | None, direction: str | None) -> Any:
    from app.hypotheses import _verdict as verdict

    return verdict(p, value, direction)


def path_row(result: Mapping[str, Any], a: str, b: str, boot: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The row of a path in the estimate, with the bootstrap's interval and p where there is one."""
    for row in (result.get("fit") or {}).get("paths") or []:
        if row["from"] == a and row["to"] == b:
            row = dict(row)
            found = (boot or {}).get("paths", {}).get((a, b))
            if found:
                row["boot_ci"] = found["ci"]
                if row.get("p") is None and found.get("se"):  # PLS: a normal p from the bootstrap error
                    row["p"] = sem._normal_p(row["std"] / found["se"]) if found["se"] > 0 else None
                    row["ci"] = found["ci"]
                if row.get("t") is None and found.get("se"):  # the t value beside p (two-step check 2026-10-26, E10)
                    row["t"] = row["std"] / found["se"] if found["se"] > 0 else None
            if row.get("t") is None and row.get("se") and row.get("est") is not None:  # covariance-based: z
                row["t"] = row["est"] / row["se"]
            return row
    return None


def cov_row(result: Mapping[str, Any], a: str, b: str, boot: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The row of a pair without a direction (F4), with the bootstrap's interval and p where there is one."""
    for row in (result.get("fit") or {}).get("covariances") or []:
        if {row["a"], row["b"]} == {a, b}:
            row = dict(row)
            found = (boot or {}).get("cov", {}).get((a, b)) or (boot or {}).get("cov", {}).get((b, a))
            if found:
                row["boot_ci"] = found["ci"]
                if row.get("p") is None and found.get("se"):  # PLS: a normal p from the bootstrap error
                    row["p"] = sem._normal_p(row["std"] / found["se"]) if found["se"] > 0 else None
                    row["ci"] = found["ci"]
            row["residual"] = bool({a, b} & sem.endogenous(result.get("spec") or {"paths": []}))
            return row
    return None


def indirect_row(result: Mapping[str, Any], x: str, m: str, y: str,
                 boot: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    for row in (result.get("fit") or {}).get("indirect") or []:
        if (row["x"], row["m"], row["y"]) == (x, m, y):
            row = dict(row)
            found = (boot or {}).get("indirect", {}).get((x, m, y))
            row["boot_ci"] = found["ci"] if found else None
            return row
    return None


def apply(hyps: list[dict[str, Any]] | None, result: Mapping[str, Any] | None, plan_hyps: Sequence[Mapping[str, Any]],
          boot: Mapping[str, Any] | None = None, lang: str = "de") -> list[dict[str, Any]] | None:
    """Fill the results per hypothesis (app/hypotheses.evaluate) of the hypotheses that belong to the model from
    the estimate; the others stay as they are."""
    if not hyps or result is None:
        return hyps
    fit = result.get("fit") or {}
    admissible = fit.get("admissible", False)
    for n, (out, h) in enumerate(zip(hyps, plan_hyps, strict=True), 1):
        if not wanted(h):
            continue
        entry = (result.get("hyps") or {}).get(n) or {}
        out.update(analysis="sem", verdict="offen", sentence="", notes=[], groups=[], sem_paths=[])
        out.pop("sensitivity", None)
        if entry.get("errors"):
            out["notes"].append(_error_note(entry["errors"]))
            continue
        if result.get("error"):
            out["notes"].append(de_en("Kein Ergebnis: Das Strukturgleichungsmodell ließ sich nicht schätzen (siehe unten).",
                                      "No result: the structural equation model could not be estimated (see below)."))
            continue
        out["n"] = result.get("n")
        names = result.get("nodes") or {}
        rows = []
        for a, b in entry.get("paths") or []:
            row = path_row(result, a, b, boot)
            if row:
                rows.append({"from": names.get(a, (a, a))[1], "to": names.get(b, (b, b))[1], **row})
        if h.get("kind") == "mediation":
            ind = [r for r in (indirect_row(result, x, m, y, boot=boot) for x, m, y in entry.get("indirect") or []) if r]
            out["sem_indirect"] = [{"path": " → ".join(names.get(v, (v, v))[1] for v in (r["x"], r["m"], r["y"])), **r}
                                   for r in ind]
            out["sem_paths"] = rows
            if len(ind) == 1:
                r = ind[0]
                out["effect"] = ("β", r["std"])
                legs = [path_row(result, r["x"], r["m"], boot), path_row(result, r["m"], r["y"], boot)]
                ps = [leg.get("p") if leg else None for leg in legs]
                if admissible and all(p is not None for p in ps):
                    # joint significance (MacKinnon et al., 2002): the larger p of the two paths decides and enters
                    # Holm's correction (audit 2026-10-06, SEM-1, decision 2); the bootstrap interval is reported
                    p = max(p for p in ps if p is not None)  # all of them (above)
                    out["p"] = p
                    out["verdict"] = _verdict(p, r["std"], h.get("direction", ""))
                    sentence = f"{'indirect effect' if lang == 'en' else 'indirekter Effekt'} β = {_num(r['std'], lang)}"
                    if r.get("boot_ci"):
                        lo, hi = r["boot_ci"]
                        sentence += ", " + _ci(lo, hi, lang) + (" (bootstrap)" if lang == "en" else " (Bootstrap)")
                    sentence += (", joint significance of both paths (larger p): " if lang == "en"
                                 else ", gemeinsame Signifikanz beider Pfade (größeres p): ") + _p(p, lang)
                    out["sentence"] = sentence
                    if not r.get("boot_ci"):
                        out["notes"].append(de_en("Das Bootstrap-Intervall des indirekten Effekts fehlt noch (unten "
                                                  "„Bootstrap rechnen“).",
                                                  "The bootstrap interval of the indirect effect is still missing (below "
                                                  "“Run bootstrap”)."))
                elif admissible:
                    out["notes"].append(de_en("PLS prüft Pfade nur mit dem Bootstrap (unten „Bootstrap rechnen“).",
                                              "PLS tests paths only with the bootstrap (below “Run bootstrap”)."))
                out["notes"].append(de_en("Urteil über die Vermittlung: gemeinsame Signifikanz, beide Pfade (x → m und "
                                          "m → y) mit p < ,05; ihr größeres p zählt (MacKinnon et al., 2002).",
                                          "Verdict on the mediation: joint significance, both paths (x → m and m → y) "
                                          "with p < .05; the larger of their p counts (MacKinnon et al., 2002)."))
            else:
                out["notes"].append(de_en("Mehrere Subskalen: je Subskala ein indirekter Effekt, Urteile im Modell unten.",
                                          "Several subscales: one indirect effect per subscale, verdicts in the model below."))
        elif h.get("kind") == "moderation":
            _moderation_result(n, out, entry, result, h, boot, lang, admissible)
        elif entry.get("cov"):  # a relation without a direction (F4): the (residual) correlation
            found = [r for r in (cov_row(result, a, b, boot) for a, b in entry["cov"]) if r]
            out["sem_cov"] = found
            if len(found) == 1:
                r = found[0]
                out["effect"] = ("r", r["std"])
                if r.get("p") is not None and admissible:
                    out["p"] = r["p"]
                    out["verdict"] = _verdict(r["p"], r["std"], h.get("direction", ""))
                    lo, hi = r["ci"]
                    out["sentence"] = f"r = {_num(r['std'], lang)}, {_ci(lo, hi, lang)}, {_p(r['p'], lang)}"
                elif result.get("method") == "pls":
                    out["notes"].append(de_en("PLS prüft Zusammenhänge nur mit dem Bootstrap (unten „Bootstrap rechnen“).",
                                              "PLS tests relationships only with the bootstrap (below “Run bootstrap”)."))
                if r.get("residual") and result.get("method") != "pls":
                    out["notes"].append(de_en("Zusammenhang ohne Richtung; weil eine der beiden Größen im Modell erklärt "
                                              "wird, ist r die Korrelation der Residuen (was die Pfade nicht erklären).",
                                              "Relationship without a direction; since one of the two is explained in the "
                                              "model, r is the correlation of the residuals (what the paths do not "
                                              "explain)."))
                elif result.get("method") == "pls":
                    out["notes"].append(de_en("PLS: Korrelation der Konstruktwerte.", "PLS: correlation of the construct scores."))
            elif found:
                out["notes"].append(de_en("Instrument mit Subskalen: je Subskala ein Zusammenhang, Werte im Modell unten.",
                                          "Instrument with subscales: one relationship per subscale, values in the model below."))
        else:
            out["sem_paths"] = rows
            if len(rows) == 1:
                r = rows[0]
                out["effect"] = ("β", r["std"])
                if r.get("p") is not None and admissible:
                    out["p"] = r["p"]  # enters Holm's correction (audit 2026-10-06, SEM-1)
                    out["verdict"] = _verdict(r["p"], r["std"], h.get("direction", ""))
                    lo, hi = r["ci"]
                    z = f", z = {_num(r['z'], lang)}" if r.get("z") is not None else ""
                    out["sentence"] = f"β = {_num(r['std'], lang)}, {_ci(lo, hi, lang)}{z}, {_p(r['p'], lang)}"
                elif result.get("method") == "pls":
                    out["notes"].append(de_en("PLS prüft Pfade nur mit dem Bootstrap (unten „Bootstrap rechnen“).",
                                              "PLS tests paths only with the bootstrap (below “Run bootstrap”)."))
            elif rows:  # subscales or more than two groups: the paths tested together (stage 3)
                test = joint_test(result, entry.get("paths") or [], boot)
                if test and admissible:
                    out["p"] = test["p"]
                    out["verdict"] = _verdict(test["p"], 1.0, "")
                    out["sentence"] = ("; ".join(f"β({r['from']}) = {_num(r['std'], lang)}" for r in rows) + "; "
                                       + (f"χ²({test['df']}) = {_num(test['chi2'], lang)}, {_p(test['p'], lang)}"
                                          if "chi2" in test else f"{_p(test['p'], lang)} (Bonferroni)"))
                out["notes"].append(de_en("{k} Pfade (Subskalen oder Gruppen gegen die erste) gemeinsam geprüft{how}.",
                                          "{k} paths (subscales or groups against the first) tested together{how}.",
                                          k=len(rows), how=de_en(" (Bonferroni)", " (Bonferroni)")
                                          if result.get("method") == "pls" else de_en(" (Wald-Test)", " (Wald test)")))
        if not admissible and fit:
            out["notes"].append(de_en("Die Lösung ist nicht zulässig (siehe Modell unten): kein Urteil.",
                                      "The solution is not admissible (see the model below): no verdict."))
        out["beta"] = True  # "Strukturgleichungsmodell, β standardisiert" beside the variables (2026-10-17)
    return hyps


def _slope_points(result: Mapping[str, Any], mod: Mapping[str, str]) -> list[tuple[str, str, float]] | None:
    """Where the slopes are taken, [(key, label, shift of w from its mean in the units of the data)]: one SD below and
    above the mean of w (model-implied SD), or for a moderator with two groups coded 0/1 at w = 0 and w = 1 (Hayes,
    2015; audit 2026-10-12, decision 8). key: "low"/"high" or "g0"/"g1"."""
    binary = (result.get("binary") or {}).get(mod["w"])
    if binary:
        return [(f"g{g}", binary["labels"][g], g - binary["mean"]) for g in (0, 1)]
    sd = ((result.get("fit") or {}).get("latent_sd") or {}).get(mod["w"])
    if sd is None:
        return None
    return [("low", "−1 SD", -sd), ("high", "+1 SD", sd)]


def simple_slopes(result: Mapping[str, Any], mod: Mapping[str, str],
                  boot: Mapping[str, Any] | None = None) -> list[tuple[str, str, float]] | None:
    """The standardised slopes of x -> y where w lies one SD below and above its mean, or in each group of a 0/1
    moderator (_slope_points): [(key, label, β)] or None. From the model-implied SDs (audit 2026-10-12, SEM-4 and
    decision 8): the unstandardised slope b_x + b_xw · shift, standardised with SD(x) / SD(y), written with the
    standardised paths as β_x + β_xw · shift · SD(x) / SD(x·w). Before, SD(x·w) was taken as SD(x)·SD(w)·√(1 + r²)
    (bivariate normal); the model estimates that variance freely."""
    main = path_row(result, mod["x"], mod["y"], boot)
    inter = path_row(result, mod["xw"], mod["y"], boot)
    sd = (result.get("fit") or {}).get("latent_sd") or {}
    points = _slope_points(result, mod)
    if not main or not inter or not points or not sd.get(mod["x"]) or not sd.get(mod["xw"]):
        return None
    per_unit = inter["std"] * sd[mod["x"]] / sd[mod["xw"]]
    return [(key, label, main["std"] + shift * per_unit) for key, label, shift in points]


def _slope_label(key: str, label: str, w: str) -> str:
    """The name of a slope in the page's language: "w low (−1 SD)" or "w: group"."""
    if key == "low":
        return de_en("{w} niedrig (−1 SD)", "{w} low (−1 SD)", w=w)
    if key == "high":
        return de_en("{w} hoch (+1 SD)", "{w} high (+1 SD)", w=w)
    return de_en("{w} = „{g}“", "{w} = “{g}”", w=w, g=label)


def _slope_sentence(slopes: Sequence[tuple[str, str, float]], lang: str) -> str:
    return ", ".join(f"{_num(v, lang)} ({label})" for _, label, v in slopes)


def _moderation_result(number: int, out: dict[str, Any], entry: Mapping[str, Any], result: Mapping[str, Any],
                       h: Mapping[str, Any], boot: Mapping[str, Any] | None, lang: str, admissible: bool) -> None:
    """The result of a hypothesis "Moderation" (F2): the interaction term's path (several: tested together, stage 3),
    the comparison of the path between groups, or the index of a moderated mediation (stage 3)."""
    from app.sem.tables import error_text, jn_region, jn_text
    names = result.get("names") or result.get("nodes") or {}

    def label(v: str) -> str:
        return names.get(v, (v, v))[1]

    if entry.get("groups"):
        g = (result.get("group_fits") or {}).get(number) or {"error": "estimate"}
        out["sem_groups"] = g
        labels = g.get("labels") or ["0", "1"]
        if g.get("error") == "few_groups":
            out["notes"].append(de_en("Zu wenige vollständige Teilnahmen je Gruppe: {counts}, nötig je {need} "
                                      "(Festlegung von Askurious).",
                                      "Too few complete participations per group: {counts}, {need} needed in each "
                                      "(set by Askurious).",
                                      counts=", ".join(f"{n} ({a})" for n, a in zip(g["n"], labels, strict=True)),
                                      need=GROUP_MIN))
            return
        if g.get("error"):
            out["notes"].append(de_en("Kein Ergebnis: ", "No result: ") + error_text({"error": g["error"]}))
            return
        out["n"] = sum(g["n"])
        pairs = g["pairs"]
        two = len(labels) == 2 and len(pairs) == 1
        if two:
            diff = g["diff"][pairs[0]]
            out["effect"] = ("Δb", diff["est"])
            p, value = diff["p"], diff["est"]
        else:  # several groups or paths: one joint test (the same paths in all groups)
            tests = [g["joint"][pair] for pair in pairs]
            ps = [t["p"] for t in tests if t.get("p") is not None]
            p, value = (min(1.0, min(ps) * len(ps)) if ps else None), None
        if p is not None and g.get("admissible"):
            out["p"] = p
            out["verdict"] = _verdict(p, value if value is not None else 1.0, h.get("direction", "") if two else "")
        elif not g.get("admissible"):
            out["notes"].append(de_en("Die Lösung in den Gruppen ist nicht zulässig: kein Urteil.",
                                      "The solution in the groups is not admissible: no verdict."))
        betas = "; ".join(f"β({a}) = {_num(v, lang)}" for a, v in zip(labels, g["paths"][pairs[0]], strict=True))
        if two:
            diff = g["diff"][pairs[0]]
            out["sentence"] = (f"{betas}; Δb = {_num(diff['est'], lang)}, "
                               f"z = {_num(diff['z'], lang) if diff.get('z') is not None else '–'}, {_p(diff['p'], lang)}")
        else:
            t = g["joint"][pairs[0]]
            out["sentence"] = (f"{betas}; χ²({t['df']}) = {_num(t['chi2'], lang) if t.get('chi2') is not None else '–'}, "
                               f"{_p(p, lang)}" if len(pairs) == 1 else f"{betas}; {_p(p, lang)} (Bonferroni)")
        out["notes"].append(de_en("Moderation durch Gruppen: dasselbe Modell in jeder Gruppe mit gleichen Ladungen, "
                                  "verglichen wird der Pfad {x} → {y} (Wald-Test{more}).",
                                  "Moderation by groups: the same model in every group with equal loadings, the path "
                                  "{x} → {y} is compared (Wald test{more}).",
                                  x=", ".join(label(v) for v in g["x"]), y=", ".join(label(v) for v in g["y"]),
                                  more=(de_en("; positiv heißt: Der Pfad ist in „{b}“ größer als in „{a}“",
                                              "; positive means the path is larger in “{b}” than in “{a}”", a=labels[0],
                                              b=labels[1]) if two else
                                        de_en(", gleicher Pfad in allen {k} Gruppen", ", the same path in all {k} groups",
                                              k=len(labels)))))
        return
    mods = entry.get("moderations") or []
    rows = [(m, r) for m, r in ((m, path_row(result, m["xw"], m["y"], boot)) for m in mods) if r]
    out["sem_paths"] = [{"from": label(m["xw"]), "to": label(m["y"]), **r} for m, r in rows]
    if not rows:
        return
    if entry.get("modmed"):  # moderated mediation (Hayes, 2015)
        idx = modmed_index(result, entry, boot)
        out["sem_modmed"] = idx
        if idx:
            out["effect"] = ("ab", idx["value"])
            if idx.get("p") is not None and admissible:
                out["p"] = idx["p"]
                out["verdict"] = _verdict(idx["p"], idx["value"], h.get("direction", ""))
            sentence = (f"{'index of moderated mediation' if lang == 'en' else 'Index der moderierten Vermittlung'} = "
                        f"{_num(idx['value'], lang)}")
            if idx.get("ci"):
                lo, hi = idx["ci"]
                sentence += ", " + _ci(lo, hi, lang) + (" (bootstrap)" if lang == "en" else " (Bootstrap)") + ", " + _p(idx["p"], lang)
            if idx.get("conditional"):
                sentence += (("; conditional indirect effects " if lang == "en" else "; bedingte indirekte Effekte ")
                             + _slope_sentence(idx["conditional"], lang))
            out["sentence"] = sentence
            if not idx.get("ci"):
                out["notes"].append(de_en("Das Urteil über die moderierte Vermittlung braucht den Bootstrap (unten "
                                          "„Bootstrap rechnen“).", "The verdict on the moderated mediation needs the "
                                          "bootstrap (below “Run bootstrap”)."))
        out["notes"].append(de_en("Moderierte Vermittlung: Urteil über den Index der moderierten Vermittlung (Produkt "
                                  "des Wechselwirkungspfads und des anderen Pfads der Vermittlung) mit seinem "
                                  "Bootstrap-Intervall (Hayes, 2015).", "Moderated mediation: verdict on the index of "
                                  "moderated mediation (product of the interaction path and the other path of the "
                                  "mediation) with its bootstrap interval (Hayes, 2015)."))
        return
    if len(rows) == 1:
        mod, row = rows[0]
        out["effect"] = ("β", row["std"])
        slopes = simple_slopes(result, mod, boot)
        out["sem_slopes"] = slopes
        main = path_row(result, mod["x"], mod["y"], boot)
        if main and main["std"] < 0 and h.get("direction") in ("pos", "neg"):  # the sign, not the strength (SEM-11)
            out["notes"].append(de_en("Der Pfad {x} → {y} ist negativ (β = {b}): Eine positive Wechselwirkung macht ihn "
                                      "dem Betrag nach schwächer, eine negative stärker. Das Urteil prüft das Vorzeichen "
                                      "der Wechselwirkung.", "The path {x} → {y} is negative (β = {b}): a positive "
                                      "interaction makes it weaker in size, a negative one stronger. The verdict tests "
                                      "the sign of the interaction.", x=label(mod["x"]), y=label(mod["y"]),
                                      b=_num(main["std"], lang)))
        if row.get("p") is not None and admissible:
            out["p"] = row["p"]
            out["verdict"] = _verdict(row["p"], row["std"], h.get("direction", ""))
            lo, hi = row["ci"]
            z = f", z = {_num(row['z'], lang)}" if row.get("z") is not None else ""
            out["sentence"] = f"β = {_num(row['std'], lang)}, {_ci(lo, hi, lang)}{z}, {_p(row['p'], lang)}"
            if slopes:
                out["sentence"] += (("; simple slopes β = " if lang == "en" else "; einfache Steigungen β = ")
                                    + _slope_sentence(slopes, lang))
            jn = jn_text(jn_region(result, mod), label(mod["w"]))
            if jn:  # Johnson-Neyman (Hayes, 2022): where the path is significant
                out["notes"].append(de_en("Johnson-Neyman: ", "Johnson-Neyman: ") + jn)
        elif result.get("method") == "pls":
            out["notes"].append(de_en("PLS prüft Pfade nur mit dem Bootstrap (unten „Bootstrap rechnen“).",
                                      "PLS tests paths only with the bootstrap (below “Run bootstrap”)."))
    else:  # several interaction paths (subscales, groups): tested together
        test = joint_test(result, [(m["xw"], m["y"]) for m in mods], boot)
        if test and admissible:
            out["p"] = test["p"]
            out["verdict"] = _verdict(test["p"], 1.0, "")
            out["sentence"] = (f"χ²({test['df']}) = {_num(test['chi2'], lang)}, {_p(test['p'], lang)}" if "chi2" in test
                               else f"{_p(test['p'], lang)} (Bonferroni)")
        out["notes"].append(de_en("{k} Wechselwirkungspfade (Subskalen oder Gruppen) gemeinsam geprüft{how}; die einzelnen "
                                  "Pfade unter „Moderationen“.", "{k} interaction paths (subscales or groups) tested "
                                  "together{how}; the single paths under “Moderations”.", k=len(rows),
                                  how=de_en(" (Bonferroni)", " (Bonferroni)") if result.get("method") == "pls" else
                                  de_en(" (Wald-Test)", " (Wald test)")))
    if result.get("method") == "pls":
        out["notes"].append(de_en("Wechselwirkung zweistufig: Produkt der standardisierten Konstruktwerte (Hair et al., 2022).",
                                  "Interaction in two stages: product of the standardised construct scores (Hair et al., 2022)."))
    else:
        mod = rows[0][0]
        out["notes"].append(de_en("Wechselwirkung über Produktindikatoren, doppelt zentriert (Marsh et al., 2004; Lin et "
                                  "al., 2010); einfache Steigungen von {x} → {y}, wo {w} eine SD unter und über dem "
                                  "Mittel liegt.", "Interaction through product indicators, double mean centred (Marsh "
                                  "et al., 2004; Lin et al., 2010); simple slopes of {x} → {y} where {w} lies one SD below "
                                  "and above its mean.", x=label(mod["x"]), y=label(mod["y"]), w=label(mod["w"])))


ERRORS = {
    "missing": ("fehlt im Fragebogen", "is missing in the questionnaire"),
    "groups": ("hat weniger als zwei Gruppen", "has fewer than two groups"),
    "groups_role": ("hat mehr als zwei Gruppen; so eine Größe erklärt im Modell (je Gruppe ein Pfad gegen die erste), "
                    "wird aber nicht selbst erklärt und vermittelt nicht",
                    "has more than two groups; such a variable explains in the model (one path per group against the "
                    "first) but is not explained itself and does not mediate"),
    "level": ("ist weder Skala noch Zahl", "is neither a scale nor a number"),
    "loop": ("liegt in einer Schleife (je Durchgang eine Antwort); Skalen in Schleifen bleiben draußen",
             "is in a loop (one answer per pass); scales in loops stay out"),
    "single": ("hat eine Subskala mit nur einer Aussage; ein Konstrukt braucht mindestens zwei",
               "has a subscale with only one statement; a construct needs at least two"),
    "subscales": ("hat mehrere Subskalen; ohne eindeutige Subskalenauswahl ist kein Test möglich, die Ergebnisse je "
                  "Subskala stehen bei der Frage",
                  "has multiple subscales; a test requires an explicit subscale selection, results for each subscale "
                  "are shown with the question"),
    "higher_moderation": ("", ""),
    "control_explained": ("wird im Modell selbst erklärt und kann deshalb keine Kontrollvariable sein",
                          "is explained in the model itself and so cannot be a control variable"),
}


def control_notes(result: Mapping[str, Any]) -> list[str]:
    """The lines under the diagram about the settings of the model: the control variables, single questions with a
    fixed reliability and control variables that cannot enter (SEM extensions 2026-10-17, points 6 and 7)."""
    out = []
    names = result.get("names") or result.get("nodes") or {}
    codes = list(dict.fromkeys((result.get("controls") or {}).values()))
    if codes:
        out.append(de_en("Kontrolliert für {c}: je ein Pfad auf jede erklärte Größe, ohne Hypothese und ohne Korrektur "
                         "nach Holm; nicht im Diagramm, die Pfade in der Tabelle.",
                         "Controlled for {c}: one path onto every explained variable, without a hypothesis and outside "
                         "Holm's correction; not in the diagram, the paths in the table.", c=", ".join(codes)))
    single = result.get("single") or {}
    if single:
        shown = ", ".join(f"{(names.get(c) or (c, c))[0]} ({_num(r, 'en' if english() else 'de')})" for c, r in single.items())
        out.append(de_en("Einzelfragen mit angenommener Reliabilität: {c}; ihr Messfehler (1 − Reliabilität ihrer Varianz) "
                         "ist festgelegt, so werden ihre Pfade nicht durch Messfehler verkleinert.",
                         "Single questions with an assumed reliability: {c}; their measurement error (1 − reliability of "
                         "their variance) is fixed, so their paths are not shrunk by measurement error.", c=shown))
    for code, key in result.get("control_errors") or []:
        de, en = ERRORS.get(key, ERRORS["level"])
        out.append(de_en("Kontrollvariable „{code}“ nicht im Modell: {why}.",
                         "Control variable “{code}” not in the model: {why}.", code=code, why=en if english() else de))
    return out


def _error_note(errors: Sequence[Any]) -> str:
    parts = []
    for e in errors:
        if e == "roles":
            parts.append(de_en("Einfluss-, Ziel- und (bei Vermittlung) Mittlergröße müssen verschiedene Fragen sein und "
                               "gewählt sein", "predictor, outcome and (for mediation) mediator must be chosen and be "
                               "different questions"))
        elif e == "parts":
            parts.append(de_en("eine Moderation mit einem Instrument mit Subskalen kommt später",
                               "a moderation with an instrument with subscales comes later"))
        elif e == "explained":
            parts.append(de_en("Einflussgröße und Moderator dürfen im Modell nicht selbst erklärt werden (kein Pfeil "
                               "auf sie); das kommt später", "predictor and moderator must not be explained in the model "
                               "themselves (no arrow onto them); that comes later"))
        elif e == "higher_moderation":
            parts.append(de_en("eine Moderation mit einem Faktor zweiter Ordnung kommt später",
                               "a moderation with a second-order factor comes later"))
        elif e == "both":
            parts.append(de_en("zwischen denselben beiden Größen steht schon ein Pfad; Zusammenhang ohne Richtung und "
                               "Pfad zugleich lassen sich nicht schätzen", "a path already links the same two "
                               "variables; a relationship without a direction and a path at once cannot be estimated"))
        else:
            code, key = e
            de, en = ERRORS.get(key, ERRORS["level"])
            parts.append(de_en("„{code}“ {why}", "“{code}” {why}", code=code, why=en if english() else de))
    return de_en("Nicht im Modell: {why}.", "Not in the model: {why}.", why="; ".join(parts))
