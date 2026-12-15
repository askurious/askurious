"""The results of a survey as tables for programs: one ZIP of CSV files in long format beside the PDF report
(app/results_pdf.py), from the button "Tabellen (ZIP)" on the export page (Ralf, 2026-11-26: "wie finden wir einen
Weg, alles aus dem Ergebnisbericht zu exportieren?").

The data basis is that of the report (results_pdf.collect: the saved data pool, marked participations left out,
unweighted, the results the results page computed and kept); nothing is estimated anew. Two kinds of files:

- The core files are written from the kept results themselves: unrounded, a decimal point whatever the language, fixed
  file and column names (German, as the columns of the data set), codes beside their labels. FILES lists them.
- The folder "wie_angezeigt" holds every table of the results page as it stands there (results_pdf.page_tree, as the
  report takes them over): rounded and in the language of the person downloading, but complete, also for what has no
  core file yet (hypotheses, structural equation model, panel models, market simulator, rarer kinds of question).

Aggregates only: no row per person, no free texts (the values per person of HB and latent class models are columns of
the data set, app/export.py model_columns). README.txt names the data basis and every file, tabellen.csv lists the
files with their rows.

The same tables as one Excel file (build_xlsx, button "Tabellen (Excel)"; Ralf, 2026-11-26): a sheet per table, written
by the app's own writer (app/xlsx.py), the numbers of the core tables as numbers, unrounded; the sheets "README" and
"tabellen" stand for the two files of the ZIP. Its first sheet "Übersicht" is the page to start from: the title of the
survey, the data basis and a table of contents whose entries jump to their sheets (feedback of a tester, 2026-11-26)."""
import csv
import io
import re
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app import compare, crosstab_book, export, prca_view, results_store, simulator, text_tools, turf_view, weights
from app import results as results_mod
from app.diary import base as diary
from app.items.base import plain
from app.lang import de_en

NAME = "ergebnistabellen.zip"
SHOWN = "wie_angezeigt"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OVERVIEW = "Übersicht"
Shown = tuple[str, str, list[str] | None, list[list[str]]]  # (title, section id, head, rows) of a shown table

