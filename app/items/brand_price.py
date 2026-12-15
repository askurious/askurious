"""Brand and price trade-off ("Marke und Preis im Wechsel"): the classic sequence of choices between brands whose
prices rise with every choice (app/brand_price_analysis.py has the rules and the analysis).

Settings: 2 to 10 brands or products (config "brands": [{"code": 1 …, "prices": [...] | None}], their names per
language in texts "brands"), one shared price ladder (config "ladder" = "shared", "prices") or one per brand ("own",
the brand's "prices"), 3 to 10 rising prices each, a currency or own unit as at the Van Westendorp element
(items/psm.py), an optional round limit ("rounds", 0: no limit beyond the ladders) and an optional answer "keine davon"
("none_option") that ends the sequence. Brand images: an image element (Bild) on the same page, as at the price
elements.

On the page every round shows the brands still in the game with their current prices. participant-brand-price.js
([data-bp]) runs the rounds without reloading the page and keeps the list of choices in the field i<id>_seq.
Without JavaScript every round is one sending of the page: the choice of the round (i<id>_pick) is added to the
list, the page comes back with the next round (an AnswerError with a neutral note) until the sequence has ended.
The server replays the list (brand_price_analysis.play) and keeps only its valid part.

  answer = {"c": [codes chosen in order, 0 = keine davon]}

Export: wide <code>_erste (first choice), <code>_m<j>_preis (highest price at which brand j was chosen), <code>_ende
(how the sequence ended), <code>_runden and <code>_folge (the codes chosen, for the analysis); long format one row
per round and offer shown (long_rows). Analysis at the question: results.brand_price_view."""
from typing import Any

from app import brand_price_analysis as bpa
from app import digits, units
from app.items import register
from app.items.base import (  # rules for survey files, see base.py
    MAX_NUMBER,
    AnswerError,
    FactSheet,  # what the type can do and is for (app/element_types.py)
    ItemType,
    fill,
    in_lang,
    r_flag,
    r_int,
    r_list,
    r_num,
    r_one,
    r_rows,
    read_cfg,
    whole,
)
from app.lang import Both, de_en
from app.ui_i18n import pick, tr

MAX_DECIMALS = 4
DEFAULT_PRICES = [2.49, 2.79, 2.99, 3.29, 3.49]
JEDIDI = ("Jedidi, K., & Jagpal, S. (2009). Willingness to pay: Measurement and managerial implications. In V. R. Rao "
          "(Ed.), Handbook of pricing research in marketing (pp. 37–60). Edward Elgar. "
          "https://doi.org/10.4337/9781848447448.00010")
BREIDERT = ("Breidert, C., Hahsler, M., & Reutterer, T. (2006). A review of methods for measuring willingness-to-pay. "
            "Innovative Marketing, 2(4), 8–32.")
ASK = {"de": "Welches dieser Angebote würden Sie kaufen?", "en": "Which of these offers would you buy?"}
NONE_LABEL = {"de": "Keines davon", "en": "None of these"}
DEFAULT_BRANDS = {"de": ["Marke A", "Marke B", "Marke C"], "en": ["Brand A", "Brand B", "Brand C"]}
ENDS = {"one": ("nur noch ein Angebot übrig", "only one offer left"),
        "limit": ("Rundengrenze erreicht", "round limit reached"),
        "none": ("„keines davon“ gewählt", "“none of these” chosen")}


_LADDER = r_list(bpa.MAX_STEPS, r_num(0, MAX_NUMBER), low=bpa.MIN_STEPS)


def _num(p: Any) -> float:
    v = float(p)
    return int(v) if v.is_integer() else v


