"""Kano: what attributes of a product or service mean to people (Kano et al., 1984; Berger et al., 1993).

Per attribute two questions on one page, side by side on wide screens and one below the other on phones: how would
you feel if the attribute were present (functional) and if it were not (dysfunctional), each on the classic
five-point scale (1 "Das würde mich sehr freuen", 2 "Das setze ich voraus", 3 "Das ist mir egal", 4 "Das könnte ich in
Kauf nehmen", 5 "Das würde mich sehr stören"; the texts can be changed, their defaults come in every survey language).
Optionally a third question on the self-stated importance, 1 to 9 (Berger et al., 1993, p. 12). The attributes may
come in a random order per person (stored as <code>_order like elsewhere).

The two question texts are written once with the placeholder {attribute}, which takes the name of each attribute;
a single attribute can have texts of its own.

Export per attribute (stem: its variable name, else <code>_<n>): <stem>_f and <stem>_d (1–5), <stem>_kat (A, O,
M, I, R, Q by the Kano evaluation table, app/kano_analysis.py) and with the importance <stem>_w (1–9). The analysis
on the results page: app/kano_analysis.py."""
from collections.abc import Sequence
from random import Random
from typing import Any

from markupsafe import Markup

from app import kano_analysis as ka
from app.items import register
from app.items.base import (  # rules for survey files, see base.py
    CODE_RE,
    AnswerError,
    FactSheet,  # what the type can do and is for (app/element_types.py)
    ItemType,
    fill,
    form_ids,
    in_lang,
    plain,
    r_flag,
    r_id,
    r_rows,
    r_text,
    read_cfg,
    whole,
)
from app.items.base import new_id as _nid
from app.lang import Both, de_en
from app.ui_i18n import tr

PLACEHOLDER = "{attribute}"
MAX_ATTRIBUTES = 60
# Kano, N., Seraku, N., Takahashi, F., & Tsuji, S. (1984): checked on J-STAGE (volume 14, issue 2, pages 147–156,
# DOI); the title in English as the journal lists it
CITATION = ("Kano, N., Seraku, N., Takahashi, F., & Tsuji, S. (1984). Attractive quality and must-be quality. Journal "
            "of the Japanese Society for Quality Control, 14(2), 147–156. https://doi.org/10.20684/quality.14.2_147")
# the special issue names its twelve contributors; evaluation table p. 6, Better and Worse p. 18, importance p. 12
BERGER = ("Berger, C., Blauth, R., Boger, D., Bolster, C., Burchill, G., DuMouchel, W., Pouliot, F., Richter, R., "
          "Rubinoff, A., Shen, D., Timko, M., & Walden, D. (1993). Kano's methods for understanding customer-defined "
          "quality. Center for Quality of Management Journal, 2(4), 3–36.")
# volume, issue and pages as later work cites them (the issue itself was not found online)
FONG = ("Fong, D. (1996). Using the self-stated importance questionnaire to interpret Kano questionnaire results. "
        "Center for Quality of Management Journal, 5(3), 21–23.")
SOURCES = (CITATION, BERGER, FONG)

# the names of the categories for researchers: (German, English)
NAMES = {"A": ("Begeisterung", "attractive"), "O": ("Leistung", "one-dimensional"), "M": ("Basis", "must-be"),
         "I": ("gleichgültig", "indifferent"), "R": ("ablehnend", "reverse"), "Q": ("fragwürdig", "questionable")}
SUFFIXES = ("f", "d", "kat", "w")


def scale_labels(lang: str | None) -> list[str]:
    """The five answers in the participant's language, 1 = like … 5 = dislike."""
    return [tr(lang, "Das würde mich sehr freuen", "I would like it very much"),
            tr(lang, "Das setze ich voraus", "I expect it"),
            tr(lang, "Das ist mir egal", "I don't mind"),
            tr(lang, "Das könnte ich in Kauf nehmen", "I could accept it"),
            tr(lang, "Das würde mich sehr stören", "It would bother me a lot")]