# file -> (columns, German description, English description); the order is the order in README and tabellen.csv
FILES = {
    "haeufigkeiten.csv": (
        ("frage", "variable", "durchgang", "label", "art", "code", "antwort", "n", "anteil", "ci_low", "ci_high",
         "n_gueltig", "fehlend"),
        "Je Variable und Antwort: Anzahl, Anteil an den gültigen Antworten (0 bis 1) und 95-%-Intervall nach Wilson. "
        "art: nominal, ordinal oder mehrfach (Mehrfachauswahl: Anteil der Personen, die die Option sahen). fehlend = 1: "
        "als fehlend gewerteter Code, ohne Anteil.",
        "Per variable and answer: count, share of the valid answers (0 to 1) and 95% Wilson interval. art: nominal, "
        "ordinal or mehrfach (multiple choice: share of the people who saw the option). fehlend = 1: a code counted as "
        "missing, without a share."),
    "kennwerte.csv": (
        ("frage", "variable", "label", "einheit", "n", "m", "sd", "median", "min", "max", "ci_low", "ci_high", "gini"),
        "Je metrischer Variable: n, Mittelwert, Standardabweichung, Median, Minimum, Maximum, 95-%-Intervall des "
        "Mittelwerts, Gini-Koeffizient (nur bei echtem Nullpunkt).",
        "Per metric variable: n, mean, standard deviation, median, minimum, maximum, 95% interval of the mean, Gini "
        "coefficient (only with a true zero)."),
    "skalen.csv": (
        ("frage", "skala", "items", "n", "alpha", "alpha_ci_low", "alpha_ci_high", "omega", "omega_ci_low",
         "omega_ci_high", "spearman_brown", "m", "sd", "m_ci_low", "m_ci_high"),
        "Je Skala und Subskala: Zahl der Aussagen, n, Cronbachs Alpha (Intervall nach Feldt), McDonalds Omega "
        "(Bootstrap-Intervall, falls berechnet), Spearman-Brown bei zwei Aussagen, M und SD des Skalenmittelwerts.",
        "Per scale and subscale: number of items, n, Cronbach's alpha (Feldt interval), McDonald's omega (bootstrap "
        "interval where computed), Spearman-Brown for two items, M and SD of the scale mean."),
    "skalen_items.csv": (
        ("frage", "skala", "variable", "text", "umgepolt", "n", "m", "sd", "trennschaerfe", "alpha_ohne", "ladung"),
        "Je Aussage einer Skala: M, SD, korrigierte Trennschärfe, Alpha ohne die Aussage, standardisierte Ladung.",
        "Per item of a scale: M, SD, corrected item-total correlation, alpha without the item, standardised loading."),
    "wahlmodell_kennwerte.csv": (
        ("frage", "modell", "kennwert", "wert"),
        "Je Wahlexperiment und Modell (logit, hb, wechselwirkungen) die Kennwerte des Modells: Personen, Entscheidungen, "
        "Pseudo-R², bei HB Ketten, Ziehungen, R-hat, ESS, Geweke, RLH.",
        "Per choice experiment and model (logit, hb, wechselwirkungen) the model's figures: people, decisions, pseudo "
        "R², for HB chains, draws, R-hat, ESS, Geweke, RLH."),
    "wahlmodell_logit.csv": (
        ("frage", "art", "merkmal_code", "merkmal", "stufe_nr", "stufe", "beta", "se", "wichtigkeit", "zahlungsbereitschaft",
         "zb_low", "zb_high", "begrenzt"),
        "Aggregiertes Logit-Modell (CBC, ACBC): art = teilnutzen (effektkodiert je Stufe, mit Standardfehler und, wo "
        "bestimmbar, Zahlungsbereitschaft mit 95-%-Intervall nach Fieller), wichtigkeit (je Merkmal, 0 bis 1), preis "
        "(Koeffizient je Währungseinheit), konstante.",
        "Aggregate logit model (CBC, ACBC): art = teilnutzen (effects-coded per level, with standard error and, where "
        "determinable, willingness to pay with its 95% Fieller interval), wichtigkeit (per attribute, 0 to 1), preis "
        "(coefficient per currency unit), konstante."),
    "wahlmodell_hb.csv": (
        ("frage", "skala", "art", "merkmal_code", "merkmal", "stufe_nr", "stufe", "mittel", "ci_low", "ci_high", "sd", "q1",
         "median", "q3", "bevorzugt", "begrenzt"),
        "Hierarchical Bayes (CBC, ACBC), Mittel über die Personen: art = teilnutzen (je Stufe, nullzentriert je Merkmal), "
        "wichtigkeit (je Merkmal, 0 bis 1), preis (Koeffizient je Währungseinheit), konstante, wechselwirkung (für alle "
        "gleich). ci: 95-%-Posterior-Intervall des Mittels; sd, q1, median, q3 über die Personen. skala = normiert: je "
        "Person umskaliert, wie die Ergebnisseite es zeigt.",
        "Hierarchical Bayes (CBC, ACBC), means over the people: art = teilnutzen (per level, zero-centred per "
        "attribute), wichtigkeit (per attribute, 0 to 1), preis (coefficient per currency unit), konstante, "
        "wechselwirkung (the same for everyone). ci: 95% posterior interval of the mean; sd, q1, median, q3 over the "
        "people. skala = normiert: rescaled per person as the results page shows it."),
    "wechselwirkungen.csv": (
        ("frage", "merkmalspaar", "p_einfach", "p_hb", "p_holm", "zuwachs_r2", "delta_ll", "status", "ergebnis"),
        "Suche nach Wechselwirkungen zwischen Merkmalen: je Paar die p-Werte (einfach, nach HB, Holm), der Zuwachs von "
        "McFaddens R² in Prozentpunkten, die Verbesserung der Log-Likelihood zurückgehaltener Wahlen und das Ergebnis.",
        "Search for interactions between attributes: per pair the p values (simple, after HB, Holm), the gain in "
        "McFadden's R² in percentage points, the improvement of the log-likelihood of held-out choices and the result."),
    "segmente_guete.csv": (
        ("frage", "k", "gezeigt", "vorgeschlagen", "loglik", "parameter", "bic", "aic3", "caic", "entropie",
         "kleinstes_segment", "laeufe", "gefunden", "konvergiert"),
        "Latent Class: je geschätzter Zahl von Segmenten (k) die Gütemaße. gezeigt = 1: die Lösung der Ergebnisseite, "
        "auf die sich die übrigen Segment-Dateien beziehen.",
        "Latent class: per estimated number of segments (k) the fit criteria. gezeigt = 1: the solution of the "
        "results page, which the other segment files describe."),
    "segmente.csv": (
        ("frage", "segment", "name", "anteil", "ci_low", "ci_high", "personen", "sicher", "rlh"),
        "Je Segment der gezeigten Lösung: Anteil (0 bis 1) mit Intervall, Personen mit diesem wahrscheinlichsten Segment, "
        "davon klar zugeordnet, RLH.",
        "Per segment of the shown solution: share (0 to 1) with interval, people with this most likely segment, those "
        "clearly assigned, RLH."),
    "segmente_parameter.csv": (
        ("frage", "segment", "name", "art", "skala", "merkmal_code", "merkmal", "stufe_nr", "stufe", "wert", "se", "sd",
         "personen", "score", "zahlungsbereitschaft", "zb_low", "zb_high", "begrenzt"),
        "Je Segment die Parameter: art = teilnutzen (je Stufe), wichtigkeit (je Merkmal, 0 bis 1), preis, konstante, "
        "nutzen (MaxDiff je Aussage, mit Wahrscheinlichkeits-Score), hb_mittel (individuelle HB-Werte der Personen, "
        "deren wahrscheinlichstes Segment es ist: wert = Mittelwert, sd = Standardabweichung, personen = n; bei CBC "
        "und ACBC je Stufe mit skala = roh (Logit-Skala) und normiert (je Person normiert), bei MaxDiff die "
        "Wahrscheinlichkeits-Scores), hb_preis (individueller HB-Preiskoeffizient je Währungseinheit bei linearem "
        "Preis) und hb_konstante (individuelle HB-Konstante „Keine davon“, bei ACBC die Schwelle „kommt nicht "
        "infrage“), beide wie hb_mittel mit skala, sd und personen, hb_wichtigkeit (individuelle HB-Wichtigkeiten je "
        "Merkmal, 0 bis 1, ebenso mit sd und personen). sd bleibt leer bei weniger als 2 Personen.",
        "Per segment the parameters: art = teilnutzen (per level), wichtigkeit (per attribute, 0 to 1), preis, "
        "konstante, nutzen (MaxDiff per statement, with probability score), hb_mittel (individual HB values of the "
        "people whose most likely segment it is: wert = mean, sd = standard deviation, personen = n; for CBC and ACBC "
        "per level with skala = roh (logit scale) and normiert (rescaled per person), for MaxDiff the probability "
        "scores), hb_preis (individual HB price coefficient per currency unit with a linear price) and hb_konstante "
        "(individual HB constant “None of these”, for ACBC the threshold “out of the question”), both like hb_mittel "
        "with skala, sd and personen, hb_wichtigkeit (individual HB importances per attribute, 0 to 1, likewise with "
        "sd and personen). sd stays empty with fewer than 2 people."),
    "segmente_kovariaten.csv": (
        ("frage", "kovariate", "segment", "referenz", "koeffizient", "se", "odds_ratio", "p"),
        "Kovariaten der Segmentanteile: Logit-Koeffizient je Segment gegen das Referenzsegment, Standardfehler, Odds "
        "Ratio, p (Wald).",
        "Covariates of the segment shares: logit coefficient per segment against the reference segment, standard "
        "error, odds ratio, p (Wald)."),
    "segmente_profile.csv": (
        ("frage", "profilfrage", "variable", "label", "art", "antwort", "segment", "name", "wert", "sd", "personen",
         "test_f", "test_df1", "test_df2", "test_p"),
        "Profile der Segmente über andere Fragen: art = anteil (je Antwort, 0 bis 1) oder mittel; der Wald-Test (BCH) "
        "prüft, ob die Segmente gleich antworten, und steht in jeder Zeile seines Blocks.",
        "Profiles of the segments over other questions: art = anteil (per answer, 0 to 1) or mittel; the Wald test "
        "(BCH) checks whether the segments answer alike and is repeated in every row of its block."),
    "reichweite.csv": (
        ("frage", "szenario", "art", "groesse", "auswahl", "nummern", "reichweite", "ci_low", "ci_high", "zuwachs",
         "haeufigkeit"),
        "Gespeicherte Szenarien der Reichweite (TURF) von MaxDiff: art = eigene_auswahl, beste_auswahl, naechstbeste "
        "oder leiter (beste Auswahl je Größe); Reichweite als Anteil der erreichten Personen (0 bis 1) mit "
        "95-%-Bootstrap-Intervall, Häufigkeit = mittlere Zahl der erreichten Aussagen je Person.",
        "Saved scenarios of the reach (TURF) of MaxDiff: art = eigene_auswahl, beste_auswahl, naechstbeste or leiter "
        "(best selection per size); reach as the share of people reached (0 to 1) with a 95% bootstrap interval, "
        "frequency = mean number of statements reached per person."),
    "heikle_fragen.csv": (
        ("frage", "verfahren", "n", "n_eff", "p", "lambda", "anteil", "se", "ci_low", "ci_high", "roh"),
        "Heikle Fragen: verfahren = kreuzmodell (geschätzter Anteil der heiklen Aussage), listenexperiment "
        "(Unterschied der mittleren Anzahlen), direkt (zufällige Hälfte direkt gefragt) oder kontrolle (Anteil "
        "falscher Treffer); Anteile 0 bis 1, p = bekannter Anteil der harmlosen "
        "Aussage, lambda = Anteil „beide oder keine“, roh = Schätzung vor der Begrenzung auf 0 bis 1; unter 5 "
        "Antworten keine Zeile.",
        "Sensitive questions: verfahren = kreuzmodell (estimated share of the sensitive statement), listenexperiment "
        "(difference of the mean counts), direkt (random half asked directly) or kontrolle (share of false hits); shares 0 to 1, p = known share of the innocuous "
        "statement, lambda = share of “both or neither”, roh = estimate before the limit to 0 to 1; no row under 5 "
        "answers."),
    "prca.csv": (
        prca_view.CSV_HEAD,
        "Gespeicherte Penalty-Reward-Kontrastanalysen: je Merkmal die Koeffizienten der Dummys für niedrige (penalty) "
        "und hohe Bewertung (reward) auf der Skala der Zielgröße, mit Standardfehler (HC1), 95-%-Intervall und p; "
        "kategorie = basic, performance, excitement oder unclear; VIF der beiden Dummys.",
        "Saved penalty-reward contrast analyses: per attribute the coefficients of the dummies for a low (penalty) and "
        "a high rating (reward) on the scale of the target, with standard error (HC1), 95% interval and p; kategorie = "
        "basic, performance, excitement or unclear; VIF of both dummies."),
}


