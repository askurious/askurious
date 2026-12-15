"""Heikle Frage (Listen-Experiment): a sensitive question asked as a list experiment (item count technique; Miller,
1984; Blair & Imai, 2012).

The researchers write 3 to 6 innocuous statements and one sensitive statement. Each person is drawn into one half on
the page (self-randomised, from the seed of the page): the control half sees the innocuous statements, the treated
half the same ones and the sensitive one among them, both in an order shuffled per person. A person names only how
many statements apply, never which; only that number, the half and the order shown are stored. The share of the
sensitive trait is the difference of the mean counts (app/listexp.py).

Option of the editor (off by default): a random half asked directly ("Trifft diese Aussage auf Sie zu?"), to compare
with the list estimate; then half the persons are asked directly and a quarter each sees one of the two lists.

Stored answer: {"arm": "list" | "direct", "t": 1 | 0, "n": count, "o": "2,S,1,3", "d": 1 | 0}.
Export: <code> (the count), <code>_list (1 = list with the sensitive statement, 0 = without), <code>_order (the
statements in the order shown: their numbers, S for the sensitive one), with the option <code>_direct (1 = asked
directly) and <code>_dq (the direct answer, 1 = ja). No estimate per person: there is none."""
import hashlib
import random
from typing import Any

from app import listexp, rrt
from app.digits import whole
from app.items import register
from app.items.base import (  # rules for survey files, see base.py
    AnswerError,
    FactSheet,  # what the type can do and is for (app/element_types.py)
    FormRefused,
    ItemType,
    in_lang,
    r_flag,
    read_cfg,
)
from app.lang import Both, de_en
from app.ui_i18n import tr

SENSITIVE = "S"


def explanation(lang: str | None) -> str:
    """The fixed explanation for participants, the same in every survey."""
    return tr(lang, "Bitte geben Sie nur an, wie viele der folgenden Aussagen auf Sie zutreffen, nicht welche. So "
                    "bleibt Ihre Antwort zu jeder einzelnen Aussage geschützt.",
              "Please only say how many of the following statements apply to you, not which ones. This keeps your "
              "answer to each single statement protected.")


def innocuous_lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


