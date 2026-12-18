"""Heikle Frage (Kreuzmodell): a sensitive question asked with the crosswise model (Yu, Tian & Tang, 2008; Jann,
Jerke & Krumpal, 2012), a randomized response technique without a random device.

A person reads two statements: the sensitive one (A, written by the researchers) and an innocuous one (B) whose share
p in the population is known (TEMPLATES, each with its source, or a statement of their own with its share). The person
answers only "both or neither apply" (1) or "exactly one applies" (2); only that is stored. Whether B applies is never
asked and never stored, so a single answer says nothing about A; the share of A in the sample comes from app/rrt.py.

Options of the editor (all off by default):
- a control pair (Höglinger & Diekmann, 2017): a statement that applies to nobody (share 0 %) with another innocuous
  statement; its estimate is the share of false "both or neither" answers;
- a random half asked directly ("Trifft diese Aussage auf Sie zu?"), to compare the crosswise estimate with the
  direct one; the half is drawn on the page and kept with the answer;
- a comprehension question before the pair (is "both or neither" right when both apply?).

Stored answer: {"arm": "cm" | "direct", "a": 1 | 2, "d": 1 | 0, "c": 1 | 2, "u": 1 | 2}, the keys of what was shown.
Export: <code> (1 = beide oder keine, 2 = genau eine), with the options <code>_direct (1 = direkt gefragt),
<code>_dq (the direct answer, 1 = ja), <code>_ctrl (the control pair, coded as <code>) and <code>_check (1 = the
comprehension question answered right). No estimate per person: there is none."""
import hashlib
from typing import Any

from app import rrt
from app.digits import whole
from app.items import register
from app.items.base import (  # rules for survey files, see base.py
    AnswerError,
    FactSheet,  # what the type can do and is for (app/element_types.py)
    FormRefused,
    ItemType,
    in_lang,
    r_flag,
    r_num,
    r_one,
    r_text,
    read_cfg,
)
from app.lang import Both, de_en
from app.ui_i18n import tr

# innocuous statements with a known share: (key, share, German, English); the share after Jann et al. (2012), who
# asked these two with p = 0.25 on the assumption that birthdays are spread evenly over the year
TEMPLATES = (
    ("mother_q1", 0.25, "Meine Mutter hat im Januar, Februar oder März Geburtstag.",
     "My mother’s birthday is in January, February or March."),
    ("father_q4", 0.25, "Mein Vater hat im Oktober, November oder Dezember Geburtstag.",
     "My father’s birthday is in October, November or December."),
)
TEMPLATE_KEYS = tuple(t[0] for t in TEMPLATES)
FREE = "free"
SAME, ONE = 1, 2  # "both or neither", "exactly one"
MAX_SOURCE = 400


def template(key: str) -> tuple[str, float, str, str] | None:
    return next((t for t in TEMPLATES if t[0] == key), None)


def statement(key: str, lang: str | None) -> str:
    """A template's innocuous statement in a survey language (app/ui_catalog.json)."""
    found = template(key)
    return tr(lang, found[2], found[3]) if found else ""


def explanation(lang: str | None) -> str:
    """The fixed explanation for participants, the same in every survey."""
    return tr(lang, "Diese Frage ist so gestellt, dass Ihre Antwort geschützt bleibt: Sie geben nur an, ob beide "
                    "Aussagen oder keine von beiden auf Sie zutreffen oder genau eine. Niemand, auch nicht die "
                    "Forschenden, kann aus Ihrer einzelnen Antwort ablesen, ob die erste Aussage auf Sie zutrifft.",
              "This question is asked in a way that keeps your answer protected: you only say whether both statements "
              "or neither apply to you, or exactly one. Nobody, not even the researchers, can tell from your single "
              "answer whether the first statement applies to you.")