class Tables:
    """The rows of every core file, in the order they are found."""

    def __init__(self) -> None:
        self.rows: dict[str, list[dict[str, Any]]] = {name: [] for name in FILES}

    def add(self, file: str, /, **values: Any) -> None:
        self.rows[file].append(values)


def _cell(value: Any) -> str:
    """A value as the files write it: empty for nothing, 1/0 for yes/no, a decimal point, no rounding."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        return repr(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):  # a numpy number
        try:
            return _cell(value.item())
        except (AttributeError, ValueError):
            pass
    return export.safe_text(str(value))  # a text Excel would run as a formula gets an apostrophe, as in export.py


def _text(value: Any) -> str:
    return " ".join(plain(str(value)).split()) if value not in (None, "") else ""


def _pair(pair: Sequence[Any] | None) -> tuple[Any, Any]:
    return (pair[0], pair[1]) if pair and len(pair) >= 2 else (None, None)


def csv_bytes(columns: Sequence[str], rows: Iterable[Any], separator: str | None = "comma") -> bytes:
    """One file: UTF-8 with a byte order mark (Excel), the chosen separator, values as _cell writes them."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";" if separator == "semicolon" else ",", lineterminator="\r\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in columns] if isinstance(r, dict) else [_cell(x) for x in r])
    return ("﻿" + out.getvalue()).encode("utf-8")


# --- the core files -----------------------------------------------------------------------------------------------

def _frequencies(t: Tables, e: dict[str, Any]) -> None:
    code = e["item"].code
    for c in e.get("columns") or []:
        if c.get("type") not in ("freq", "ord") or not c.get("n"):
            continue
        base = {"frage": code, "variable": c.get("code"), "label": _text(c.get("label") or e.get("question")),
                "art": "ordinal" if c["type"] == "ord" else "nominal", "n_gueltig": c.get("n")}
        for r in c.get("rows") or []:
            lo, hi = _pair(r.get("ci"))
            t.add("haeufigkeiten.csv", **base, code=r.get("value"), antwort=_text(r.get("label")), n=r.get("count"),
                  anteil=r.get("share"), ci_low=lo, ci_high=hi, fehlend=False)
        for r in c.get("missing") or []:
            t.add("haeufigkeiten.csv", **base, code=r.get("value"), antwort=_text(r.get("label")), n=r.get("count"),
                  fehlend=True)
    for m in e.get("multi") or []:
        if not m.get("n"):
            continue
        for r in m.get("rows") or []:
            lo, hi = _pair(r.get("ci"))
            t.add("haeufigkeiten.csv", frage=code, variable=f"{code}_{r.get('value')}" + (f"_{m['pass']}" if m.get("pass") else ""),
                  durchgang=m.get("pass"), label=_text(e.get("question")), art="mehrfach", code=1,
                  antwort=_text(r.get("label")), n=r.get("count"), anteil=r.get("share"), ci_low=lo, ci_high=hi,
                  n_gueltig=r.get("n"), fehlend=False)


def _numbers(t: Tables, e: dict[str, Any]) -> None:
    for c in e.get("columns") or []:
        if c.get("type") != "num" or not c.get("n"):
            continue
        lo, hi = _pair(c.get("ci"))
        t.add("kennwerte.csv", frage=e["item"].code, variable=c.get("code"), label=_text(c.get("label") or e.get("question")),
              einheit=c.get("unit"), n=c.get("n"), m=c.get("mean"), sd=c.get("sd"), median=c.get("median"),
              min=c.get("min"), max=c.get("max"), ci_low=lo, ci_high=hi, gini=c.get("gini"))


def _scales(t: Tables, e: dict[str, Any]) -> None:
    code = e["item"].code
    found = ([("", e["scale"])] if e.get("scale") else []) + [(s.get("name") or "", s) for s in e.get("subscales") or []]
    for name, s in found:
        a_lo, a_hi = _pair(s.get("alpha_ci"))
        o_lo, o_hi = _pair(s.get("omega_ci"))
        m_lo, m_hi = _pair(s.get("mean_ci"))
        t.add("skalen.csv", frage=code, skala=_text(name), items=s.get("k"), n=s.get("n"), alpha=s.get("alpha"),
              alpha_ci_low=a_lo, alpha_ci_high=a_hi, omega=s.get("omega"), omega_ci_low=o_lo, omega_ci_high=o_hi,
              spearman_brown=s.get("sb"), m=s.get("mean"), sd=s.get("sd"), m_ci_low=m_lo, m_ci_high=m_hi)
        for r in s.get("item_stats") or []:
            t.add("skalen_items.csv", frage=code, skala=_text(name), variable=r.get("code"), text=_text(r.get("text")),
                  umgepolt=bool(r.get("reverse")), n=r.get("n"), m=r.get("mean"), sd=r.get("sd"),
                  trennschaerfe=r.get("rit"), alpha_ohne=r.get("alpha_without"), ladung=r.get("loading"))


def _figures(t: Tables, code: str, model: str, pairs: Iterable[tuple[str, Any]]) -> None:
    for name, value in pairs:
        if value is not None:
            t.add("wahlmodell_kennwerte.csv", frage=code, modell=model, kennwert=name, wert=value)


def _logit(t: Tables, code: str, m: dict[str, Any] | None) -> None:
    if not m or not m.get("attributes"):
        return
    _figures(t, code, "logit", [("personen", m.get("persons")), ("entscheidungen", m.get("sets")),
                                ("pseudo_r2", m.get("rho2")), ("loglik", m.get("loglik")),
                                ("konvergiert", None if m.get("converged") is None else bool(m["converged"]))])
    for a in m["attributes"]:
        base = {"frage": code, "merkmal_code": a.get("code"), "merkmal": _text(a.get("label"))}
        for n, lv in enumerate(a.get("levels") or [], start=1):
            t.add("wahlmodell_logit.csv", **base, art="teilnutzen", stufe_nr=n, stufe=_text(lv.get("label")),
                  beta=lv.get("beta"), se=lv.get("se"), zahlungsbereitschaft=lv.get("wtp"), zb_low=lv.get("wtp_lo"),
                  zb_high=lv.get("wtp_hi"), begrenzt=bool(lv.get("separated")))
        if a.get("importance") is not None:
            t.add("wahlmodell_logit.csv", **base, art="wichtigkeit", wichtigkeit=a["importance"])
    price = m.get("price")
    if isinstance(price, dict):
        t.add("wahlmodell_logit.csv", frage=code, art="preis", merkmal=_text(price.get("label")) or "Preis",
              beta=price.get("beta"), se=price.get("se"), wichtigkeit=price.get("importance"))
    if m.get("asc") is not None:
        t.add("wahlmodell_logit.csv", frage=code, art="konstante", beta=m["asc"], se=m.get("asc_se"))


