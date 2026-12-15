"""Gabor-Granger: the direct purchase question at fixed prices (Gabor & Granger, 1966).

Participants read a product description and are asked, price by price, whether they would buy the product at that
price. The researcher sets a ladder of 3 to 10 prices (config "prices", kept in ascending order) in a currency or
an own unit, as at the Van Westendorp element (items/psm.py). The answer per price (config "answer"):

  scale  the five-point purchase intention of the Newton-Miller-Smith questions of the Van Westendorp element
         (psm.NMS_LABELS, codes 1 … 5); the analysis weighs them with "weights" (psm.NMS_WEIGHTS, 0, 10, 30, 50, 70 %;
         Festlegung von Askurious)
  yesno  yes (1) or no (0)

The prices come in the classic adaptive order on one page without reloading it: the middle price first, after "buy"
a higher one, after "not buy" a lower one (binary search; "buy" on the scale = the top-2 box, codes 4 and 5). The
browser runs the search (participant-gabor.js, [data-gg]) and sends the field i<id>_adaptive; the server replays it
(gabor_granger_analysis.replay) and keeps only the answers on the path. Without JavaScript every price stands in a
list and every answer is kept as asked.

  answer = {"<position 1 … n>": code} (asked prices only)

Export: per price <code>_p<i> (asked) and <code>_p<i>_erschlossen (inferred: buying at a price means buying at every
lower one, refusing it means refusing every higher one; gabor_granger_analysis.infer). Demand, revenue, elasticity
and profit on the results page: app/gabor_granger_analysis.py, results.gabor_granger_curves.

Product images: as at the Van Westendorp element, an image element on the same page above it (Bild)."""
from typing import Any

from app import digits, units
from app import gabor_granger_analysis as gga
from app.items import register
from app.items.base import (  # rules for survey files, see base.py
    MAX_NUMBER,
    AnswerError,
    FactSheet,  # what the type can do and is for (app/element_types.py)
    ItemType,
    fill,
    in_lang,
    plain,
    r_int,
    r_list,
    r_num,
    r_one,
    r_text,
    read_cfg,
    whole,
)
from app.items.psm import NMS_LABELS, NMS_WEIGHTS
from app.lang import Both, de_en, english
from app.ui_i18n import pick, tr

ANSWERS = {"scale": "fünfstufige Kaufabsicht", "yesno": "ja / nein"}
ANSWERS_EN = {"scale": "five-point purchase intention", "yesno": "yes / no"}
MAX_DECIMALS = 4
DEFAULT_PRICES = [5, 10, 15, 20, 25]
CITATION = ("Gabor, A., & Granger, C. W. J. (1966). Price as an indicator of quality: Report on an enquiry. "
            "Economica, 33(129), 43–70. https://doi.org/10.2307/2552272")

ASK = {"de": "Würden Sie das Produkt zum Preis von {price} kaufen?",
       "en": "Would you buy the product at a price of {price}?"}
YESNO_LABELS = {"de": ["Nein, würde ich nicht kaufen", "Ja, würde ich kaufen"],
                "en": ["No, I would not buy it", "Yes, I would buy it"]}