@register
class ListExperiment(ItemType):
    key = "list_experiment"
    label = Both("Heikle Frage (Listen-Experiment)", "Sensitive question (list experiment)")
    short = Both("Heikles über Anzahlen schätzen", "Estimate sensitive traits through counts")
    description = Both("Heikle Frage als Listen-Experiment: Teilnehmende nennen nur, wie viele Aussagen einer Liste "
                       "zutreffen; eine zufällige Hälfte sieht die heikle Aussage zusätzlich in der Liste",
                       "Sensitive question as a list experiment: participants only say how many statements of a list "
                       "apply; a random half sees the sensitive statement in the list as well")
    order = 45
    fact_sheet = FactSheet(
        "classic",
        keywords=["List Experiment", "Listenexperiment", "Item Count", "Unmatched Count", "heikel", "sensitive",
                  "sozial erwünscht", "social desirability", "anonym"],
        can=[("Zeigt 3 bis 6 harmlose Aussagen, einer zufälligen Hälfte zusätzlich die heikle; gespeichert wird nur "
              "die Anzahl der zutreffenden Aussagen.",
              "Shows 3 to 6 innocuous statements, to a random half also the sensitive one; only the number of "
              "statements that apply is stored."),
             ("Schätzt den Anteil als Unterschied der Mittelwerte mit 95-%-Intervall, auch je Gruppe; prüft auf einen "
              "Designeffekt und auf Boden- und Deckeneffekte.",
              "Estimates the share as the difference of the means with a 95% interval, also per group; checks for a "
              "design effect and for floor and ceiling effects.")],
        good_for=[("Verhalten oder Einstellungen, die man ungern zugibt, wenn keine harmlose Aussage mit bekanntem "
                   "Anteil zur Hand ist", "Behaviour or attitudes people are reluctant to admit when no innocuous "
                   "statement with a known share is at hand")],
        not_for=[("Kleine Stichproben (die Schätzung ist ungenauer als beim Kreuzmodell)",
                  "Small samples (the estimate is less precise than with the crosswise model)"),
                 ("Werte einzelner Personen: Es gibt keine", "Values of single people: there are none")],
        designs=["cross"],
        examples=[("Ich habe in den letzten zwölf Monaten Schwarzarbeit in Anspruch genommen.",
                   "I have used undeclared work in the last twelve months.")],
    )
    levels = ("metric",)
    result_kind = "categorical"  # its own block (results._TYPE_RESULTS), no list of answers
    in_diary = False  # a diary study asks again and again: not offered there (editor.base.palette_types)
    scale_keys = ("direct_half",)
    import_rules = {"direct_half": r_flag}

    def default_config(self) -> dict[str, Any]:
        return {"direct_half": False}

    def default_texts(self, lang: str | None) -> dict[str, str]:
        return {"question": tr(lang, "Wie viele der folgenden Aussagen treffen auf Sie zu?",
                               "How many of the following statements apply to you?"),
                "sensitive": "", "innocuous": ""}

    # --- settings ------------------------------------------------------------------------------------------------

    def items_of(self, item: Any, lang: str | None = None) -> list[str]:
        """The innocuous statements in a survey language."""
        return innocuous_lines(item.text("innocuous", lang))

    def size(self, item: Any) -> int:
        """J, the number of innocuous statements (in the language of the survey)."""
        return len(self.items_of(item))

    def explanation(self, lang: str | None) -> str:
        return explanation(lang)

    def update_from_form(self, item: Any, form: Any, lang: str, structural: bool) -> None:
        lines = innocuous_lines(form.get("innocuous", ""))
        # fewer than 3 is a draft while typing (the page saves by itself); the check before the start names it
        if structural and "le_shown" in form and len(lines) > listexp.MAX_ITEMS:
            raise FormRefused(de_en("Bitte höchstens 6 harmlose Aussagen angeben, eine je Zeile.",
                                    "Please give at most 6 innocuous statements, one per line."))
        texts = dict(item.texts or {})
        texts[lang] = {**texts.get(lang, {}), "question": form.get("question", "").strip(),
                       "sensitive": form.get("sensitive", "").strip(), "innocuous": "\n".join(lines)}
        item.texts = texts
        if structural and "le_shown" in form:
            item.config = {**(item.config or {}), "direct_half": bool(form.get("direct_half"))}

    def validate(self, item: Any) -> list[str]:
        problems = []
        if not item.text("sensitive").strip():
            problems.append(de_en("die heikle Aussage fehlt", "the sensitive statement is missing"))
        if not listexp.MIN_ITEMS <= self.size(item) <= listexp.MAX_ITEMS:
            problems.append(de_en("es braucht 3 bis 6 harmlose Aussagen", "3 to 6 innocuous statements are needed"))
        return problems

    def source_groups(self, item: Any) -> list[tuple[str, list[str]]]:
        return [(de_en("Heikle Frage: Listen-Experiment", "Sensitive question: list experiment"),
                 [listexp.MILLER_1984, listexp.BLAIR_IMAI_2012, listexp.WELCH_1947])]

    def references(self, item: Any) -> list[str]:
        return [listexp.BLAIR_IMAI_2012]

    # --- participant side ----------------------------------------------------------------------------------------

    def _digest(self, item: Any, seed: Any, what: str) -> bytes:
        return hashlib.sha256(f"{seed}:{item.id}:{what}".encode()).digest()

    def arm(self, item: Any, seed: Any) -> str:
        """"direct" for the half asked directly (with the option), else "list"; stable for one person."""
        if not read_cfg(item).get("direct_half") or seed is None:
            return "list"
        return "direct" if self._digest(item, seed, "direct")[0] % 2 else "list"

    def treated(self, item: Any, seed: Any) -> int:
        """1 for the half that sees the sensitive statement in the list, 0 for the control half."""
        if seed is None:
            return 0
        return self._digest(item, seed, "list")[0] % 2

    def list_order(self, item: Any, seed: Any, treated: int) -> list[str]:
        """The statements in the order shown: "1".."J" for the innocuous ones, S for the sensitive one."""
        keys = [str(n) for n in range(1, self.size(item) + 1)] + ([SENSITIVE] if treated else [])
        random.Random(int.from_bytes(self._digest(item, seed, "order")[:8], "big")).shuffle(keys)
        return keys

    def shown(self, item: Any, seed: Any, lang: str | None) -> dict[str, Any]:
        """What the page shows a person: the half, the order and the statements in that order."""
        arm, treated = self.arm(item, seed), self.treated(item, seed)
        keys = self.list_order(item, seed, treated)
        texts = self.items_of(item, lang)
        rows = [item.text("sensitive", lang) if k == SENSITIVE else (texts[int(k) - 1] if int(k) <= len(texts) else "")
                for k in keys]
        return {"arm": arm, "treated": treated, "order": ",".join(keys), "rows": rows,
                "counts": list(range(len(keys) + 1))}

    def parse_answer(self, item: Any, form: Any, lang: str | None = "de", meta: Any = None) -> dict[str, Any] | None:
        arm = "direct" if read_cfg(item).get("direct_half") and form.get(f"i{item.id}_arm") == "direct" else "list"
        raw = (form.get(f"i{item.id}") or "").strip()
        if arm == "direct":
            value = int(raw) if raw in ("0", "1") else None
            if value is None:
                if item.required:
                    raise AnswerError(tr(lang, "Bitte wählen Sie eine Antwort.", "Please choose an answer."))
                return None
            return {"arm": arm, "d": value}
        treated = 1 if form.get(f"i{item.id}_t") == "1" else 0
        order = [k for k in (form.get(f"i{item.id}_o") or "").split(",") if k]
        top = self.size(item) + treated
        valid = set(order) == {str(n) for n in range(1, self.size(item) + 1)} | ({SENSITIVE} if treated else set())
        count = whole(raw, most=2)  # ASCII digits only (app/digits.py)
        count = count if count is not None and count <= top else None
        if count is None:
            if item.required:
                raise AnswerError(tr(lang, "Bitte wählen Sie eine Anzahl.", "Please choose a number."))
            return None
        return {"arm": arm, "t": treated, "n": count, "o": ",".join(order) if valid else ""}

    def display_value(self, item: Any, form: Any, meta: Any = None) -> dict[str, Any]:
        raw = (form.get(f"i{item.id}") or "").strip()
        if form.get(f"i{item.id}_arm") == "direct":
            return {"arm": "direct", "d": int(raw)} if raw in ("0", "1") else {"arm": "direct"}
        out: dict[str, Any] = {"arm": "list", "t": 1 if form.get(f"i{item.id}_t") == "1" else 0}
        if whole(raw, most=2) is not None:
            out["n"] = whole(raw, most=2)
        return out

    def is_missing(self, item: Any, answer: Any) -> bool:
        return not isinstance(answer, dict) or ("n" not in answer and "d" not in answer)

    # --- export ----------------------------------------------------------------------------------------------------

    def export_columns(self, item: Any) -> list[tuple[str, str]]:
        cols = [(item.code, "Listen-Experiment: Anzahl zutreffender Aussagen"),
                (f"{item.code}_list", "Liste: 1 = mit der heiklen Aussage, 0 = ohne"),
                (f"{item.code}_order", "Reihenfolge der gezeigten Aussagen (Nummern, S = heikle Aussage)")]
        if read_cfg(item).get("direct_half"):
            cols += [(f"{item.code}_direct", "Direkt gefragt: 1 = ja (direkte Hälfte), 0 = Liste"),
                     (f"{item.code}_dq", "Direkte Frage: 1 = trifft zu, 0 = trifft nicht zu")]
        return cols

    def export_values(self, item: Any, answer: Any) -> dict[str, Any]:
        a = answer if isinstance(answer, dict) else {}
        listed = a.get("arm", "list") == "list" and "n" in a
        out: dict[str, Any] = {item.code: a.get("n"), f"{item.code}_list": a.get("t") if listed else None,
                               f"{item.code}_order": (a.get("o") or None) if listed else None}
        if read_cfg(item).get("direct_half"):
            out[f"{item.code}_direct"] = (1 if a.get("arm") == "direct" else 0) if a else None
            out[f"{item.code}_dq"] = a.get("d")
        return out

    def result_column(self, item: Any, column: str) -> tuple[str | None, str, Any]:
        return None, "", None  # no list of answers: the estimate is the result (results._sensitive)

    def column_level(self, item: Any, column: str) -> str:
        return "metric" if column == item.code else "nominal"

    def codebook_info(self, item: Any, column: str, lang: str | None,
                      ui: str | None = None) -> tuple[str, str, list[str]] | None:
        j = self.size(item)
        if column == item.code:
            return "Zahl", f"0–{j + 1}", [
                in_lang(ui, "Anzahl der zutreffenden Aussagen; {j} harmlose Aussagen, in der Liste mit der heiklen "
                        "Aussage {k}", "number of statements that apply; {j} innocuous statements, {k} in the list with "
                        "the sensitive statement", j=j, k=j + 1),
                in_lang(ui, "Listen-Experiment (Blair & Imai, 2012): Der Wert sagt über eine einzelne Person nichts "
                        "aus; der Anteil der heiklen Aussage ist der Unterschied der Mittelwerte der Listen mit und ohne "
                        "sie", "list experiment (Blair & Imai, 2012): the value says nothing about a single person; the "
                        "share of the sensitive statement is the difference of the means of the lists with and without "
                        "it")]
        if column == f"{item.code}_list":
            return "Zahl", "0, 1", [in_lang(ui, "zufällig je Person gezogen", "drawn at random per person")]
        if column == f"{item.code}_order":
            return "Reihenfolge", in_lang(ui, "Nummern der Aussagen, getrennt durch Komma", "numbers of the statements, "
                                          "separated by commas"), [
                in_lang(ui, "die Nummern der harmlosen Aussagen in der gezeigten Reihenfolge, S = die heikle Aussage",
                        "the numbers of the innocuous statements in the order shown, S = the sensitive statement")]
        if column == f"{item.code}_direct":
            return "Zahl", "0, 1", [in_lang(ui, "zufällig je Person gezogen", "drawn at random per person")]
        if column == f"{item.code}_dq":
            return "Zahl", "0, 1", [in_lang(ui, "nur in der direkt gefragten Hälfte", "only in the half asked directly")]
        return None

    def questionnaire_lines(self, item: Any, lang: str | None) -> list[str]:
        lines = [f"  - {n}. {text}" for n, text in enumerate(self.items_of(item, lang), start=1)]
        return lines + [f"  - S: {item.text('sensitive', lang)} " + in_lang(lang, "(nur in der Hälfte mit der heiklen "
                                                                             "Aussage)", "(only in the half with the "
                                                                             "sensitive statement)")]

    # --- results ---------------------------------------------------------------------------------------------------

    def _counts(self, item: Any, table: Any, weights: Any) -> dict[int, tuple[list[int], list[float] | None]]:
        """The counts of each list (1 = with the sensitive statement) with their weights."""
        out: dict[int, tuple[list[int], list[float]]] = {0: ([], []), 1: ([], [])}
        for n, row in enumerate(table):
            v, t = row.get(item.code), row.get(f"{item.code}_list")
            if v in (None, "") or t not in (0, 1):
                continue
            out[int(t)][0].append(int(v))
            out[int(t)][1].append(weights[n] if weights is not None else 1.0)
        return {t: (c, w if weights is not None else None) for t, (c, w) in out.items()}

    def _direct(self, item: Any, table: Any, weights: Any) -> tuple[list[bool], list[float] | None]:
        flags, wts = [], []
        for n, row in enumerate(table):
            v = row.get(f"{item.code}_dq")
            if row.get(f"{item.code}_direct") == 1 and v in (0, 1):
                flags.append(v == 1)
                wts.append(weights[n] if weights is not None else 1.0)
        return flags, (wts if weights is not None else None)

    def results(self, item: Any, table: Any, weights: Any = None) -> dict[str, Any]:
        """The estimate of the sensitive share, the test of a design effect, floor and ceiling and the direct half."""
        counts = self._counts(item, table, weights)
        (treated, tw), (control, cw) = counts[1], counts[0]
        j = self.size(item)
        persons = len(treated) + len(control)
        small = len(treated) < 5 or len(control) < 5
        out: dict[str, Any] = {"persons": persons, "n_treated": len(treated), "n_control": len(control), "items": j,
                               "few": persons < rrt.FEW, "small": small, "weighted": weights is not None,
                               "estimate": None if small else listexp.estimate(treated, control, tw, cw),
                               "design": None if small else listexp.design_effect(treated, control, j),
                               "edges": None if small else listexp.edges(control, j)}
        if read_cfg(item).get("direct_half"):
            yes, dw = self._direct(item, table, weights)
            out["direct"] = rrt.direct(yes, dw) if len(yes) >= 5 else None
            out["direct_n"] = len(yes)
            out["vs_direct"] = listexp.difference(out["estimate"], out["direct"])
        return out

    def group_block(self, item: Any, table: Any, member: Any, shown: Any, weights: Any, least: int) -> dict[str, Any]:
        """The estimate per group of a comparison (app/compare.py) with the z test of two groups or the Wald χ² test
        of more (app/rrt.py)."""
        per = []
        for code, label in shown:
            rows = [r for r, g in zip(table, member, strict=True) if g == code]
            wts = [w for w, g in zip(weights, member, strict=True) if g == code] if weights is not None else None
            counts = self._counts(item, rows, wts)
            (treated, tw), (control, cw) = counts[1], counts[0]
            enough = min(len(treated), len(control)) >= max(least // 2, 5)
            est = listexp.estimate(treated, control, tw, cw) if enough else None
            per.append({"code": code, "label": label, "n": len(treated) + len(control), "estimate": est})
        kept = [g["estimate"] for g in per if g["estimate"]]
        test = (listexp.difference(kept[0], kept[1]) if len(kept) == 2 else rrt.equal_shares(kept)) if len(kept) >= 2 else None
        return {"kind": "rrt", "method": "list", "code": item.code, "label": "",
                "groups": [(g["code"], g["label"]) for g in per], "per": per, "rrt_test": test,
                "weighted": weights is not None}

    # --- dummy data, duration -----------------------------------------------------------------------------------

    def dummy_fields(self, item: Any, rng: Any, meta: Any, answers: Any = None) -> dict[str, str]:
        if read_cfg(item).get("direct_half") and rng.random() < 0.5:
            return {f"i{item.id}_arm": "direct", f"i{item.id}": str(rng.choice((0, 1)))}
        treated = rng.choice((0, 1))
        keys = [str(n) for n in range(1, self.size(item) + 1)] + ([SENSITIVE] if treated else [])
        rng.shuffle(keys)
        return {f"i{item.id}_arm": "list", f"i{item.id}_t": str(treated), f"i{item.id}_o": ",".join(keys),
                f"i{item.id}": str(rng.randint(0, len(keys)))}

    def seconds(self, item: Any, read: float) -> float:
        return read + 15 + 5 * (self.size(item) + 1)  # the explanation, then every statement of the list