def _hb_levels(t: Tables, code: str, hb: dict[str, Any], scale: str) -> None:
    for a in hb.get("attributes") or []:
        base = {"frage": code, "skala": scale, "merkmal_code": a.get("code"), "merkmal": _text(a.get("label"))}
        for n, lv in enumerate(a.get("levels") or [], start=1):
            t.add("wahlmodell_hb.csv", **base, art="teilnutzen", stufe_nr=n, stufe=_text(lv.get("label")),
                  mittel=lv.get("mean"), ci_low=lv.get("lo"), ci_high=lv.get("hi"), sd=lv.get("sd"), q1=lv.get("q1"),
                  median=lv.get("median"), q3=lv.get("q3"), bevorzugt=lv.get("best"), begrenzt=bool(lv.get("separated")))
    price = hb.get("price")
    if price and price.get("mean") is not None:
        t.add("wahlmodell_hb.csv", frage=code, skala=scale, art="preis", merkmal=_text(price.get("label")) or "Preis",
              mittel=price.get("mean"), ci_low=price.get("lo"), ci_high=price.get("hi"), sd=price.get("sd"),
              q1=price.get("q1"), median=price.get("median"), q3=price.get("q3"))
    asc = hb.get("asc")
    if asc and asc.get("mean") is not None:
        t.add("wahlmodell_hb.csv", frage=code, skala=scale, art="konstante", mittel=asc.get("mean"), ci_low=asc.get("lo"),
              ci_high=asc.get("hi"), sd=asc.get("sd"), q1=asc.get("q1"), median=asc.get("median"), q3=asc.get("q3"))


def _hb(t: Tables, code: str, hb: dict[str, Any] | None) -> None:
    if not hb:
        return
    conv, settings, rlh = hb.get("convergence") or {}, hb.get("settings") or {}, hb.get("rlh") or {}
    _figures(t, code, "hb", [
        ("personen", hb.get("persons")), ("entscheidungen", hb.get("sets")), ("ketten", conv.get("chains")),
        ("burn_in", settings.get("burn")), ("ziehungen", settings.get("draws")), ("behalten", hb.get("kept")),
        ("akzeptanz", hb.get("acceptance")), ("konvergiert", None if hb.get("converged") is None else bool(hb["converged"])),
        ("rhat_max", conv.get("rhat_max")), ("ess_min", conv.get("ess_min")), ("ess_loglik", conv.get("ess_ll")),
        ("rhat_sigma_max", conv.get("rhat_sigma_max")), ("ess_sigma_min", conv.get("ess_sigma_min")),
        ("geweke_loglik_z", conv.get("geweke_ll")), ("geweke_loglik_grenze", conv.get("geweke_ll_limit")),
        ("rlh_mittel", rlh.get("mean")), ("rlh_median", rlh.get("median")), ("rlh_zufall", rlh.get("chance")),
        ("rlh_niedrig_anteil", rlh.get("low_share"))])
    _hb_levels(t, code, hb, "roh")
    for a in list(hb.get("attributes") or []) + ([{**hb["price"], "code": None, "label": hb["price"].get("label") or "Preis"}]
                                                 if hb.get("price") else []):
        if a.get("importance") is None:
            continue
        q = a.get("importance_q") or [None, None, None]
        t.add("wahlmodell_hb.csv", frage=code, skala="roh", art="wichtigkeit", merkmal_code=a.get("code"),
              merkmal=_text(a.get("label")), mittel=a["importance"], ci_low=a.get("imp_lo"), ci_high=a.get("imp_hi"),
              sd=a.get("importance_sd"), q1=q[0], median=q[1], q3=q[2])
    for row in hb.get("interactions") or []:
        lo, hi = row.get("lo"), row.get("hi")
        for i, la in enumerate(row.get("a_levels") or []):
            for j, lb in enumerate(row.get("b_levels") or []):
                t.add("wahlmodell_hb.csv", frage=code, skala="roh", art="wechselwirkung", merkmal=_text(row.get("label")),
                      stufe_nr=f"{i + 1}x{j + 1}", stufe=f"{_text(la)} × {_text(lb)}", mittel=row["cells"][i][j],
                      ci_low=lo[i][j] if lo else None, ci_high=hi[i][j] if hi else None)
    if hb.get("diffs"):
        _hb_levels(t, code, hb["diffs"], "normiert")


def _search(t: Tables, code: str, res: dict[str, Any] | None) -> None:
    if not res or not res.get("rows"):
        return
    conf = res.get("confirm") or {}
    _figures(t, code, "wechselwirkungen", [("personen", res.get("persons")), ("auffaellige_paare", res.get("flagged")),
                                           ("bestaetigung", conf.get("mode")), ("aufteilungen", conf.get("splits"))])
    for r in res["rows"]:
        simple, after, c = r.get("simple") or {}, r.get("hb") or {}, r.get("confirm") or {}
        t.add("wechselwirkungen.csv", frage=code, merkmalspaar=_text(r.get("label")),
              p_einfach=simple.get("p") if simple.get("estimable") else None,
              p_hb=after.get("p") if after.get("estimable") else None, p_holm=r.get("p_holm"), zuwachs_r2=r.get("gain"),
              delta_ll=c.get("mean"), status=r.get("status"), ergebnis=_text(r.get("status_label")))