@register
class BrandPrice(ItemType):
    key = "brand_price"
    # the brands, their ladders and the rules of the rounds say what a stored list of choices means
    read_keys = ("brands", "ladder", "prices", "rounds", "none_option", "currency")
    import_rules = {"currency": r_one("", *units.CURRENCIES), "decimals": r_int(0, MAX_DECIMALS),
                    "ladder": r_one("shared", "own"),
                    "prices": r_list(bpa.MAX_STEPS, r_num(0, MAX_NUMBER), low=bpa.MIN_STEPS),
                    "rounds": r_int(0, bpa.MAX_BRANDS * bpa.MAX_STEPS), "none_option": r_flag,
                    "brands": r_rows(bpa.MAX_BRANDS, low=bpa.MIN_BRANDS, unique="code", code=r_int(1, bpa.MAX_BRANDS),
                                     prices=lambda v: None if v is None else _LADDER(v))}
    ratio_scale = False
    label = Both("Marke und Preis im Wechsel", "Brand and price trade-off")
    short = Both("Markenwahl bei steigenden Preisen", "Brand choice at rising prices")
    description = Both("Alle Marken starten beim niedrigsten Preis; die gewählte Marke wird eine Stufe teurer, bis nur "
                       "noch eine übrig ist. Ergebnis: erste Wahl, Wahl je Preisstufe, Preisschwellen und Wechsel.",
                       "All brands start at their lowest price; the chosen brand gets one step dearer until only one "
                       "is left. Result: first choice, choice per price step, price thresholds and switching.")
    order = 40
    fact_sheet = FactSheet(
        "scales",
        keywords=["Marke", "Brand", "Preis", "Price", "Trade-off", "BPTO", "Preisschwelle", "Price threshold",
                  "Markenwechsel", "Brand switching", "Wettbewerb", "Competition"],
        can=[("2 bis 10 Marken mit je 3 bis 10 Preisstufen, gemeinsam oder je Marke.",
              "2 to 10 brands with 3 to 10 price steps each, shared or per brand."),
             ("Runden ohne Neuladen; die gewählte Marke wird teurer.",
              "Rounds without reloading; the chosen brand gets dearer."),
             ("Erste Wahl, Wahl je Preisstufe, Preisschwellen, Wechselmatrix, Langformat.",
              "First choice, choice per price step, price thresholds, switching matrix, long format.")],
        good_for=[("Wie Marken bei steigenden Preisen Käufe aneinander abgeben",
                   "How brands lose purchases to each other as prices rise")],
        not_for=[("Genaue Zahlungsbereitschaft (Preise steigen nur, das überschätzt die Preisempfindlichkeit)",
                  "Exact willingness to pay (prices only rise, which overstates price sensitivity)"),
                 ("Weitere Merkmale neben Marke und Preis (dann Conjoint mit markenspezifischem Preis)",
                  "Further attributes besides brand and price (then conjoint with a brand-specific price)")],
        designs=["cross", "choice"],
        examples=[("Drei Kaffeemarken zu je fünf Preisen von 4,49 € bis 6,49 €",
                   "Three coffee brands at five prices each from €4.49 to €6.49")],
    )
    currencies = units.CURRENCIES
    long_export = "brand_price"
    long_export_label = Both("Person × Runde × Angebot: Marke, Preisstufe, Preis, gewählt",
                             "Person × round × offer: brand, price step, price, chosen")
    long_export_note = ("- `brand_price_*_long.csv`: one row per round and offer shown (participant × round × brand "
                        "still in the game): round number, brand code (0 = none of these), price step (1 = lowest), "
                        "price, chosen (1/0).")

    def default_config(self) -> dict[str, Any]:
        return {"currency": "EUR", "decimals": 2, "ladder": "shared", "prices": list(DEFAULT_PRICES),
                "brands": [{"code": n, "prices": None} for n in (1, 2, 3)], "rounds": 0, "none_option": False}

    def default_texts(self, lang: str | None) -> dict[str, Any]:
        return {"question": "", "unit": "", "ask": pick(ASK, lang), "none_label": pick(NONE_LABEL, lang),
                "brands": list(pick(DEFAULT_BRANDS, lang))}

    def references(self, item: Any) -> list[str]:
        return [JEDIDI, BREIDERT]

    def source_groups(self, item: Any) -> list[tuple[str, list[str]]]:
        return [(de_en("Marke und Preis im Wechsel: Verfahren und seine Verzerrungen (steigende Preise, Lerneffekt)",
                       "Brand and price trade-off: the method and its biases (rising prices, learning)"),
                 [JEDIDI, BREIDERT])]

    # --- settings -------------------------------------------------------------------------------------------

    def brands(self, item: Any) -> list[dict[str, Any]]:
        return [b for b in read_cfg(item).get("brands") or [] if isinstance(b, dict)][:bpa.MAX_BRANDS]

    def own_ladders(self, item: Any) -> bool:
        return read_cfg(item).get("ladder") == "own"

    def shared_prices(self, item: Any) -> list[float]:
        return sorted(_num(p) for p in read_cfg(item).get("prices") or DEFAULT_PRICES)

    def ladders(self, item: Any) -> list[list[float]]:
        """The rising prices of every brand, in the order of the codes."""
        shared = self.shared_prices(item)
        if not self.own_ladders(item):
            return [list(shared) for _ in self.brands(item)]
        return [sorted(_num(p) for p in (b.get("prices") or shared)) for b in self.brands(item)]

    def limit(self, item: Any) -> int:
        return bpa.limit_of(self.ladders(item), int(read_cfg(item).get("rounds") or 0))

    def none_allowed(self, item: Any) -> bool:
        return bool(read_cfg(item).get("none_option"))

    def brand_labels(self, item: Any, lang: str | None) -> list[str]:
        own = item.text("brands", lang) or []
        return [(own[i] if i < len(own) and own[i] else f"{i + 1}") for i in range(len(self.brands(item)))]

    def none_label(self, item: Any, lang: str | None) -> str:
        return item.text("none_label", lang) or pick(NONE_LABEL, lang)

    def unit_label(self, item: Any, lang: str | None) -> str:
        cur = read_cfg(item).get("currency")
        if cur in units.CURRENCIES:
            return units.CURRENCIES[cur]
        return item.text("unit", lang) or ""

    def places(self, item: Any) -> int:
        if all(float(p).is_integer() for steps in self.ladders(item) for p in steps):
            return 0
        return min(max(int(read_cfg(item).get("decimals", 2) or 0), 0), MAX_DECIMALS)

    def amount(self, item: Any, value: float | None, lang: str | None) -> str:
        """A price as participants read it: German 2,49 €, English €2.49."""
        if value is None:
            return ""
        cur = read_cfg(item).get("currency")
        if cur in units.CURRENCIES:
            return units.fmt(value, "currency", cur, "", lang, self.places(item))
        return units.fmt(value, "number", "EUR", item.text("unit", lang) or "", lang, self.places(item))

    # --- editor ---------------------------------------------------------------------------------------------

    def update_from_form(self, item: Any, form: Any, lang: str, structural: bool) -> None:
        texts = dict(item.texts or {})
        lt = dict(texts.get(lang, {}))
        lt.update(question=form.get("question", "").strip(), unit=form.get("unit", "").strip()[:30])
        for key, size in (("ask", 500), ("none_label", 80)):
            if key in form:
                lt[key] = form.get(key, "").strip()[:size]
        c = dict(item.config or {})
        names = [v.strip()[:120] for v in form.getlist("brand")] if "brand" in form else None
        if structural:
            self._structure_from_form(c, form, names)
        if names is not None:  # the names of the brands kept (an empty row is no brand)
            kept = [n for n in names if n] if structural else names[:len(c.get("brands") or [])]
            lt["brands"] = kept
        texts[lang] = lt
        item.texts = texts
        item.config = c

    @staticmethod
    def _ladder(raw: list[str], old: list[Any]) -> list[float]:
        read = [units.read_entry(v, known=old) for v in raw]
        prices = sorted({float(p) for p in read if p is not None and 0 <= p <= MAX_NUMBER})
        return [_num(p) for p in prices][:bpa.MAX_STEPS]

    def _structure_from_form(self, c: dict[str, Any], form: Any, names: list[str] | None) -> None:
        currency = form.get("currency", "EUR")
        c["currency"] = currency if currency in units.CURRENCIES else ""  # "" = own unit text
        d = whole(form.get("decimals", "").strip())
        c["decimals"] = min(d, MAX_DECIMALS) if d is not None else 2
        c["ladder"] = "own" if form.get("ladder") == "own" else "shared"
        rounds = whole(form.get("rounds", "").strip())
        c["rounds"] = min(max(rounds, 0), bpa.MAX_BRANDS * bpa.MAX_STEPS) if rounds is not None else 0
        c["none_option"] = form.get("none_option") == "1"
        if "price" in form:
            c["prices"] = self._ladder(form.getlist("price"), list(c.get("prices") or []))
        if names is not None:
            own = form.getlist("brand_prices")
            brands: list[dict[str, Any]] = []
            for i, name in enumerate(names):
                if not name:
                    continue
                raw = own[i] if i < len(own) else ""
                ladder = self._ladder([p for p in raw.replace(";", " ").split()], []) if raw.strip() else None
                brands.append({"code": len(brands) + 1, "prices": ladder})
            c["brands"] = brands[:bpa.MAX_BRANDS]

    def validate(self, item: Any) -> list[str]:
        problems = []
        n = len(self.brands(item))
        if not bpa.MIN_BRANDS <= n <= bpa.MAX_BRANDS:
            problems.append(de_en("{min} bis {max} Marken nötig, jetzt {n}", "{min} to {max} brands needed, now {n}",
                                  min=bpa.MIN_BRANDS, max=bpa.MAX_BRANDS, n=n))
        for name, ladder in zip(self.brand_labels(item, None), self.ladders(item), strict=False):
            if not bpa.MIN_STEPS <= len(ladder) <= bpa.MAX_STEPS:
                problems.append(de_en("„{name}“: {min} bis {max} verschiedene Preise nötig, jetzt {n}",
                                      "“{name}”: {min} to {max} different prices needed, now {n}", name=name,
                                      min=bpa.MIN_STEPS, max=bpa.MAX_STEPS, n=len(ladder)))
        return problems

    # --- participant side ---------------------------------------------------------------------------------

    def client_config(self, item: Any, lang: str | None) -> dict[str, Any]:
        """What participant-brand-price.js needs: per brand its name and prices as shown, the limit, none."""
        labels = self.brand_labels(item, lang)
        return {"brands": [{"code": b["code"], "label": labels[i],
                            "prices": [self.amount(item, p, lang) for p in self.ladders(item)[i]]}
                           for i, b in enumerate(self.brands(item))],
                "limit": self.limit(item), "none": self.none_allowed(item), "noneLabel": self.none_label(item, lang)}

    def game(self, item: Any, answer: Any) -> dict[str, Any]:
        """The rounds of a stored or shown answer."""
        choices = bpa.parse_sequence(answer.get("c")) if isinstance(answer, dict) else []
        return bpa.play(self.ladders(item), choices, self.limit(item), self.none_allowed(item))

    def round_view(self, item: Any, answer: Any, lang: str | None, variables: Any = None) -> dict[str, Any]:
        """The next round as the page shows it: the offers [(code, name, price)], its number, done or not."""
        g = self.game(item, answer)
        labels, ladders = self.brand_labels(item, lang), self.ladders(item)
        offers = [(b, labels[b - 1], self.amount(item, ladders[b - 1][g["steps"][b - 1]], lang)) for b in g["active"]]
        ask = fill(item.text("ask", lang) or pick(ASK, lang), variables)
        return {"seq": bpa.sequence_text(g["choices"]), "round": len(g["rounds"]) + 1, "done": g["end"] is not None,
                "offers": offers, "ask": ask, "none": self.none_allowed(item), "none_label": self.none_label(item, lang)}

    def _sequence(self, item: Any, form: Any) -> list[int]:
        seq = bpa.parse_sequence(form.get(f"i{item.id}_seq", ""))
        pick_ = (form.get(f"i{item.id}_pick") or "").strip()
        if (code := digits.whole(pick_, most=3)) is not None:
            seq.append(code)
        return seq

    def parse_answer(self, item: Any, form: Any, lang: str | None = "de", meta: Any = None) -> dict[str, Any] | None:
        picked = (form.get(f"i{item.id}_pick") or "").strip().isdigit()  # only whether something was picked
        g = bpa.play(self.ladders(item), self._sequence(item, form), self.limit(item), self.none_allowed(item))
        if g["end"] is None and (picked or item.required):
            # without JavaScript one round per sending: the page comes back with the next round
            raise AnswerError(tr(lang, "Nächste Runde: Bitte wählen Sie wieder eines der Angebote.",
                                 "Next round: please choose one of the offers again."))
        return {"c": g["choices"]} if g["choices"] else None

    def display_value(self, item: Any, form: Any, meta: Any = None) -> dict[str, Any]:
        g = bpa.play(self.ladders(item), self._sequence(item, form), self.limit(item), self.none_allowed(item))
        return {"c": g["choices"]}

    def is_missing(self, item: Any, answer: Any) -> bool:
        return self.game(item, answer)["end"] is None

    def dummy_fields(self, item: Any, rng: Any, meta: Any, answers: Any = None) -> dict[str, str]:
        """A person with a liking per brand and a price limit, choosing the best offer within the limit."""
        ladders, n = self.ladders(item), len(self.brands(item))
        like = [rng.uniform(0, 1) for _ in range(n)]
        budget = rng.uniform(min(s[0] for s in ladders), max(s[-1] for s in ladders) * 1.1)
        choices: list[int] = []
        while True:
            g = bpa.play(ladders, choices, self.limit(item), self.none_allowed(item))
            if g["end"] is not None:
                break
            offers = [(like[b - 1] - ladders[b - 1][g["steps"][b - 1]] / (budget or 1), b) for b in g["active"]
                      if ladders[b - 1][g["steps"][b - 1]] <= budget]
            if not offers:
                choices.append(bpa.NONE if self.none_allowed(item) else min(
                    g["active"], key=lambda b: ladders[b - 1][g["steps"][b - 1]]))
            else:
                choices.append(max(offers)[1])
        return {f"i{item.id}_seq": bpa.sequence_text(choices)}

    def seconds(self, item: Any, read: float) -> float:
        rounds = min(self.limit(item), 2 * len(self.brands(item)) + 2)  # most sequences end well before the limit
        return read + 4 * rounds

    def questionnaire_lines(self, item: Any, lang: str | None) -> list[str]:
        names = self.brand_labels(item, lang)
        parts = "; ".join(f"{name}: " + ", ".join(self.amount(item, p, lang) for p in ladder)
                          for name, ladder in zip(names, self.ladders(item), strict=False))
        return [tr(lang, "[Wahl zwischen Marken, die gewählte wird eine Preisstufe teurer: {parts}]",
                   "[Choice between brands, the chosen one gets one price step dearer: {parts}]", parts=parts)]

    def analyse(self, item: Any, table: Any, passes: Any = (), weights: Any = None) -> dict[str, Any]:
        """First choice, choice per step, thresholds and switching from the export rows (brand_price_analysis)."""
        found = bpa.cases(table, item.code, passes, weights)
        return bpa.analyse(found, self.ladders(item), self.limit(item), self.none_allowed(item),
                           weighted=weights is not None)

    def curves_chart(self, item: Any, result: dict[str, Any]) -> dict[str, Any]:
        steps = max((len(s) for s in self.ladders(item)), default=0)
        series = [(b["code"], [r["share"] for r in b["curve"]]) for b in result.get("brands") or []]
        return bpa.curves_chart(series, steps)

    # --- export -------------------------------------------------------------------------------------------

    levels = ("nominal",)

    def _codes_labels(self, item: Any, lang: str | None) -> dict[str, str]:
        labels = {str(i + 1): name for i, name in enumerate(self.brand_labels(item, lang))}
        if self.none_allowed(item):
            labels[str(bpa.NONE)] = self.none_label(item, lang)
        return labels

    def column_level(self, item: Any, column: str) -> str:
        return "metric" if column.endswith("_preis") or column.endswith("_runden") else "nominal"

    def result_column(self, item: Any, column: str) -> tuple[str | None, str, dict[str, str] | None]:
        lang = item.survey.default_language
        if column.endswith("_erste"):
            return "categorical", "", self._codes_labels(item, lang)
        if column.endswith("_ende"):
            return "categorical", "", {str(bpa.END_CODES[e]): in_lang(lang, *ENDS[e]) for e in bpa.ENDS}
        if column.endswith("_preis"):
            return "auto", self.unit_label(item, lang), None
        return None, "", None  # rounds and the list of choices: read by the analysis, not counted

    def export_columns(self, item: Any) -> list[tuple[str, str]]:
        code = item.code
        cols = [(f"{code}_erste", "Marke und Preis: erste Wahl")]
        for i, name in enumerate(self.brand_labels(item, item.survey.default_language), start=1):
            cols.append((f"{code}_m{i}_preis", f"Marke und Preis: höchster gewählter Preis von {name}"))
        cols += [(f"{code}_ende", "Marke und Preis: Ende der Runden"), (f"{code}_runden", "Marke und Preis: Runden"),
                 (f"{code}_folge", "Marke und Preis: gewählte Codes der Reihe nach")]
        return cols

    def export_values(self, item: Any, answer: Any) -> dict[str, Any]:
        g = self.game(item, answer)
        code, ladders = item.code, self.ladders(item)
        out: dict[str, Any] = {f"{code}_erste": g["choices"][0] if g["choices"] else None}
        for i, last in enumerate(g["last"], start=1):
            out[f"{code}_m{i}_preis"] = ladders[i - 1][last] if last is not None else None
        out[f"{code}_ende"] = bpa.END_CODES.get(g["end"]) if g["end"] else None
        out[f"{code}_runden"] = len(g["rounds"]) or None
        out[f"{code}_folge"] = bpa.sequence_text(g["choices"]) or None
        return out

    def codebook_info(self, item: Any, column: str, lang: str | None,
                      ui: str | None = None) -> tuple[str, str, list[str]] | None:
        code = item.code
        if not column.startswith(f"{code}_"):
            return None
        method = in_lang(ui, "alle Marken starten beim niedrigsten Preis, die gewählte wird eine Stufe teurer",
                         "all brands start at their lowest price, the chosen one gets one step dearer")
        labels = self._codes_labels(item, lang)
        brands = "; ".join(f"{k} = {v}" for k, v in labels.items())
        if column == f"{code}_erste":
            return "Auswahl", brands, [method]
        if column == f"{code}_ende":
            values = "; ".join(f"{bpa.END_CODES[e]} = {in_lang(lang, *ENDS[e])}" for e in bpa.ENDS)
            return "Auswahl", values, [method]
        if column.endswith("_preis"):
            return "Zahl", self.unit_label(item, lang), [method, in_lang(
                ui, "leer: die Marke wurde nie gewählt", "empty: the brand was never chosen")]
        if column == f"{code}_folge":
            return "Reihenfolge", brands, [method, in_lang(ui, "Codes durch Kommas getrennt, in der Reihenfolge der Runden",
                                                    "codes separated by commas, in the order of the rounds")]
        return "Zahl", "", [method]

    def long_columns(self, item: Any) -> list[str]:
        return ["round", "brand", "step", "price", "chosen"]

    def long_rows(self, item: Any, response: Any) -> Any:
        answer = (response.answers or {}).get(str(item.id))
        if not isinstance(answer, dict):
            return
        ladders = self.ladders(item)
        for n, r in enumerate(self.game(item, answer)["rounds"], start=1):
            for b, step in r["offers"]:
                yield [n, b, step + 1, ladders[b - 1][step], int(r["choice"] == b)]
            if self.none_allowed(item):
                yield [n, bpa.NONE, "", "", int(r["choice"] == bpa.NONE)]