def standard_questions(lang: str | None) -> dict[str, str]:
    return {"q_f": tr(lang, "Wie fänden Sie es, wenn {attribute} vorhanden ist?",
                      "How would you feel if {attribute} were present?"),
            "q_d": tr(lang, "Wie fänden Sie es, wenn {attribute} nicht vorhanden ist?",
                      "How would you feel if {attribute} were not present?"),
            "q_w": tr(lang, "Wie wichtig ist Ihnen {attribute}?", "How important is {attribute} to you?"),
            "w_low": tr(lang, "überhaupt nicht wichtig", "not at all important"),
            "w_high": tr(lang, "äußerst wichtig", "extremely important")}


def category_name(key: str) -> str:
    """The name of a category in the language of the page, with its letter: "Begeisterung (A)"."""
    if key == ka.MIXED:
        return de_en("gemischt", "mixed")
    de, en = NAMES[key]
    return f"{de_en(de, en)} ({key})"


@register
class Kano(ItemType):
    key = "kano"
    import_rules = {"importance": r_flag, "randomize": r_flag,
                    "attributes": r_rows(MAX_ATTRIBUTES, id=r_id, code=r_text(64))}
    allowed_in_loop = False  # one analysis per element; the passes of a loop would mix products
    levels = ("nominal",)
    label = Both("Kano-Modell", "Kano model")
    short = Both("Merkmale: vorhanden, nicht vorhanden", "Attributes: present, not present")
    description = Both("Je Merkmal zwei Fragen (vorhanden, nicht vorhanden), ausgewertet als Begeisterungs-, Leistungs- "
                       "oder Basismerkmal", "Two questions per attribute (present, not present), analysed as "
                       "attractive, one-dimensional or must-be")
    order = 39
    fact_sheet = FactSheet(
        "scales",
        keywords=["Kano", "Begeisterungsmerkmal", "Basismerkmal", "Leistungsmerkmal", "Attractive quality",
                  "Must-be", "Produktmerkmale", "Anforderungen", "Requirements"],
        can=[("Je Merkmal eine funktionale und eine dysfunktionale Frage auf der klassischen Fünferskala.",
              "Per attribute a functional and a dysfunctional question on the classic five-point scale."),
             ("Optional die Wichtigkeit je Merkmal (1 bis 9) und eine zufällige Reihenfolge der Merkmale.",
              "Optionally the importance per attribute (1 to 9) and a random order of the attributes."),
             ("Auswertung: Kategorien je Merkmal, Zufriedenheits- und Unzufriedenheitskoeffizient, Streudiagramm.",
              "Analysis: categories per attribute, satisfaction and dissatisfaction coefficients, scatter plot.")],
        good_for=[("Welche Merkmale eines Produkts oder Dienstes begeistern, erwartet werden oder gleichgültig sind",
                   "Which attributes of a product or service delight, are expected or do not matter")],
        not_for=[("Wie Merkmale und Preis gegeneinander abgewogen werden (dann Conjoint)",
                  "How attributes and price are traded off (then Conjoint)"),
                 ("Eine Rangfolge vieler Aussagen nach Wichtigkeit (dann MaxDiff)",
                  "A ranking of many statements by importance (then MaxDiff)")],
        designs=["cross", "choice"],
        examples=[("Wie fänden Sie es, wenn die App ohne Internetverbindung funktioniert?",
                   "How would you feel if the app worked without an internet connection?")],
    )

    def default_config(self) -> dict[str, Any]:
        return {"importance": False, "randomize": False, "attributes": [{"id": _nid(), "code": ""}]}

    def default_texts(self, lang: str | None) -> dict[str, Any]:
        return {"question": "", **standard_questions(lang), "labels": scale_labels(lang), "attributes": {}}

    def references(self, item: Any) -> list[str]:
        return list(SOURCES)

    def source_groups(self, item: Any) -> list[tuple[str, list[str]]]:
        return [(de_en("Kano-Modell: funktionale und dysfunktionale Frage, Auswertungstabelle, Koeffizienten",
                       "Kano model: functional and dysfunctional question, evaluation table, coefficients"),
                 [CITATION, BERGER]),
                (de_en("Eindeutige Kategorie nach dem Test von Fong", "Clear category by Fong's test"), [FONG])]

    # --- the attributes ---------------------------------------------------------------

    def importance(self, item: Any) -> bool:
        return bool(read_cfg(item).get("importance"))

    def stem(self, item: Any, index: int, attr: dict[str, Any]) -> str:
        return attr.get("code") or f"{item.code}_{index + 1}"

    def attributes(self, item: Any, lang: str | None, order: Sequence[str] | None = None) -> list[dict[str, Any]]:
        """[{id, code, stem, name, f, d}] with the texts in `lang` (f and d: the attribute's own question texts or "");
        in `order` (ids) when given."""
        texts = item.t(lang).get("attributes", {}) or {}
        found = [{**a, "stem": self.stem(item, i, a), "name": (texts.get(a["id"]) or {}).get("name", ""),
                  "f": (texts.get(a["id"]) or {}).get("f", ""), "d": (texts.get(a["id"]) or {}).get("d", "")}
                 for i, a in enumerate(read_cfg(item).get("attributes", []))]
        if order:
            rank = {aid: n for n, aid in enumerate(order)}
            found.sort(key=lambda a: rank.get(a["id"], len(rank)))
        return found

    def labels(self, item: Any, lang: str | None) -> list[str]:
        own = item.text("labels", lang) or []
        default = scale_labels(lang)
        return [(own[n] if n < len(own) and own[n] else default[n]) for n in range(ka.POINTS)]

    def question(self, item: Any, attr: dict[str, Any], which: str, lang: str | None, variables: Any = None) -> Markup:
        """The question `which` ("f", "d", "w") of one attribute: its own text, else the text of the element with the
        name of the attribute for {attribute}."""
        own = attr.get(which) if which in ("f", "d") else ""
        text = own or item.text(f"q_{which}", lang) or standard_questions(lang)[f"q_{which}"]
        name = str(fill(attr.get("name") or "", variables))
        return Markup(str(fill(text, variables)).replace(PLACEHOLDER, name))

    def end_labels(self, item: Any, lang: str | None) -> tuple[str, str]:
        std = standard_questions(lang)
        return item.text("w_low", lang) or std["w_low"], item.text("w_high", lang) or std["w_high"]

    # --- editor -----------------------------------------------------------------------

    def update_from_form(self, item: Any, form: Any, lang: str, structural: bool) -> None:
        config, texts = dict(item.config or {}), dict(item.texts or {})
        lt = dict(texts.get(lang, {}))
        lt["question"] = form.get("question", "").strip()
        for k in ("q_f", "q_d", "q_w", "w_low", "w_high"):
            if k in form:
                lt[k] = form.get(k, "").strip()[:500]
        if "label" in form:
            lt["labels"] = [v.strip()[:120] for v in form.getlist("label")][:ka.POINTS]
        atexts = dict(lt.get("attributes", {}))
        ids, codes = form_ids(form.getlist("attr_id")), form.getlist("attr_code")
        names, fs, ds = form.getlist("attr_name"), form.getlist("attr_f"), form.getlist("attr_d")
        rows = list(zip(ids, names, fs, ds, strict=False))
        if structural:
            attrs: list[dict[str, Any]] = []
            # strict=False: a form with a field missing in a row (not sent by the editor) drops that row, as elsewhere
            for (aid, name, f, d), code in zip(rows, codes, strict=False):
                if not (name.strip() or code.strip()):
                    continue
                attrs.append({"id": aid or _nid(), "code": code.strip()})
                atexts[attrs[-1]["id"]] = {"name": name.strip()[:300], "f": f.strip()[:500], "d": d.strip()[:500]}
            config.update(attributes=attrs[:MAX_ATTRIBUTES], importance=bool(form.get("importance")),
                          randomize=bool(form.get("randomize")))
        else:
            known = {a["id"] for a in config.get("attributes", [])}
            for aid, name, f, d in rows:
                if aid in known:
                    atexts[aid] = {"name": name.strip()[:300], "f": f.strip()[:500], "d": d.strip()[:500]}
        lt["attributes"] = atexts
        texts[lang] = lt
        item.config, item.texts = config, texts

    def validate(self, item: Any) -> list[str]:
        problems: list[str] = []
        attrs = self.attributes(item, None)
        if not attrs:
            problems.append(de_en("mindestens ein Merkmal", "at least one attribute"))
        if any(not a["name"].strip() for a in attrs):
            problems.append(de_en("Merkmal ohne Namen", "attribute without a name"))
        stems = [a["stem"] for a in attrs]
        if len(set(stems)) != len(stems):
            problems.append(de_en("Variablennamen der Merkmale sind nicht eindeutig",
                                  "variable names of the attributes are not unique"))
        bad = [s for s in stems if not CODE_RE.match(s)]
        if bad:
            problems.append(de_en("Variablenname „{name}“ muss mit einem Buchstaben beginnen",
                                  "variable name “{name}” must start with a letter", name=bad[0]))
        for which, (de, en) in (("f", ("vorhanden", "present")), ("d", ("nicht vorhanden", "not present"))):
            if PLACEHOLDER not in (item.text(f"q_{which}") or "") and any(not a[which] for a in attrs):
                problems.append(de_en("Frage „{what}“ ohne Platzhalter {{attribute}}",
                                      "question “{what}” without the placeholder {{attribute}}", what=de_en(de, en)))
        if any(not label.strip() for label in self.labels(item, None)):
            problems.append(de_en("Antwort der Skala ohne Text", "answer of the scale without a text"))
        return problems

    # --- participant side -------------------------------------------------------------

    def _missing(self, item: Any, answer: Any) -> int:
        need = ("f", "d", "w") if self.importance(item) else ("f", "d")
        answer = answer if isinstance(answer, dict) else {}
        return sum(1 for a in read_cfg(item).get("attributes", [])
                   if any(not isinstance(answer.get(a["id"]), dict) or answer[a["id"]].get(k) is None for k in need))

    def _read(self, item: Any, form: Any) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        keys = (("f", ka.POINTS), ("d", ka.POINTS)) + ((("w", ka.IMPORTANCE_POINTS),) if self.importance(item) else ())
        for a in read_cfg(item).get("attributes", []):
            got = {}
            for k, top in keys:
                v = whole(form.get(f"i{item.id}_{a['id']}_{k}", ""))
                if v is not None and 1 <= v <= top:
                    got[k] = v
            if got:
                out[a["id"]] = got
        return out

    def parse_answer(self, item: Any, form: Any, lang: str | None = "de", meta: Any = None) -> dict[str, Any] | None:
        answer = self._read(item, form)
        missing = self._missing(item, answer)
        if item.required and missing:
            raise AnswerError(tr(lang, "Bitte beantworten Sie die Fragen zu jedem Merkmal (noch offen: {n}).",
                                 "Please answer the questions on every attribute ({n} still open).", n=missing))
        return answer or None

    def display_value(self, item: Any, form: Any, meta: Any = None) -> dict[str, Any]:
        return self._read(item, form)

    def is_missing(self, item: Any, answer: Any) -> bool:
        return self._missing(item, answer) > 0

    def order_codes(self, item: Any) -> dict[str, str] | None:
        if not read_cfg(item).get("randomize"):
            return None
        return {a["id"]: self.stem(item, i, a) for i, a in enumerate(read_cfg(item).get("attributes", []))}

    order_label = "Gezeigte Reihenfolge der Merkmale (Variablennamen)"

    # --- export -----------------------------------------------------------------------

    def column_level(self, item: Any, column: str) -> str:
        return "metric" if column.endswith("_w") else "nominal"

    def result_column(self, item: Any, column: str) -> tuple[str | None, str, dict[str, str] | None]:
        """Results page: the category of each attribute as frequencies (and in the group comparison as a cross table
        with χ²), the importance as numbers; the two answers are summarised in the Kano block instead."""
        if column.endswith("_kat"):
            return "categorical", "", {c: category_name(c) for c in ka.CATEGORIES}
        if column.endswith("_w"):
            return "auto", "", None
        return None, "", None

    def export_columns(self, item: Any) -> list[tuple[str, str]]:
        cols = []
        for a in self.attributes(item, item.survey.default_language):
            name = plain(a["name"]) or a["stem"]
            cols += [(f"{a['stem']}_f", f"Kano {name}: vorhanden (funktional, 1–5)"),
                     (f"{a['stem']}_d", f"Kano {name}: nicht vorhanden (dysfunktional, 1–5)"),
                     (f"{a['stem']}_kat", f"Kano {name}: Kategorie (A, O, M, I, R, Q)")]
            if self.importance(item):
                cols.append((f"{a['stem']}_w", f"Kano {name}: Wichtigkeit (1–9)"))
        return cols

    def export_values(self, item: Any, answer: Any) -> dict[str, Any]:
        answer = answer if isinstance(answer, dict) else {}
        out: dict[str, Any] = {}
        for i, a in enumerate(read_cfg(item).get("attributes", [])):
            stem, got = self.stem(item, i, a), answer.get(a["id"]) if isinstance(answer.get(a["id"]), dict) else {}
            out[f"{stem}_f"], out[f"{stem}_d"] = got.get("f"), got.get("d")
            out[f"{stem}_kat"] = ka.category(got.get("f"), got.get("d"))
            if self.importance(item):
                out[f"{stem}_w"] = got.get("w")
        return out

    def codebook_info(self, item: Any, column: str, lang: str | None,
                      ui: str | None = None) -> tuple[str, str, list[str]] | None:
        suffix = column.rsplit("_", 1)[-1]
        if suffix not in SUFFIXES:
            return None
        if suffix in ("f", "d"):
            values = "; ".join(f"{n} = {label}" for n, label in enumerate(self.labels(item, lang), start=1))
            note = (in_lang(ui, "funktionale Frage: das Merkmal ist vorhanden", "functional question: the attribute is present")
                    if suffix == "f" else in_lang(ui, "dysfunktionale Frage: das Merkmal ist nicht vorhanden",
                                                  "dysfunctional question: the attribute is not present"))
            return "Kano", values, [note]
        if suffix == "kat":
            values = "; ".join(f"{c} = {NAMES[c][0]}" for c in ka.CATEGORIES)  # value labels stay German, as the export labels
            return "Kano", values, [in_lang(ui, "aus _f und _d nach der Auswertungstabelle von Berger et al. (1993)",
                                            "from _f and _d by the evaluation table of Berger et al. (1993)")]
        low, high = self.end_labels(item, lang)
        return "Kano", f"1 = {low}; 9 = {high}", [in_lang(ui, "Wichtigkeit des Merkmals (Selbstauskunft)",
                                                          "importance of the attribute (self-stated)")]

    def questionnaire_lines(self, item: Any, lang: str | None) -> list[str]:
        lines = ["  - Scale: " + "; ".join(f"{n} = {label}" for n, label in enumerate(self.labels(item, lang), start=1))]
        for a in self.attributes(item, lang):
            lines.append(f"  - `{a['stem']}_f` {plain(self.question(item, a, 'f', lang))}")
            lines.append(f"  - `{a['stem']}_d` {plain(self.question(item, a, 'd', lang))}")
            if self.importance(item):
                low, high = self.end_labels(item, lang)
                lines.append(f"  - `{a['stem']}_w` {plain(self.question(item, a, 'w', lang))} (1 = {low} … 9 = {high})")
        if read_cfg(item).get("randomize"):
            lines.append("  - Attributes in random order")
        return lines

    # --- results page -----------------------------------------------------------------

    def results(self, item: Any, table: Any, lang: str | None) -> dict[str, Any]:
        """The Kano block of the results page (app/kano_analysis.py), with the names of the attributes."""
        attrs = [(a["stem"], plain(a["name"]) or a["stem"]) for a in self.attributes(item, lang)]
        return ka.analyse(table, attrs, self.importance(item))

    # --- duration, dummy data, copies ---------------------------------------------------

    def seconds(self, item: Any, read: float) -> float:
        per = 12 + (4 if self.importance(item) else 0)  # two questions with five answers each, read side by side
        return read + per * max(len(read_cfg(item).get("attributes", [])), 1)

    def dummy_fields(self, item: Any, rng: Random, meta: Any, answers: Any = None) -> dict[str, str]:
        fields = {}
        for a in read_cfg(item).get("attributes", []):
            lean = rng.choice((1, 2, 3))  # each dummy person leans to a kind of answer, so categories differ
            fields[f"i{item.id}_{a['id']}_f"] = str(min(5, max(1, lean + rng.choice((-1, 0, 0, 1)))))
            fields[f"i{item.id}_{a['id']}_d"] = str(min(5, max(1, 6 - lean + rng.choice((-1, 0, 0, 1)))))
            if self.importance(item):
                fields[f"i{item.id}_{a['id']}_w"] = str(rng.randint(1, ka.IMPORTANCE_POINTS))
        return fields