def _segments(t: Tables, code: str, lc: Any) -> None:
    res = (lc or {}).get("result")
    if not res:
        return
    for s in res.get("solutions") or []:
        t.add("segmente_guete.csv", frage=code, k=s.get("K"), gezeigt=s.get("K") == res.get("K"),
              vorgeschlagen=s.get("K") == res.get("suggested"), loglik=s.get("ll"), parameter=s.get("params"),
              bic=s.get("bic"), aic3=s.get("aic3"), caic=s.get("caic"), entropie=s.get("entropy"),
              kleinstes_segment=s.get("smallest"), laeufe=s.get("runs"), gefunden=s.get("found"),
              konvergiert=None if s.get("converged") is None else bool(s["converged"]))
    names = [_text(s.get("name")) for s in res.get("segments") or []]
    for s in res.get("segments") or []:
        t.add("segmente.csv", frage=code, segment=s["index"] + 1, name=_text(s.get("name")), anteil=s.get("share"),
              ci_low=s.get("lo"), ci_high=s.get("hi"), personen=s.get("persons"), sicher=s.get("sure"), rlh=s.get("rlh"))

    def per_segment(values: Sequence[Any] | None) -> list[tuple[int, str, Any]]:
        return [(c, names[c] if c < len(names) else "", v) for c, v in enumerate(values or [])]

    for a in res.get("attributes") or []:
        base = {"frage": code, "merkmal_code": a.get("code"), "merkmal": _text(a.get("label"))}
        for n, lv in enumerate(a.get("levels") or [], start=1):
            for c, name, v in per_segment(lv.get("values")):
                t.add("segmente_parameter.csv", **base, segment=c + 1, name=name, art="teilnutzen", stufe_nr=n,
                      stufe=_text(lv.get("label")), wert=v.get("beta"), se=v.get("se"),
                      zahlungsbereitschaft=v.get("wtp"), zb_low=v.get("wtp_lo"), zb_high=v.get("wtp_hi"),
                      begrenzt=bool(v.get("separated")))
        for c, name, v in per_segment(a.get("importance")):
            t.add("segmente_parameter.csv", **base, segment=c + 1, name=name, art="wichtigkeit", wert=v)
    price = res.get("price")
    if price:
        label = _text(price.get("label")) or "Preis"
        ses, imps = price.get("se") or [], price.get("importance") or []
        for c, name, v in per_segment(price.get("beta")):
            t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="preis", merkmal=label, wert=v,
                  se=ses[c] if c < len(ses) else None)
            if c < len(imps) and imps[c] is not None:
                t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="wichtigkeit", merkmal=label,
                      wert=imps[c])
    for c, name, v in per_segment(res.get("asc")):
        t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="konstante", wert=v.get("beta"),
              se=v.get("se"))
    for c, name, v in per_segment(res.get("constants")):  # ratings-based conjoint: the constant of the regression
        t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="konstante", wert=v)
    for s in res.get("statements") or []:  # MaxDiff
        for c, name, v in per_segment(s.get("values")):
            t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="nutzen",
                  stufe_nr=(s.get("index") or 0) + 1, stufe=_text(s.get("label")), wert=v.get("util"), se=v.get("se"),
                  score=v.get("score"), begrenzt=bool(v.get("separated")))
    means = lc.get("hb_means")
    if means:
        # the individual HB values per segment (segments._hb_means): mean, SD and n of the people whose most likely
        # segment it is; CBC and ACBC on both scales. A view kept in the earlier form has the weighted means only.
        def hb_rows(rows: Iterable[dict[str, Any]] | None, sizes: Sequence[Any], skala: str | None) -> None:
            for row in rows or []:
                levels = row.get("levels") or [{"label": row.get("label"), "values": row.get("values"), "sd": row.get("sd")}]
                for n, lv in enumerate(levels, start=1):
                    sds = lv.get("sd") or []
                    for c, name, v in per_segment(lv.get("values")):
                        t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="hb_mittel",
                              merkmal=_text(row.get("label")) if row.get("levels") else "",
                              stufe_nr=n if row.get("levels") else None, stufe=_text(lv.get("label")), wert=v,
                              sd=sds[c] if c < len(sds) else None, personen=sizes[c] if c < len(sizes) else None,
                              skala=skala)

        sizes = means.get("n") or []
        hard = means.get("form") is not None
        hb_rows(means.get("rows"), sizes, "roh" if hard and means.get("kind") != "maxdiff" else None)
        if means.get("diffs"):
            hb_rows(means["diffs"].get("rows"), means["diffs"].get("n") or [], "normiert")
        for source, skala in ((means, "roh"), (means.get("diffs") or {}, "normiert")):
            counts = source.get("n") or []
            for key, art in (("price", "hb_preis"), ("asc", "hb_konstante")):  # per currency unit; the constant
                found = source.get(key)
                if not found:
                    continue
                sds = found.get("sd") or []
                for c, name, v in per_segment(found.get("values")):
                    t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art=art, skala=skala, wert=v,
                          sd=sds[c] if c < len(sds) else None, personen=counts[c] if c < len(counts) else None)
        for row in means.get("importance") or []:
            sds = row.get("sd") or []
            for c, name, v in per_segment(row.get("values")):
                t.add("segmente_parameter.csv", frage=code, segment=c + 1, name=name, art="hb_wichtigkeit",
                      skala=None, merkmal=_text(row.get("label")), wert=v, sd=sds[c] if c < len(sds) else None,
                      personen=sizes[c] if c < len(sizes) else None)
    cov = res.get("covariates")
    if cov:
        for row in cov.get("rows") or []:
            for name, cell in zip(cov.get("against") or [], row.get("cells") or [], strict=True):
                t.add("segmente_kovariaten.csv", frage=code, kovariate=_text(row.get("label")), segment=_text(name),
                      referenz=_text(cov.get("reference")), koeffizient=cell.get("g"), se=cell.get("se"),
                      odds_ratio=cell.get("or"), p=cell.get("p"))
    for q in lc.get("profile") or []:
        for b in q.get("blocks") or []:
            test = b.get("test") if isinstance(b.get("test"), dict) and not b["test"].get("small") else {}
            base = {"frage": code, "profilfrage": _text(q.get("label")), "variable": b.get("code"),
                    "label": _text(b.get("label")), "test_f": test.get("F"), "test_df1": test.get("df"),
                    "test_df2": test.get("df2"), "test_p": test.get("p")}
            if b.get("kind") == "shares":
                for r in b.get("rows") or []:
                    for c, name, v in per_segment(r.get("shares")):
                        t.add("segmente_profile.csv", **base, art="anteil", antwort=_text(r.get("label")), segment=c + 1,
                              name=name, wert=v, personen=r.get("count"))
            else:
                for c, name, v in per_segment(b.get("per")):
                    t.add("segmente_profile.csv", **base, art="mittel", segment=c + 1, name=name, wert=v.get("mean"),
                          sd=v.get("sd"))


def core(data: dict[str, Any]) -> Tables:
    """Tables with the rows of every core file, from the kept results of results.compute()."""
    t = Tables()
    for e in data.get("items") or []:
        code = e["item"].code
        _frequencies(t, e)
        _numbers(t, e)
        _scales(t, e)
        for kind in ("cbc", "acbc"):
            found = e.get(kind) or {}
            _logit(t, code, found.get("model"))
            _hb(t, code, (found.get("hb") or {}).get("result"))
            _search(t, code, (found.get("ww") or {}).get("result"))
        for kind in ("cbc", "acbc", "maxdiff", "cva"):
            _segments(t, code, (e.get(kind) or {}).get("lc"))
        if e.get("maxdiff"):  # the saved scenarios of the reach (TURF)
            _reach(t, code, e)
        if e.get("crosswise"):
            _sensitive(t, code, e["crosswise"])
        if e.get("list_experiment"):
            _sensitive_list(t, code, e["list_experiment"])
    return t


def _sensitive(t: Tables, code: str, cw: dict[str, Any]) -> None:
    """The estimates of a sensitive question (items/crosswise.py results()); none under five answers."""
    if cw.get("small"):
        return
    for name, est in (("kreuzmodell", cw.get("estimate")), ("direkt", cw.get("direct")), ("kontrolle", cw.get("control"))):
        if est:
            t.add("heikle_fragen.csv", frage=code, verfahren=name, n=est.get("n"), n_eff=est.get("n_eff"),
                  p=cw.get("p") if name != "direkt" else None, **{"lambda": est.get("lam")}, anteil=est.get("pi"),
                  se=est.get("se"), ci_low=est.get("low"), ci_high=est.get("high"), roh=est.get("raw"))


def _sensitive_list(t: Tables, code: str, le: dict[str, Any]) -> None:
    """The estimates of a list experiment (items/list_experiment.py results()); none under five answers per list."""
    est = le.get("estimate")
    if le.get("small") or not est:
        return
    t.add("heikle_fragen.csv", frage=code, verfahren="listenexperiment", n=est["n_treated"] + est["n_control"],
          n_eff=None, p=None, **{"lambda": None}, anteil=est["pi"], se=est["se"], ci_low=est["low"],
          ci_high=est["high"], roh=est["raw"])
    direct = le.get("direct")
    if direct:
        t.add("heikle_fragen.csv", frage=code, verfahren="direkt", n=direct.get("n"), n_eff=direct.get("n_eff"), p=None,
              **{"lambda": None}, anteil=direct.get("pi"), se=direct.get("se"), ci_low=direct.get("low"),
              ci_high=direct.get("high"), roh=direct.get("raw"))


def _reach(t: Tables, code: str, e: dict[str, Any]) -> None:
    for _, name, _st, result in simulator.turf_scenarios({"items": [e]}):
        for row in turf_view.csv_rows(result):
            t.add("reichweite.csv", **dict(zip(("frage", "szenario", *turf_view.CSV_HEAD), (code, name, *row),
                                               strict=True)))


# --- the tables of the results page as they stand there ------------------------------------------------------------

def _slug(text: str | None, most: int = 48) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", (text or "").lower().translate(text_tools.UMLAUTS)).strip("-")
    return text[:most].rstrip("-") or "tabelle"