def choices(lang: str | None) -> list[tuple[int, str]]:
    return [(SAME, tr(lang, "Beide Aussagen treffen zu oder keine von beiden", "Both statements apply or neither does")),
            (ONE, tr(lang, "Genau eine der beiden Aussagen trifft zu", "Exactly one of the two statements applies"))]


def _num(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", ".").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


@register
class Crosswise(ItemType):
    key = "crosswise"
    paper = "answer"
    label = Both("Heikle Frage (Kreuzmodell)", "Sensitive question (crosswise model)")
    short = Both("Heikles anonym schätzen", "Estimate sensitive traits anonymously")
    description = Both("Heikle Frage mit dem Kreuzmodell: Teilnehmende sagen nur, ob beide oder keine von zwei Aussagen "
                       "zutreffen oder genau eine; geschätzt wird der Anteil in der Stichprobe",
                       "Sensitive question with the crosswise model: participants only say whether both or neither of two "
                       "statements apply, or exactly one; the share in the sample is estimated")
    order = 44
    fact_sheet = FactSheet(
        "classic",
        keywords=["Randomized Response", "RRT", "Kreuzmodell", "Crosswise", "heikel", "sensitive", "sozial erwünscht",
                  "social desirability", "anonym", "Plagiat", "Drogen", "drugs"],
        can=[("Fragt eine heikle Aussage zusammen mit einer harmlosen, deren Anteil bekannt ist; gespeichert wird nur "
              "„beide oder keine“ oder „genau eine“.",
              "Asks a sensitive statement together with an innocuous one whose share is known; only “both or neither” "
              "or “exactly one” is stored."),
             ("Schätzt den Anteil in der Stichprobe mit 95-%-Intervall, auch je Gruppe; auf Wunsch mit Kontrollaussage "
              "und einer direkt gefragten Hälfte zum Vergleich.",
              "Estimates the share in the sample with a 95% interval, also per group; optionally with a control statement "
              "and a half asked directly for comparison.")],
        good_for=[("Verhalten, das man ungern zugibt: Plagiat, Steuerhinterziehung, Drogen, Schwarzarbeit",
                   "Behaviour people are reluctant to admit: plagiarism, tax evasion, drugs, undeclared work")],
        not_for=[("Kleine Stichproben (unter einigen Hundert wird die Schätzung sehr ungenau)",
                  "Small samples (below a few hundred the estimate becomes very imprecise)"),
                 ("Werte einzelner Personen: Es gibt keine", "Values of single persons: there are none")],
        designs=["cross"],
        examples=[("Ich habe in einer Hausarbeit schon einmal Textstellen ohne Quellenangabe übernommen.",
                   "I have copied passages without citing them in a term paper before.")],
    )
    levels = ("nominal",)
    result_kind = "categorical"  # its own block (results._TYPE_RESULTS), no list of answers
    templates = TEMPLATES  # the editor lists them to choose from
    in_diary = False  # a diary study asks again and again: not offered there (editor.base.palette_types)
    scale_keys = ("template", "p", "control", "control_template", "direct_half", "check")
    import_rules = {"template": r_one(*TEMPLATE_KEYS, FREE), "p": r_num(0.01, 0.99), "source": r_text(MAX_SOURCE),
                    "control": r_flag, "control_template": r_one(*TEMPLATE_KEYS), "direct_half": r_flag,
                    "check": r_flag}

    def default_config(self) -> dict[str, Any]:
        return {"template": "mother_q1", "p": 0.25, "source": "", "control": False, "control_template": "father_q4",
                "direct_half": False, "check": False}

    def default_texts(self, lang: str | None) -> dict[str, str]:
        return {"question": tr(lang, "Bitte lesen Sie die beiden Aussagen.", "Please read the two statements."),
                "sensitive": "", "innocuous": "", "control": ""}

    # --- settings ------------------------------------------------------------------------------------------------

    def share(self, item: Any) -> float:
        """p, the known share of the innocuous statement."""
        c = read_cfg(item)
        found = template(c.get("template") or "")
        return found[1] if found else float(c.get("p") or 0.5)

    def control_share(self, item: Any) -> float:
        found = template(read_cfg(item).get("control_template") or "")
        return found[1] if found else 0.25

    def explanation(self, lang: str | None) -> str:
        return explanation(lang)

    def choices(self, lang: str | None) -> list[tuple[int, str]]:
        return choices(lang)

    def control_innocuous(self, item: Any, lang: str | None) -> str:
        return statement(read_cfg(item).get("control_template") or "father_q4", lang)

    def innocuous(self, item: Any, lang: str | None) -> str:
        key = read_cfg(item).get("template") or ""
        return statement(key, lang) if template(key) else item.text("innocuous", lang)

    def source(self, item: Any) -> str:
        """The source of p: Jann et al. (2012) for a template, the researchers' own for a statement of their own."""
        return rrt.JANN_2012 if template(read_cfg(item).get("template") or "") else (read_cfg(item).get("source") or "")

    def update_from_form(self, item: Any, form: Any, lang: str, structural: bool) -> None:
        texts = dict(item.texts or {})
        texts[lang] = {**texts.get(lang, {}), "question": form.get("question", "").strip(),
                       "sensitive": form.get("sensitive", "").strip(), "innocuous": form.get("innocuous", "").strip(),
                       "control": form.get("control_text", "").strip()}
        item.texts = texts
        if not structural or "cw_shown" not in form:
            return
        chosen = form.get("template") if form.get("template") in (*TEMPLATE_KEYS, FREE) else "mother_q1"
        config = {**(item.config or {}), "template": chosen, "source": (form.get("source") or "").strip()[:MAX_SOURCE],
                  "control": bool(form.get("control")), "direct_half": bool(form.get("direct_half")),
                  "check": bool(form.get("check"))}
        if chosen == FREE:
            p = _num(form.get("p"))
            if p is not None and p > 1:
                p /= 100  # typed in per cent
            if p is None or not 0.01 <= p <= 0.99:
                raise FormRefused(de_en("Bitte den bekannten Anteil der harmlosen Aussage angeben (1 bis 99 %).",
                                        "Please give the known share of the innocuous statement (1 to 99%)."))
            if abs(p - 0.5) < 1e-9:
                raise FormRefused(de_en("Ein Anteil von 50 % geht nicht: Dann sagt keine Antwort etwas über die heikle "
                                        "Aussage.", "A share of 50% is not possible: then no answer says anything about "
                                        "the sensitive statement."))
            config["p"] = round(p, 4)
        others = [k for k in TEMPLATE_KEYS if k != chosen]
        wanted = form.get("control_template")
        config["control_template"] = wanted if wanted in others else others[0]
        item.config = config

    def validate(self, item: Any) -> list[str]:
        problems = []
        if not item.text("sensitive").strip():
            problems.append(de_en("die heikle Aussage fehlt", "the sensitive statement is missing"))
        if read_cfg(item).get("template") == FREE and not item.text("innocuous").strip():
            problems.append(de_en("die harmlose Aussage fehlt", "the innocuous statement is missing"))
        if read_cfg(item).get("control") and not item.text("control").strip():
            problems.append(de_en("die Kontrollaussage fehlt", "the control statement is missing"))
        return problems

    def check_warnings(self, item: Any) -> list[str]:
        out = []
        if abs(self.share(item) - 0.5) < rrt.MIN_DISTANCE:
            out.append(de_en("Anteil der harmlosen Aussage nahe 50 %: Die Schätzung wird sehr ungenau; besser unter 35 % "
                             "oder über 65 %", "share of the innocuous statement close to 50%: the estimate becomes very "
                             "imprecise; better below 35% or above 65%"))
        if read_cfg(item).get("template") == FREE and not (read_cfg(item).get("source") or "").strip():
            out.append(de_en("Quelle für den Anteil der harmlosen Aussage fehlt", "source of the share of the innocuous "
                             "statement is missing"))
        return out

    def source_groups(self, item: Any) -> list[tuple[str, list[str]]]:
        found = [rrt.YU_2008, rrt.JANN_2012] + ([rrt.HOEGLINGER_2017] if read_cfg(item).get("control") else [])
        own = (read_cfg(item).get("source") or "").strip()
        if read_cfg(item).get("template") == FREE and own:
            found.append(own)
        return [(de_en("Heikle Frage: Kreuzmodell", "Sensitive question: crosswise model"), found)]

    def references(self, item: Any) -> list[str]:
        return [rrt.JANN_2012]

    # --- participant side ----------------------------------------------------------------------------------------

    def arm(self, item: Any, seed: Any) -> str:
        """The half a person is in ("cm" or "direct"), drawn from the seed of the page (models.display_seed): stable
        for one person, about half each."""
        if not read_cfg(item).get("direct_half") or seed is None:
            return "cm"
        digest = hashlib.sha256(f"{seed}:{item.id}:direct".encode()).digest()
        return "direct" if digest[0] % 2 else "cm"

    def _pick(self, form: Any, name: str, allowed: tuple[int, ...]) -> int | None:
        raw = (form.get(name) or "").strip()
        value = whole(raw)  # ASCII digits only: "²".isdigit() is true, int("²") fails (app/digits.py)
        return value if value in allowed else None

    def parse_answer(self, item: Any, form: Any, lang: str | None = "de", meta: Any = None) -> dict[str, Any] | None:
        c = read_cfg(item)
        arm = "direct" if c.get("direct_half") and form.get(f"i{item.id}_arm") == "direct" else "cm"
        out: dict[str, Any] = {"arm": arm}
        main = self._pick(form, f"i{item.id}", (SAME, ONE) if arm == "cm" else (0, 1))
        control = self._pick(form, f"i{item.id}_c", (SAME, ONE)) if c.get("control") and arm == "cm" else None
        check = self._pick(form, f"i{item.id}_u", (SAME, ONE)) if c.get("check") and arm == "cm" else None
        if main is None and control is None and check is None:
            if item.required:
                raise AnswerError(tr(lang, "Bitte wählen Sie eine Antwort.", "Please choose an answer."))
            return None
        if main is not None:
            out["a" if arm == "cm" else "d"] = main
        if control is not None:
            out["c"] = control
        if check is not None:
            out["u"] = check
        if item.required and (main is None or (c.get("control") and arm == "cm" and control is None)):
            raise AnswerError(tr(lang, "Bitte wählen Sie eine Antwort.", "Please choose an answer."))
        return out

    def display_value(self, item: Any, form: Any, meta: Any = None) -> dict[str, Any]:
        arm = "direct" if form.get(f"i{item.id}_arm") == "direct" else "cm"
        out: dict[str, Any] = {"arm": arm}
        for key, name in (("a" if arm == "cm" else "d", f"i{item.id}"), ("c", f"i{item.id}_c"), ("u", f"i{item.id}_u")):
            v = self._pick(form, name, (0, 1, SAME, ONE))
            if v is not None:
                out[key] = v
        return out

    def is_missing(self, item: Any, answer: Any) -> bool:
        return not isinstance(answer, dict) or ("a" not in answer and "d" not in answer)

    # --- export ----------------------------------------------------------------------------------------------------

    def export_columns(self, item: Any) -> list[tuple[str, str]]:
        c = read_cfg(item)
        cols = [(item.code, "Kreuzmodell: 1 = beide oder keine, 2 = genau eine")]
        if c.get("direct_half"):
            cols += [(f"{item.code}_direct", "Direkt gefragt: 1 = ja (direkte Hälfte), 0 = Kreuzmodell"),
                     (f"{item.code}_dq", "Direkte Frage: 1 = trifft zu, 0 = trifft nicht zu")]
        if c.get("control"):
            cols.append((f"{item.code}_ctrl", "Kontrollpaar: 1 = beide oder keine, 2 = genau eine"))
        if c.get("check"):
            cols.append((f"{item.code}_check", "Verständnisfrage: 1 = richtig, 0 = falsch"))
        return cols

    def export_values(self, item: Any, answer: Any) -> dict[str, Any]:
        a = answer if isinstance(answer, dict) else {}
        c = read_cfg(item)
        out: dict[str, Any] = {item.code: a.get("a")}
        if c.get("direct_half"):
            out[f"{item.code}_direct"] = (1 if a.get("arm") == "direct" else 0) if a else None
            out[f"{item.code}_dq"] = a.get("d")
        if c.get("control"):
            out[f"{item.code}_ctrl"] = a.get("c")
        if c.get("check"):
            out[f"{item.code}_check"] = None if a.get("u") is None else int(a.get("u") == SAME)
        return out

    def result_column(self, item: Any, column: str) -> tuple[str | None, str, Any]:
        return None, "", None  # no list of answers: the estimate is the result (results._crosswise)

    def column_level(self, item: Any, column: str) -> str:
        return "nominal"

    def codebook_info(self, item: Any, column: str, lang: str | None,
                      ui: str | None = None) -> tuple[str, str, list[str]] | None:
        p = self.share(item)
        if column in (item.code, f"{item.code}_ctrl"):
            share = p if column == item.code else self.control_share(item)
            return "Zahl", "1, 2", [
                in_lang(ui, "1 = beide Aussagen treffen zu oder keine, 2 = genau eine", "1 = both statements apply or "
                        "neither, 2 = exactly one"),
                in_lang(ui, "Kreuzmodell (Yu et al., 2008): die harmlose Aussage hat den bekannten Anteil p = {p}; ob sie "
                        "zutrifft, wurde nicht erfragt. Der Wert sagt über eine einzelne Person nichts aus; der Anteil der "
                        "heiklen Aussage ist π = (λ + p − 1) / (2p − 1) mit λ = Anteil der 1",
                        "crosswise model (Yu et al., 2008): the innocuous statement has the known share p = {p}; whether "
                        "it applies was not asked. The value says nothing about a single person; the share of the "
                        "sensitive statement is π = (λ + p − 1) / (2p − 1) with λ = share of 1", p=share),
                in_lang(ui, "Kontrollpaar mit einer Aussage, die auf niemanden zutrifft (Höglinger & Diekmann, 2017): "
                        "geschätzt wird der Anteil falscher Treffer", "control pair with a statement that applies to "
                        "nobody (Höglinger & Diekmann, 2017): estimates the share of false hits")
                if column != item.code else in_lang(ui, "leer = nicht beantwortet oder direkt gefragt",
                                                    "empty = not answered or asked directly")]
        if column == f"{item.code}_direct":
            return "Zahl", "0, 1", [in_lang(ui, "zufällig je Person gezogen", "drawn at random per person")]
        if column == f"{item.code}_dq":
            return "Zahl", "0, 1", [in_lang(ui, "nur in der direkt gefragten Hälfte", "only in the half asked directly")]
        if column == f"{item.code}_check":
            return "Zahl", "0, 1", [in_lang(ui, "richtig ist „beide oder keine“, wenn beide Aussagen zutreffen",
                                            "right is “both or neither” when both statements apply")]
        return None

    def questionnaire_lines(self, item: Any, lang: str | None) -> list[str]:
        lines = [f"  - A: {item.text('sensitive', lang)}", f"  - B: {self.innocuous(item, lang)} (p = {self.share(item)})"]
        return lines + [f"  - ( ) {label}" for _code, label in choices(lang)]

    # --- results ---------------------------------------------------------------------------------------------------

    def _flags(self, item: Any, table: Any, weights: Any, key: str, arm: str = "cm") -> tuple[list[bool], list[float] | None]:
        """The answers of one column as flags (1 = "both or neither", or "yes" directly) with their weights."""
        col = {"a": item.code, "c": f"{item.code}_ctrl", "d": f"{item.code}_dq"}[key]
        flags, wts = [], []
        for n, row in enumerate(table):
            v = row.get(col)
            if v in (None, ""):
                continue
            if read_cfg(item).get("direct_half") and (row.get(f"{item.code}_direct") == 1) != (arm == "direct"):
                continue
            flags.append(int(v) == 1)
            wts.append(weights[n] if weights is not None else 1.0)
        return flags, (wts if weights is not None else None)

    def results(self, item: Any, table: Any, weights: Any = None) -> dict[str, Any]:
        """The estimate of the sensitive share, the control pair, the direct half and the comprehension question."""
        c = read_cfg(item)
        same, wts = self._flags(item, table, weights, "a")
        out: dict[str, Any] = {"persons": len(same), "p": self.share(item), "few": len(same) < rrt.FEW,
                               "small": len(same) < 5, "estimate": rrt.crosswise(same, self.share(item), wts),
                               "weighted": weights is not None}
        if c.get("control"):
            ctrl, cw = self._flags(item, table, weights, "c")
            out["control"] = rrt.crosswise(ctrl, self.control_share(item), cw) if len(ctrl) >= 5 else None
            out["control_n"] = len(ctrl)
        if c.get("direct_half"):
            yes, dw = self._flags(item, table, weights, "d", "direct")
            out["direct"] = rrt.direct(yes, dw) if len(yes) >= 5 else None
            out["direct_n"] = len(yes)
            out["vs_direct"] = rrt.difference(out["estimate"], out["direct"]) if not out["small"] else None
        if c.get("check"):
            checks = [row.get(f"{item.code}_check") for row in table if row.get(f"{item.code}_check") in (0, 1)]
            out["check_n"] = len(checks)
            out["check_right"] = sum(checks) / len(checks) if len(checks) >= 5 else None
        return out

    def group_block(self, item: Any, table: Any, member: Any, shown: Any, weights: Any, least: int) -> dict[str, Any]:
        """The estimate per group of a comparison (app/compare.py) with the z test of two groups or the Wald χ² test
        of more (app/rrt.py)."""
        per = []
        for code, label in shown:
            rows = [r for r, g in zip(table, member, strict=True) if g == code]
            wts = [w for w, g in zip(weights, member, strict=True) if g == code] if weights is not None else None
            same, ws = self._flags(item, rows, wts, "a")
            est = rrt.crosswise(same, self.share(item), ws) if len(same) >= least else None
            per.append({"code": code, "label": label, "n": len(same), "estimate": est})
        kept = [g["estimate"] for g in per if g["estimate"]]
        test = (rrt.difference(kept[0], kept[1]) if len(kept) == 2 else rrt.equal_shares(kept)) if len(kept) >= 2 else None
        return {"kind": "rrt", "code": item.code, "label": "", "groups": [(g["code"], g["label"]) for g in per],
                "per": per, "rrt_test": test, "weighted": weights is not None}

    # --- dummy data, duration -----------------------------------------------------------------------------------

    def dummy_fields(self, item: Any, rng: Any, meta: Any, answers: Any = None) -> dict[str, str]:
        c = read_cfg(item)
        arm = "direct" if c.get("direct_half") and rng.random() < 0.5 else "cm"
        out = {f"i{item.id}_arm": arm, f"i{item.id}": str(rng.choice((SAME, ONE)) if arm == "cm" else rng.choice((0, 1)))}
        if c.get("control") and arm == "cm":
            out[f"i{item.id}_c"] = str(rng.choice((SAME, ONE)))
        if c.get("check") and arm == "cm":
            out[f"i{item.id}_u"] = str(SAME if rng.random() < 0.85 else ONE)
        return out

    def seconds(self, item: Any, read: float) -> float:
        c = read_cfg(item)
        return read + 25 + (15 if c.get("control") else 0) + (8 if c.get("check") else 0)  # the explanation, two statements