@register
class GaborGranger(ItemType):
    key = "gabor_granger"
    # the ladder and the kind of answer say what a stored code at a position means: fixed once real answers exist
    read_keys = ("prices", "answer", "currency")
    import_rules = {"currency": r_one("", *units.CURRENCIES), "decimals": r_int(0, MAX_DECIMALS),
                    "prices": r_list(gga.MAX_PRICES, r_num(0, MAX_NUMBER), low=gga.MIN_PRICES),
                    "answer": r_one(*gga.ANSWERS), "weights": r_list(5, r_num(0, 100), low=5),
                    "unit_cost": r_num(0, MAX_NUMBER, none=True), "psm_item": r_text(64)}
    ratio_scale = False
    label = Both("Kaufbereitschaft (Gabor-Granger)", "Purchase intention (Gabor-Granger)")
    short = Both("Kauffrage zu festen Preisen", "Purchase question at fixed prices")
    description = Both("Würden Sie das Produkt zu diesem Preis kaufen? Gefragt wird zu festen Preisen, adaptiv: "
                       "nach einem Kauf höher, sonst niedriger. Ergebnis: Nachfrage-, Umsatz- und Gewinnkurve.",
                       "Would you buy the product at this price? Asked at fixed prices, adaptively: higher after a "
                       "purchase, lower otherwise. Result: demand, revenue and profit curves.")
    order = 39
    fact_sheet = FactSheet(
        "scales",
        keywords=["Gabor-Granger", "Preis", "Price", "Kaufbereitschaft", "Purchase intention", "Nachfragekurve",
                  "Demand curve", "Preiselastizität", "Price elasticity", "Umsatz", "Revenue"],
        can=[("3 bis 10 feste Preise, adaptiv in der Mitte begonnen.", "3 to 10 fixed prices, adaptively from the middle."),
             ("Fünfstufige Kaufabsicht oder ja / nein.", "Five-point purchase intention or yes / no."),
             ("Nachfrage, Umsatz, Elastizität und mit Stückkosten Gewinn.",
              "Demand, revenue, elasticity and, with unit costs, profit.")],
        good_for=[("Welcher von wenigen festen Preisen den höchsten Umsatz bringt",
                   "Which of a few fixed prices brings the highest revenue")],
        not_for=[("Die akzeptable Preisspanne ohne Vorgabe (dann Van Westendorp)",
                  "The acceptable price range without given prices (then Van Westendorp)"),
                 ("Wie Preis und andere Merkmale gegeneinander abgewogen werden (dann Conjoint)",
                  "How price and other attributes are traded off (then Conjoint)")],
        designs=["cross", "choice"],
        examples=[("Würden Sie ein Abo für Lernvideos für 9 € im Monat abschließen?",
                   "Would you take out a subscription to learning videos for €9 a month?")],
    )
    currencies = units.CURRENCIES

    @property
    def answer_kinds(self) -> dict[str, str]:
        return ANSWERS_EN if english() else ANSWERS

    def default_config(self) -> dict[str, Any]:
        return {"currency": "EUR", "decimals": 2, "prices": list(DEFAULT_PRICES), "answer": "scale",
                "weights": list(NMS_WEIGHTS), "unit_cost": None}

    def default_texts(self, lang: str | None) -> dict[str, Any]:
        return {"question": "", "product": "", "unit": "", "ask": pick(ASK, lang),
                "labels": list(pick(NMS_LABELS, lang)), "yesno": list(pick(YESNO_LABELS, lang))}

    def references(self, item: Any) -> list[str]:
        return [CITATION]

    def source_groups(self, item: Any) -> list[tuple[str, list[str]]]:
        return [(de_en("Gabor-Granger: direkte Kauffrage zu festen Preisen",
                       "Gabor-Granger: direct purchase question at fixed prices"), [CITATION])]

    # --- settings -------------------------------------------------------------------------------------------

    def prices(self, item: Any) -> list[float]:
        prices = read_cfg(item).get("prices") or DEFAULT_PRICES
        return sorted(float(p) if not float(p).is_integer() else int(p) for p in prices)

    def answer_kind(self, item: Any) -> str:
        kind = read_cfg(item).get("answer")
        return kind if kind in gga.ANSWERS else "scale"

    def weights(self, item: Any) -> list[float]:
        w = read_cfg(item).get("weights") or NMS_WEIGHTS
        return list(w) if len(w) == 5 else list(NMS_WEIGHTS)

    def unit_cost(self, item: Any) -> float | None:
        cost = read_cfg(item).get("unit_cost")
        return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None

    def scale_labels(self, item: Any, lang: str | None) -> list[str]:
        """The five answers of the scale in `lang`, code 1 first."""
        own = item.text("labels", lang) or []
        default = pick(NMS_LABELS, lang)
        return [(own[n] if n < len(own) and own[n] else default[n]) for n in range(5)]

    def yesno_labels(self, item: Any, lang: str | None) -> list[str]:
        """"No" (code 0) and "yes" (code 1) in `lang`."""
        own = item.text("yesno", lang) or []
        default = pick(YESNO_LABELS, lang)
        return [(own[n] if n < len(own) and own[n] else default[n]) for n in range(2)]

    def labels(self, item: Any, lang: str | None) -> dict[int, str]:
        """{code: label} of the answers in `lang`, in the order shown (buying first)."""
        if self.answer_kind(item) == "yesno":
            names = self.yesno_labels(item, lang)
            return {1: names[1], 0: names[0]}
        names = self.scale_labels(item, lang)
        return {n: names[n - 1] for n in range(5, 0, -1)}

    def psm_choices(self, item: Any) -> list[tuple[str, str]]:
        """[(code, question)] of the Van Westendorp elements of the survey, in their order, for the choice of the one
        shown beside this element in the results (app/price_compare.py)."""
        found = []
        for block in item.survey.blocks:
            for other in block.items:
                if other.type == "psm":
                    found.append((other.code, plain(other.text("question", item.survey.default_language) or "")[:80]))
        return found

    def unit_label(self, item: Any, lang: str | None) -> str:
        cur = read_cfg(item).get("currency")
        if cur in units.CURRENCIES:
            return units.CURRENCIES[cur]
        return item.text("unit", lang) or ""

    def places(self, item: Any) -> int:
        """Decimals of the prices as shown: none when every price is whole, else those of the element."""
        if all(float(p).is_integer() for p in self.prices(item)):
            return 0
        return min(max(int(read_cfg(item).get("decimals", 2) or 0), 0), MAX_DECIMALS)

    def amount(self, item: Any, value: float | None, lang: str | None) -> str:
        """A price as participants read it: German 9,99 €, English €9.99."""
        if value is None:
            return ""
        cur = read_cfg(item).get("currency")
        if cur in units.CURRENCIES:
            return units.fmt(value, "currency", cur, "", lang, self.places(item))
        return units.fmt(value, "number", "EUR", item.text("unit", lang) or "", lang, self.places(item))

    def ask(self, item: Any, position: int, lang: str | None, variables: Any = None) -> Any:
        """The question at the price of `position` (0-based), {price} filled in."""
        text = item.text("ask", lang) or pick(ASK, lang)
        price = self.amount(item, self.prices(item)[position], lang)
        return fill(text.replace("{price}", price), variables)

    # --- editor ---------------------------------------------------------------------------------------------

    def update_from_form(self, item: Any, form: Any, lang: str, structural: bool) -> None:
        texts = dict(item.texts or {})
        lt = dict(texts.get(lang, {}))
        lt.update(question=form.get("question", "").strip(), product=form.get("product", "").strip()[:5000],
                  unit=form.get("unit", "").strip()[:30])
        if "ask" in form:
            lt["ask"] = form.get("ask", "").strip()[:500]
        if "label" in form:
            lt["labels"] = [v.strip()[:80] for v in form.getlist("label")][:5][::-1]  # the editor lists 5 … 1
        if "yesno_label" in form:
            lt["yesno"] = [v.strip()[:80] for v in form.getlist("yesno_label")][:2][::-1]  # the editor lists yes, no
        texts[lang] = lt
        item.texts = texts
        c = dict(item.config or {})
        if "psm_item" in form:  # the Van Westendorp element shown beside it (app/price_compare.py): any time
            c["psm_item"] = form.get("psm_item", "").strip()[:64]
        if "unit_cost" in form:  # only for the analysis: changeable at any time
            cost = units.read_entry(form.get("unit_cost", ""), known=c.get("unit_cost"))
            c["unit_cost"] = cost if cost is not None and 0 <= cost <= MAX_NUMBER else None
        if structural:
            self._structure_from_form(c, form)
        item.config = c

    def _structure_from_form(self, c: dict[str, Any], form: Any) -> None:
        currency = form.get("currency", "EUR")
        c["currency"] = currency if currency in units.CURRENCIES else ""  # "" = own unit text
        d = whole(form.get("decimals", "").strip())
        c["decimals"] = min(d, MAX_DECIMALS) if d is not None else 2
        c["answer"] = form.get("answer") if form.get("answer") in gga.ANSWERS else "scale"
        if "price" in form:
            old = list(c.get("prices") or [])
            read = [units.read_entry(v, known=old) for v in form.getlist("price")]
            prices = sorted({float(p) for p in read if p is not None and 0 <= p <= MAX_NUMBER})
            c["prices"] = [int(p) if p.is_integer() else p for p in prices][:gga.MAX_PRICES]
        if "weight" in form:
            old = list(c.get("weights") or [])
            w = [units.read_entry(v, known=old) for v in form.getlist("weight")][::-1]
            c["weights"] = [min(max(x, 0), 100) for x in w] if len(w) == 5 and None not in w else list(NMS_WEIGHTS)

    def validate(self, item: Any) -> list[str]:
        problems = []
        prices = read_cfg(item).get("prices") or []
        if not gga.MIN_PRICES <= len(prices) <= gga.MAX_PRICES:
            problems.append(de_en("{min} bis {max} verschiedene Preise nötig, jetzt {n}",
                                  "{min} to {max} different prices needed, now {n}", min=gga.MIN_PRICES,
                                  max=gga.MAX_PRICES, n=len(prices)))
        if not (item.text("product") or "").strip():
            problems.append(de_en("Produktbeschreibung fehlt", "product description missing"))
        if "{price}" not in (item.text("ask") or ""):
            problems.append(de_en("Frage je Preis ohne Platzhalter {{price}}",
                                  "question per price without the placeholder {{price}}"))
        w = self.weights(item)
        if self.answer_kind(item) == "scale" and any(b < a for a, b in zip(w, w[1:], strict=False)):
            problems.append(de_en("Gewichte steigen nicht von „bestimmt nicht“ zu „bestimmt“",
                                  "weights do not rise from “definitely not” to “definitely”"))
        return problems

    # --- participant side ---------------------------------------------------------------------------------

    def analyse(self, item: Any, table: Any, passes: Any = (), weights: Any = None) -> dict[str, Any]:
        """Demand, revenue, elasticity and profit per price from the export rows (app/gabor_granger_analysis.py); the
        results page (results.gabor_granger_curves) adds the charts."""
        prices, answer = self.prices(item), self.answer_kind(item)
        found = gga.cases(table, item.code, len(prices), answer, passes, weights)
        return gga.analyse(found, prices, answer, self.weights(item), self.unit_cost(item),
                           weighted=weights is not None)

    def client_config(self, item: Any) -> dict[str, Any]:
        """What participant-gabor.js needs for the search: the number of prices and the kind of answer."""
        return {"n": len(self.prices(item)), "answer": self.answer_kind(item), "top": gga.TOP_BOX}

    def _given(self, item: Any, form: Any) -> dict[int, int]:
        allowed = gga.codes(self.answer_kind(item))
        out = {}
        for i in range(len(self.prices(item))):
            raw = (form.get(f"i{item.id}_p{i + 1}") or "").strip()
            code = digits.whole(raw, most=2)
            if code is not None and code in allowed:
                out[i] = code
        return out

    def parse_answer(self, item: Any, form: Any, lang: str | None = "de", meta: Any = None) -> dict[str, int] | None:
        n, kind = len(self.prices(item)), self.answer_kind(item)
        given = self._given(item, form)
        replayed, complete = gga.replay(n, given, kind)
        kept = replayed if form.get(f"i{item.id}_adaptive") == "1" else given  # the list: every answer as asked
        if item.required and not complete:
            raise AnswerError(tr(lang, "Bitte beantworten Sie die Frage zu jedem gezeigten Preis.",
                                 "Please answer the question for each price shown."))
        return {str(i + 1): code for i, code in sorted(kept.items())} or None

    def display_value(self, item: Any, form: Any, meta: Any = None) -> dict[str, int]:
        return {str(i + 1): code for i, code in self._given(item, form).items()}

    def is_missing(self, item: Any, answer: Any) -> bool:
        n, kind = len(self.prices(item)), self.answer_kind(item)
        asked = gga.positions(answer, n, kind)
        return not asked or not gga.replay(n, asked, kind)[1]

    def dummy_fields(self, item: Any, rng: Any, meta: Any, answers: Any = None) -> dict[str, str]:
        """A person with a highest price they would pay somewhere on (or off) the ladder, answering the search."""
        prices, kind = self.prices(item), self.answer_kind(item)
        limit = rng.uniform(prices[0] * 0.7, prices[-1] * 1.2)
        known: dict[int, bool] = {}
        fields = {f"i{item.id}_adaptive": "1"}
        while (i := gga.next_position(len(prices), known)) is not None:
            buy = prices[i] <= limit
            code = (1 if buy else 0) if kind == "yesno" else (rng.randint(4, 5) if buy else rng.randint(1, 3))
            known[i] = buy
            fields[f"i{item.id}_p{i + 1}"] = str(code)
        return fields

    def seconds(self, item: Any, read: float) -> float:
        steps = len(self.prices(item)).bit_length()  # at most floor(log2 n) + 1 prices are asked
        return read + 4 * steps

    def questionnaire_lines(self, item: Any, lang: str | None) -> list[str]:
        prices = ", ".join(self.amount(item, p, lang) for p in self.prices(item))
        return [tr(lang, "[Kauffrage zu festen Preisen, adaptiv aus der Mitte: {prices}]",
                   "[Purchase question at fixed prices, adaptive from the middle: {prices}]", prices=prices)]

    # --- export -------------------------------------------------------------------------------------------

    levels = ("ordinal",)

    def column_level(self, item: Any, column: str) -> str:
        return "nominal" if self.answer_kind(item) == "yesno" else "ordinal"

    def result_column(self, item: Any, column: str) -> tuple[str, str, dict[str, str] | None]:
        lang = item.survey.default_language
        return "categorical", "", {str(code): label for code, label in self.labels(item, lang).items()}

    def export_columns(self, item: Any) -> list[tuple[str, str]]:
        cols = []
        for i, price in enumerate(self.prices(item), start=1):
            shown = self.amount(item, price, "de")
            cols.append((f"{item.code}_p{i}", f"Gabor-Granger: Kaufabsicht bei {shown} (gefragt)"))
            cols.append((f"{item.code}_p{i}_erschlossen", f"Gabor-Granger: Kaufabsicht bei {shown} (erschlossen)"))
        return cols

    def export_values(self, item: Any, answer: Any) -> dict[str, Any]:
        n, kind = len(self.prices(item)), self.answer_kind(item)
        asked = gga.positions(answer, n, kind)
        inferred = gga.infer(n, asked, kind) if asked else {}
        out: dict[str, Any] = {}
        for i in range(n):
            out[f"{item.code}_p{i + 1}"] = asked.get(i)
            out[f"{item.code}_p{i + 1}_erschlossen"] = inferred.get(i)
        return out

    def codebook_info(self, item: Any, column: str, lang: str | None,
                      ui: str | None = None) -> tuple[str, str, list[str]] | None:
        if not column.startswith(f"{item.code}_p"):
            return None
        labels = self.labels(item, lang)
        values = "; ".join(f"{code} = {label}" for code, label in sorted(labels.items()))
        notes = [in_lang(ui, "Gabor-Granger (Gabor & Granger, 1966); adaptiv: erst der mittlere Preis, nach Kauf "
                             "höher, sonst niedriger", "Gabor-Granger (Gabor & Granger, 1966); adaptive: the middle "
                             "price first, higher after buying, lower otherwise")]
        if column.endswith("_erschlossen"):
            notes.append(in_lang(ui, "nicht gefragt, erschlossen: wer zu einem Preis kauft, kauft auch zu jedem "
                                     "niedrigeren, wer ablehnt, lehnt auch jeden höheren ab; leer, wenn gefragt",
                                 "not asked, inferred: who buys at a price also buys at every lower one, who refuses "
                                 "also refuses every higher one; empty where asked"))
        if self.answer_kind(item) == "scale":
            notes.append(in_lang(ui, "„Kauf“ in der Abfolge: Codes 4 und 5; Auswertung mit ",
                                 "“buy” in the sequence: codes 4 and 5; analysed with ")
                         + " / ".join(f"{x:g} %" for x in self.weights(item)))
            return "Kaufwahrscheinlichkeit", values, notes
        return "Auswahl", values, notes