def shown(root: Any) -> list[tuple[str, str, list[str], list[list[str]]]]:
    """[(title, section id, head, rows)] of every table of the results page (an lxml tree, results_pdf.page_tree), in
    the page's order, the cells as plain text."""
    from app import results_pdf as pdf

    out = []
    for table in root.xpath("//table"):
        if table.xpath("ancestor::table"):
            continue
        head = [pdf._text(th) for th in table.xpath("./thead/tr[1]/th|./thead/tr[1]/td")]
        rows = [[pdf._text(td) for td in tr.xpath("./th|./td")] for tr in table.xpath("./tbody/tr|./tr")]
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            continue
        section = table.xpath("ancestor::section[@id][1]/@id")
        out.append((pdf._heading_of(table), section[0] if section else "", head, rows))
    return out


# --- the ZIP -------------------------------------------------------------------------------------------------------

def _basis(survey: Any, ui: str | None, data: Any, pool: Any, computed_at: Any) -> list[str]:
    """What the tables stand on, as lines: the title, the data basis, what is left out, when it was computed."""
    from app import brand, timeutil

    en = ui == "en"

    def say(de: str, en_text: str, **values: Any) -> str:
        return (en_text if en else de).format(**values)

    sources = {"real": say("echte Teilnahmen", "real participations"), "test": say("Testdurchläufe", "test runs"),
               "dummy": say("Dummy-Daten", "dummy data")}
    basis = ", ".join(sources.get(x, x) for x in pool["sources"])
    if pool.get("all"):
        basis += say(", auch nicht abgeschlossene", ", also those not completed")
    lines = [say("Ergebnistabellen: {t}", "Results tables: {t}", t=_text(survey.title)),
             say("Datengrundlage: N = {n} Teilnahmen ({b}).", "Data basis: N = {n} participations ({b}).",
                 n=data.get("n_rows", 0), b=basis)]
    if data.get("marked"):
        lines.append(say("Nicht enthalten: {m} von der Qualitätssicherung markierte Teilnahmen (davon {s} Speeder).",
                         "Not included: {m} participations marked by quality assurance ({s} of them speeders).",
                         m=data["marked"], s=data.get("speeders") or 0))
    lines += [say("Ungewichtete Ergebnisse, berechnet am {d}; dieselbe Datengrundlage und dieselben Ergebnisse wie der "
                  "Ergebnisbericht (PDF). Es wird nichts neu geschätzt: Eine fehlende oder veraltete Schätzung (HB, "
                  "Segmente) fehlt auch hier.",
                  "Unweighted results, computed on {d}; the same data basis and the same results as the results report "
                  "(PDF). Nothing is estimated anew: an estimate that is missing or out of date (HB, segments) is "
                  "missing here too.", d=timeutil.fmt(computed_at, lang=ui)),
              say("Erstellt mit {b}.", "Made with {b}.", b=brand.name())]
    return lines


def _readme(survey: Any, ui: str | None, data: Any, pool: Any, computed_at: Any, files: Iterable[tuple[str, int]], n_shown: int,
            separator: str | None, book: bool = False) -> str:
    """The text of README.txt; book: of the sheet "README" of the Excel file, which speaks of sheets."""
    en = ui == "en"

    def say(de: str, en_text: str, **values: Any) -> str:
        return (en_text if en else de).format(**values)

    lines = _basis(survey, ui, data, pool, computed_at)
    lines[1:1] = [""]
    lines += ["",
              (say("Format: Excel-Datei (.xlsx), ein Blatt je Tabelle. Zahlen stehen als Zahlen, ungerundet (Excel zeigt "
                   "sie in der Schreibweise des eigenen Rechners); leer = kein Wert; 1/0 = ja/nein. Blatt- und "
                   "Spaltennamen sind fest und hängen nicht von der Sprache ab. Anteile und Wichtigkeiten stehen als 0 "
                   "bis 1. Die Spalte frage ist der Variablenname der Frage wie im Datensatz und im Codebuch.",
                   "Format: Excel file (.xlsx), one sheet per table. Numbers are written as numbers, unrounded (Excel "
                   "shows them in the notation of your own computer); empty = no value; 1/0 = yes/no. Sheet and column "
                   "names are fixed and do not depend on the language. Shares and importances are written as 0 to 1. "
                   "The column frage is the variable name of the question as in the data set and the codebook.")
               if book else
               say("Format: CSV, UTF-8, Trennzeichen {s}, Dezimalpunkt, ungerundet; leer = kein Wert; 1/0 = ja/nein. "
                   "Datei- und Spaltennamen sind fest und hängen nicht von der Sprache ab. Anteile und Wichtigkeiten "
                   "stehen als 0 bis 1. Die Spalte frage ist der Variablenname der Frage wie im Datensatz und im "
                   "Codebuch.",
                   "Format: CSV, UTF-8, separator {s}, decimal point, unrounded; empty = no value; 1/0 = yes/no. File "
                   "and column names are fixed and do not depend on the language. Shares and importances are written as "
                   "0 to 1. The column frage is the variable name of the question as in the data set and the codebook.",
                   s=say("Semikolon", "semicolon") if separator == "semicolon" else say("Komma", "comma"))), "",
              say("Blätter", "Sheets") if book else say("Dateien", "Files"), "-------"]
    for name, n in files:
        columns, de, en_text = FILES[name]
        lines += [f"{sheet_name(name) if book else name} ({n} {say('Zeilen', 'rows')})", "  " + say(de, en_text),
                  "  " + say("Spalten: ", "Columns: ") + ", ".join(columns), ""]
    if n_shown:
        as_shown = say("Jede Tabelle der Ergebnisseite, wie sie dort steht: gerundet und in der Sprache der "
                       "Oberfläche, Zahlen als Text. Vollständig, auch für Ergebnisse ohne {own} oben "
                       "(Hypothesen, Strukturgleichungsmodell, Panelmodelle, Marktsimulator, seltene Fragetypen). "
                       "Für Berechnungen bitte die {those} oben nehmen, wo es sie gibt.",
                       "Every table of the results page as it stands there: rounded and in the language of the "
                       "interface, numbers as text. Complete, also for results without {own} above "
                       "(hypotheses, structural equation model, panel models, market simulator, rarer kinds of "
                       "question). For computations please take the {those} above where they exist.",
                       own=(say("eigenes Blatt", "a sheet of their own") if book
                            else say("eigene Datei", "a file of their own")),
                       those=say("Blätter", "sheets") if book else say("Dateien", "files"))
        lines += [say("Blätter 001-… bis {n:03d}-… ({n} Blätter)", "Sheets 001-… to {n:03d}-… ({n} sheets)", n=n_shown)
                  if book else f"{SHOWN}/ ({n_shown} {say('Dateien', 'files')})", "  " + as_shown, ""]
    lines += [say("Das Blatt tabellen listet alle Blätter mit Zeilenzahl, Art (berechnet oder wie angezeigt) und Titel.",
                  "The sheet tabellen lists all sheets with their number of rows, kind (berechnet = computed, wie "
                  "angezeigt = as shown) and title.") if book else
              say("tabellen.csv listet alle Dateien mit Zeilenzahl, Art (berechnet oder wie angezeigt) und Titel.",
                  "tabellen.csv lists all files with their number of rows, kind (berechnet = computed, wie angezeigt = "
                  "as shown) and title."),
              say("Werte je Person (HB-Teilnutzen, Wichtigkeiten, Segment) stehen als Spalten im Datensatz, nicht hier.",
                  "Values per person (HB part-worths, importances, segment) are columns of the data set, not here.")]
    return "\r\n".join(lines) + "\r\n"


def _gather(survey: Any, ui: str | None, data: Any, pool: Any, computed_at: Any,
            page: bool) -> tuple[str, Any, Any, Any, Tables, list[tuple[str, int]], list[Shown]]:
    """What both files are written from: (ui, data, pool, computed_at, the core tables, [(core file, rows)],
    [(title, section, head or None, rows)] of the tables as shown, the rows of a table all of one width)."""
    from app import results_pdf
    from app.items.base import reader

    if data is None:
        data, pool, computed_at = results_pdf.collect(survey)
    tables = core(data)
    tables.rows["prca.csv"] = prca_view.table_rows(compare.prca_results(survey, pool))
    files = [(name, len(rows)) for name, rows in tables.rows.items() if rows]
    found = []
    root = results_pdf.page_tree(survey) if page else None
    if root is not None:
        for title, section, head, rows in shown(root):
            width = max([len(head)] + [len(r) for r in rows])
            found.append((title, section, (head + [""] * width)[:width] if head else None,
                          [(r + [""] * width)[:width] for r in rows]))
    return reader(ui), data, pool, computed_at, tables, files, found


def build(survey: Any, ui: str | None = None, separator: str = "comma", data: Any = None, pool: Any = None,
          computed_at: Any = None, page: bool = True) -> bytes:
    """The ZIP as bytes. ui: the language of README and of the tables as shown ("de"/"en"; None: the page's).
    page: also the tables of the results page (needs a request of a person, as the report)."""
    ui, data, pool, computed_at, tables, files, shown_tables = _gather(survey, ui, data, pool, computed_at, page)
    index = [{"datei": name, "zeilen": n, "art": "berechnet", "titel": "", "abschnitt": ""} for name, n in files]
    found = []
    for number, (title, section, head, body) in enumerate(shown_tables, start=1):
        name = f"{SHOWN}/{number:03d}-{_slug(section or title)}.csv"
        found.append((name, head, body))
        index.append({"datei": name, "zeilen": len(body), "art": "wie angezeigt", "titel": title, "abschnitt": section})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", "﻿" + _readme(survey, ui, data, pool, computed_at, files, len(found), separator))
        z.writestr("tabellen.csv", csv_bytes(("datei", "zeilen", "art", "titel", "abschnitt"), index, separator))
        for name, _ in files:
            z.writestr(name, csv_bytes(FILES[name][0], tables.rows[name], separator))
        for name, head, body in found:
            lines = io.StringIO()
            w = csv.writer(lines, delimiter=";" if separator == "semicolon" else ",", lineterminator="\r\n")
            if head:
                w.writerow([export.safe_text(c) for c in head])
            w.writerows([export.safe_text(c) for c in r] for r in body)
            z.writestr(name, ("﻿" + lines.getvalue()).encode("utf-8"))
    return out.getvalue()


# --- the Excel file ------------------------------------------------------------------------------------------------

def sheet_name(file: str) -> str:
    """The sheet of a core file: its name without ".csv" (all under Excel's 31 characters)."""
    return file[:-4] if file.endswith(".csv") else file


def _value(value: Any) -> Any:
    """A value as a sheet takes it: a number stays a number (unrounded), yes/no becomes 1/0, nothing and what Excel
    cannot hold as a number (NaN, infinite) an empty cell."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return 1 if value else 0
    if hasattr(value, "item") and not isinstance(value, (str, bytes, int, float)):  # a numpy number
        try:
            return _value(value.item())
        except (AttributeError, ValueError):
            return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        return int(value) if value.is_integer() and abs(value) < 1e15 else value
    return value if isinstance(value, int) else str(value)


def _widths(head: Sequence[Any], rows: Iterable[Sequence[Any]], least: int = 8, most: int = 60) -> list[int]:
    """Column widths in characters from what stands in the column, within limits."""
    widths = [len(str(h)) for h in head]
    for r in rows:
        for i, v in enumerate(r[:len(widths)]):
            widths[i] = max(widths[i], len(str(v)))
    return [min(most, max(least, w + 2)) for w in widths]


def build_xlsx(survey: Any, ui: str | None = None, data: Any = None, pool: Any = None, computed_at: Any = None,
               page: bool = True) -> bytes:
    """The Excel file as bytes: the sheets "README" and "tabellen", a sheet per core table (named as its file in the
    ZIP, numbers as numbers) and a sheet per table of the results page as it stands there ("001-…", cells as text).
    ui and page as for build()."""
    from app import xlsx

    ui, data, pool, computed_at, tables, files, found = _gather(survey, ui, data, pool, computed_at, page)
    index = [[sheet_name(name), n, "berechnet", "", ""] for name, n in files]
    sheets = []
    for name, _ in files:
        columns = list(FILES[name][0])
        rows = [[_value(r.get(c)) for c in columns] for r in tables.rows[name]]
        sheets.append((sheet_name(name), columns, rows, _widths(columns, rows)))
    for number, (title, section, head, body) in enumerate(found, start=1):
        name = f"{number:03d}-{_slug(section or title, 26)}"
        head = head or [""] * len(body[0])
        sheets.append((name, head, body, _widths(head, body)))
        index.append([name, len(body), "wie angezeigt", title, section])
    readme = _readme(survey, ui, data, pool, computed_at, files, len(found), None, book=True).split("\r\n")
    while readme and not readme[-1]:
        readme.pop()
    head = ["blatt", "zeilen", "art", "titel", "abschnitt"]
    return xlsx.workbook([_overview(survey, ui, data, pool, computed_at, files, index),
                          ("README", readme[:1], [[line] for line in readme[1:]], [120]),
                          ("tabellen", head, index, _widths(head, index))] + sheets)


def _overview(survey: Any, ui: str | None, data: Any, pool: Any, computed_at: Any, files: Iterable[tuple[str, int]],
              index: Sequence[Sequence[Any]]) -> tuple[Any, ...]:
    """The first sheet: the title of the survey, the data basis and the contents; every name of a sheet jumps there."""
    from app import xlsx

    en = ui == "en"
    title, *basis = _basis(survey, ui, data, pool, computed_at)
    core_text = {sheet_name(name): FILES[name][2] if en else FILES[name][1] for name, _ in files}
    rows = [[title.split(": ", 1)[0]]] + [[line] for line in basis] + [
        [""], ["Contents" if en else "Inhalt"], ["Sheet", "Content", "Rows"] if en else ["Blatt", "Inhalt", "Zeilen"]]
    start = len(rows) + 2  # the row of the first entry: the title is row 1
    entries = [["README", "Notes on the format, and every sheet with its columns" if en else
                "Hinweise zum Format und jedes Blatt mit seinen Spalten", ""],
               ["tabellen", "List of all sheets, for programs" if en else "Verzeichnis aller Blätter, für Programme", ""]]
    as_shown = "as on the results page" if en else "wie auf der Ergebnisseite"
    for name, n, _kind, heading, section in index:
        entries.append([name, core_text.get(name) or f"{heading or section} ({as_shown})", n])
    links = {f"A{start + i}": row[0] for i, row in enumerate(entries)}
    styles = {1: xlsx.TITLE, start - 2: xlsx.TITLE, start - 1: xlsx.HEADER}
    widths = [34, 110, 10]
    # the lines above the contents run over the whole width; a row as high as its text needs
    merge = [f"A{r}:C{r}" for r in range(1, start - 2)]
    heights = {1: 24, start - 2: 24, **{r + 2: 15 * (1 + len(line[0]) // (sum(widths) - 10))
                                       for r, line in enumerate(rows[:start - 4]) if line[0]}}
    return (OVERVIEW, [title.split(": ", 1)[-1]], rows + entries, widths,
            {"page": True, "styles": styles, "links": links, "merge": merge, "heights": heights})


def filename(survey: Any) -> str:
    return export.filename(survey, "ergebnistabellen")[:-4] + ".zip"


def filename_xlsx(survey: Any) -> str:
    return filename(survey)[:-4] + ".xlsx"


# ---------------------------------------------------------------- cross tables with significance letters
# "Kreuztabellen mit Signifikanz (Tabellenband)", decisions E4.1 to E4.11: the comparisons of app/compare.py for up to
# CROSSTAB_VARS group variables side by side with a column "Gesamt", as an Excel file (the button "Herunterladen" at
# "Nach Gruppen aufteilen" on the results page and the row "Kreuztabellen" of the export page) and as the request
# /results/crosstabs of the interface with its MCP tool get_crosstabs (api_queries.crosstabs_of). The tables
# themselves are built in app/crosstab_book.py, the letters in app/column_letters.py. The data basis is the saved data
# pool without what quality assurance marks, as the other downloads of results; weighted when asked and a weighting is
# set (then without letters, E4.6). The results page keeps one group variable (E4.2). Here and not in a module of its
# own: such a module would join the largest import cycle (tests/platform/test_import_cycles.py).

CROSSTAB_VARS = 3


def comparison_rows(survey: Any, f: Mapping[str, Any], table: Any) -> tuple[Any, list[float] | None, bool]:
    """(rows, weights, diary study) of the comparisons from the rows read (compare.table_of, with the marked ones), as
    the results page counts them: weighted only the weighted participations (so the marked ones stay out, audit
    2026-10-05, I-1), else without the marked when the pool leaves them out; a diary study with the weights of its
    persons (code review 2026-10-15, C4)."""
    rows, found_weights = table, None
    if f.get("weighted"):
        found = weights.compute(survey, table)
        if found is not None:
            rows = table.keep(lambda r: r.get("resp_id") in found["weights"])
            found_weights = [found["weights"][r["resp_id"]] for r in rows]
    if f.get("drop") and found_weights is None:  # the weighted rows are without the marked already
        rows = rows.keep(lambda r: r.get("qc_marked") != 1)
    diary_study = survey.sampling is not None
    if diary_study and found_weights is None:
        person = diary.person_weights(rows, getattr(rows, "numbered", {}) or {})
        found_weights = [person.get(r.get("resp_id"), 1.0) for r in rows]
    return rows, found_weights, diary_study


def crosstab_variables(survey: Any, keys: Iterable[Any]) -> list[Any]:
    """The group variables named (compare.chosen), each once, at most CROSSTAB_VARS."""
    out, seen = [], set()
    for key in keys:
        by = compare.chosen(survey, key) if key else None
        if by is not None and by.id not in seen:
            seen.add(by.id)
            out.append(by)
    return out[:CROSSTAB_VARS]


def _crosstab_results(survey: Any, f: Mapping[str, Any]) -> Any:
    """The results of the pool `f`: the kept ones, else computed now and kept (as the scale table does)."""
    key = results_store.fingerprint(survey, f)
    kept = results_store.load(survey, key, f)
    if kept is not None and not results_mod.refresh_estimates(kept[0], survey):
        return kept[0]
    data = results_mod.compute(survey, f["sources"], f["all"], f["drop"], f["speeder"], f["speed_real"],
                       weighted=f.get("weighted", False))
    results_store.save(survey, key, data, f, basis=key)
    return data


def _crosstab_variable(survey: Any, by: Any, data: Any, rows: Any, wts: list[float] | None, f: Mapping[str, Any],
              diary_study: bool) -> dict[str, Any]:
    """One group variable: its comparison and the counts of its small groups."""
    cmp = compare.compute(survey, by, data, rows, wts, sources=f["sources"], diary=diary_study)
    member = [by.member(r) for r in rows]
    few = [(g["code"], g["label"]) for g in cmp["groups"] if g["few"]]
    few_items: dict[int, list[Any]] = {}
    if few and not cmp.get("too_few"):
        for entry in data.get("items") or []:
            if by.item is not None and entry["item"].id == by.item.id:
                continue
            found = compare.item_blocks(entry, rows, member, few, wts, least=1)
            if found:
                few_items[entry["item"].id] = found
    return {"key": by.id, "title": by.title, "code": by.code, "groups": cmp["groups"],
            "items": {} if cmp.get("too_few") else cmp["items"], "few_items": few_items,
            "too_few": bool(cmp.get("too_few"))}


def _crosstab_items(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [{"item_id": e["item"].id, "code": e["item"].code, "question": e.get("question") or e["item"].code}
            for e in data.get("items") or []]


def crosstabs(survey: Any, f: Mapping[str, Any], keys: Sequence[Any], percent: int, data: Any = None) -> dict[str, Any]:
    """{"variables": [the parts of each group variable], "model": the model of all side by side, "models": one per
    group variable, "n": rows compared}. data: the results of `f` when known."""
    data = data if data is not None else _crosstab_results(survey, f)
    table = compare.table_of(survey, {**f, "drop": False})
    rows, wts, diary_study = comparison_rows(survey, f, table)
    variables = [_crosstab_variable(survey, by, data, rows, wts, f, diary_study) for by in crosstab_variables(survey, keys)]
    total = compare.totals(data, rows, wts, least=1)
    items = _crosstab_items(data)
    weighted = wts is not None
    return {"variables": variables, "n": sum(1 for _ in rows),
            "model": crosstab_book.model(items, total, variables, percent, weighted),
            "models": [crosstab_book.model(items, total, [v], percent, weighted) for v in variables]}


def _crosstab_basis(survey: Any, f: Mapping[str, Any], n: int) -> list[str]:
    """The lines of the data basis on the sheet of contents."""
    sources = ", ".join(f["sources"])
    return [de_en("Datenpool: der gespeicherte Datenpool der Befragung (Quellen: {s}){a}, ohne markierte Teilnahmen; "
                  "{n} Teilnahmen.", "Data pool: the saved data pool of the survey (sources: {s}){a}, without marked "
                  "participations; {n} participations.", s=sources, n=n,
                  a=de_en(", auch nicht abgeschlossene", ", also unfinished ones") if f.get("all") else ""),
            de_en("Gewichtet nach der Einstellung auf der Seite „Quoten“.", "Weighted as set on the page “Quotas”.")
            if f.get("weighted") else de_en("Ungewichtet.", "Unweighted.")]


def crosstabs_xlsx(survey: Any, f: Mapping[str, Any], keys: Sequence[Any], percent: int) -> bytes:
    """The Excel file: contents and notes, all group variables side by side (when there are several), then a sheet per
    group variable."""
    found = crosstabs(survey, f, keys, percent)
    model = found["model"]
    lines = crosstab_book.notes(percent, model["weighted"], model["lettered"], compare.MIN_GROUP)
    sheets = []
    if len(found["variables"]) > 1:
        sheets.append((de_en("Alle Gruppen", "All groups"), model))
    sheets += [(v["code"] or v["key"], m) for v, m in zip(found["variables"], found["models"], strict=True)]
    if not sheets:  # no group variable: the column "Gesamt" alone
        sheets.append((de_en("Gesamt", "Total"), model))
    title = de_en("Kreuztabellen: {t}", "Cross tables: {t}", t=survey.title)
    return crosstab_book.workbook(title, _crosstab_basis(survey, f, found["n"]), sheets, lines)


def filename_crosstabs(survey: Any) -> str:
    return export.filename(survey, "kreuztabellen")[:-4] + ".xlsx"

