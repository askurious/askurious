"""A Qualtrics questionnaire (.qsf) as a survey file of Askurious.

The .qsf file is JSON: "SurveyEntry" (name, language) and "SurveyElements", a list of elements told apart by
"Element": "BL" the blocks with their questions and page breaks, "FL" the survey flow, "SQ" one question each
(QuestionType, Selector, Choices, Answers, DataExportTag, Validation, Randomization, DisplayLogic and its texts in
other languages under "Language"), "SO" the options. Blocks become blocks, questions elements (one handler per
question type, `HANDLERS`), display logic on questions "Nur zeigen, wenn …", the block randomizer a randomisation,
branches conditions of the flow and an end inside a branch an end (screen-out). Embedded data, web services, quotas
and the other elements of the flow are named in the preview and not carried over.
"""
import json
import re
from collections.abc import Callable, Collection
from typing import Any

from app.lang import de_en
from app.survey_import import elements, langs, richtext
from app.survey_import.builder import Builder, Translated, Unreadable, Var
from app.survey_import.conditions import ALWAYS, Cond, Leaf, Unsupported, combine
from app.survey_import.elements import Labels, Option

SOURCE = ".qsf"  # the file kind as the preview and the comments name it (no program names in the interface)
MAX_STRUCTURE = 3_000_000  # commas, brackets and braces of the file, as transfer.MAX_STRUCTURE
MAX_QUESTIONS = 3000
MAX_DEPTH = 12
_PIPING = re.compile(r"\$\{[a-z]+://[^}]*\}")
OPERATORS = {"EqualTo": "eq", "NotEqualTo": "ne", "GreaterThan": "gt", "LessThan": "lt", "GreaterThanOrEqual": "ge",
             "LessThanOrEqual": "le", "Empty": "empty", "NotEmpty": "answered", "Contains": "contains"}
SINGLE = ("SAVR", "SAHR", "SACOL", "DL", "SB", "NPS")
SKIPPED = ("Timing", "Meta", "Captcha")


def detect(head: bytes) -> bool:
    return b'"SurveyEntry"' in head and b'"SurveyElements"' in head


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _str(value: Any) -> str:
    return value if isinstance(value, str) else str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def _keyed(value: Any) -> dict[str, Any]:
    """Choices and answers: a dict by key, or a list (then keyed 1, 2, ...)."""
    if isinstance(value, list):
        return {str(n): v for n, v in enumerate(value, 1) if isinstance(v, dict)}
    return {str(k): v for k, v in _dict(value).items() if isinstance(v, dict)}


def _order(keys: Any, found: dict[str, Any]) -> list[str]:
    order = [str(k) for k in keys if str(k) in found] if isinstance(keys, list) else []
    return order + [k for k in found if k not in order]


class _Survey:
    def __init__(self, data: dict[str, Any], known: Collection[str]) -> None:
        self.entry = _dict(data.get("SurveyEntry"))
        found = [e for e in data.get("SurveyElements", []) if isinstance(e, dict)] if isinstance(data.get("SurveyElements"), list) else []
        self.questions = {_str(e.get("PrimaryAttribute")): _dict(e.get("Payload")) for e in found if e.get("Element") == "SQ"}
        if len(self.questions) > MAX_QUESTIONS:
            raise Unreadable(de_en("Die Datei enthält mehr als {n} Fragen.", "The file holds more than {n} questions.", n=MAX_QUESTIONS))
        blocks: Any = next((e.get("Payload") for e in found if e.get("Element") == "BL"), {})
        listed = blocks.values() if isinstance(blocks, dict) else blocks if isinstance(blocks, list) else []
        self.blocks = {_str(b.get("ID")): b for b in listed if isinstance(b, dict) and b.get("Type") != "Trash"}
        self.flow = _dict(next((e.get("Payload") for e in found if e.get("Element") == "FL"), {}))
        self.options = _dict(next((e.get("Payload") for e in found if e.get("Element") == "SO"), {}))
        notes: list[str] = []
        base = _str(self.entry.get("SurveyLanguage")) or "EN"
        codes = [base] + list(_dict(self.options.get("AvailableLanguages"))) + \
            [k for q in self.questions.values() for k in _dict(q.get("Language"))]
        self.lang = langs.mapping(codes, known, notes)
        self.base = next(iter(self.lang))
        self.b = Builder(SOURCE, list(self.lang.values()), self.lang[self.base])
        self.b.adapted.extend(notes)
        self.images: list[str] = []
        self.piped = False
        self.placed: set[str] = set()

    # --- texts ---------------------------------------------------------------------------------------------------

    def labels(self, base: Any, translated: dict[str, Any] | None = None) -> Labels:
        """A text in the base language and its translations ({LANG: text})."""
        out = {}
        for code, value in [(self.base, base)] + list((translated or {}).items()):
            text = _str(value)
            if code in self.lang and text and self.lang[code] not in out:
                converted, images = richtext.from_html(text)
                self.images += images
                self.piped = self.piped or bool(_PIPING.search(text))
                out[self.lang[code]] = converted
        return out

    def question_text(self, q: dict[str, Any]) -> Labels:
        return self.labels(q.get("QuestionText"), {k: _dict(v).get("QuestionText") for k, v in _dict(q.get("Language")).items()})

    def rows(self, q: dict[str, Any], name: str) -> list[tuple[str, Labels, dict[str, Any]]]:
        """[(key, texts, the entry)] of "Choices" or "Answers", in their order."""
        found = _keyed(q.get(name))
        order = _order(q.get("ChoiceOrder" if name == "Choices" else "AnswerOrder"), found)
        out = []
        for key in order:
            translated = {k: _dict(_keyed(_dict(v).get(name)).get(key)).get("Display") for k, v in _dict(q.get("Language")).items()}
            out.append((key, self.labels(found[key].get("Display"), translated), found[key]))
        return out

    @staticmethod
    def code_of(q: dict[str, Any], key: str) -> str:
        recode = _dict(q.get("RecodeValues")).get(key)
        return _str(recode) or key

    @staticmethod
    def mode(q: dict[str, Any]) -> str:
        force = _dict(_dict(q.get("Validation")).get("Settings")).get("ForceResponse")
        return {"ON": "required", "RequestResponse": "nudge"}.get(_str(force), "optional")

    # --- display logic -------------------------------------------------------------------------------------------

    def leaf(self, expression: dict[str, Any]) -> Cond:
        if expression.get("LogicType") != "Question":
            raise Unsupported(_str(expression.get("LogicType")))
        parts = _str(expression.get("LeftOperand") or expression.get("ChoiceLocator")).split("/")
        if len(parts) < 4 or parts[0] != "q:":
            raise Unsupported("locator")
        qid, what = parts[2], parts[3]
        operator = _str(expression.get("Operator"))
        q = self.questions.get(qid, {})
        if what == "SelectableChoice" and len(parts) == 5 and operator in ("Selected", "NotSelected"):
            op = "eq" if operator == "Selected" else "ne"
            if q.get("QuestionType") == "MC" and _str(q.get("Selector")) not in SINGLE:
                return Leaf(f"{qid}#{parts[4]}", op, "1")
            return Leaf(qid, op, parts[4])
        if what in ("ChoiceTextEntryValue", "ChoiceNumericEntryValue") and len(parts) == 4 and operator in OPERATORS:
            return Leaf(qid, OPERATORS[operator], _str(expression.get("RightOperand")))
        raise Unsupported(operator)

    def condition(self, logic: Any) -> tuple[Cond, str]:
        """(the condition, its description) of a DisplayLogic or BranchLogic."""
        groups = [_dict(v) for k, v in sorted(_dict(logic).items(), key=lambda kv: _int(kv[0])) if isinstance(v, dict)]
        described: list[str] = []
        parts: list[tuple[str, dict[str, Any]]] = []
        for group in groups:
            expressions = [_dict(v) for k, v in sorted(group.items(), key=lambda kv: _int(kv[0])) if isinstance(v, dict)]
            for n, expression in enumerate(expressions):
                described.append(richtext.plain_line(_str(expression.get("Description")), 200))
                joint = _str(expression.get("Conjuction") or expression.get("Conjunction")) if n or parts else ""
                parts.append((joint, expression))
        text = " ".join(d for d in described if d) or "…"
        if not parts:
            return ALWAYS, text
        # "and" binds before "or": the parts between two "or" are one group of "and"
        alternatives: list[list[Cond]] = [[]]
        for joint, expression in parts:
            if joint == "Or":
                alternatives.append([])
            alternatives[-1].append(self.leaf(expression))
        return combine("any", [combine("all", a) for a in alternatives]), text

    # --- building ------------------------------------------------------------------------------------------------

    def build(self) -> Translated:
        b = self.b
        title = richtext.plain_line(_str(self.entry.get("SurveyName"))) or de_en("Eingelesener Fragebogen", "Questionnaire read in")
        b.settings["description"] = richtext.plain_line(_str(self.entry.get("SurveyDescription")), 2000)
        b.settings["allow_back"] = _str(self.options.get("BackButton")) == "true"
        b.settings["show_progress"] = _str(self.options.get("ProgressBarDisplay")) not in ("", "None")
        self.walk(self.flow.get("Flow"), b.flow, 0, inside=False)
        for bid, block in self.blocks.items():
            if bid not in self.placed and block.get("BlockElements"):
                b.adapted.append(de_en("Der Block „{name}“ steht in keinem Ablauf und wurde ans Ende gestellt.",
                                       "The block “{name}” is in no flow and was put at the end.",
                                       name=richtext.plain_line(_str(block.get("Description")), 100)))
                self.block(bid, b.flow)
        return b.finish(title)

    def walk(self, nodes: Any, target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        if depth > MAX_DEPTH:
            raise Unreadable(de_en("Der Ablauf der Datei ist zu tief verschachtelt.", "The flow of the file is nested too deeply."))
        listed = [n for n in nodes if isinstance(n, dict)] if isinstance(nodes, list) else []
        for n, node in enumerate(listed):
            kind = _str(node.get("Type"))
            handle = FLOW.get(kind)
            if handle is not None:
                handle(self, node, target, depth, inside or n < len(listed) - 1)
            else:
                self.b.adapted.append(de_en("Element „{kind}“ im Ablauf nicht übernommen.",
                                            "Element “{kind}” in the flow not carried over.", kind=kind[:40] or "?"))
                if isinstance(node.get("Flow"), list):
                    self.walk(node.get("Flow"), target, depth + 1, inside)

    def flow_block(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        bid = _str(node.get("ID"))
        if bid in self.blocks and bid not in self.placed:
            self.block(bid, target)

    def flow_group(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        self.walk(node.get("Flow"), target, depth + 1, inside)

    def flow_random(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        children: list[dict[str, Any]] = []
        self.walk(node.get("Flow"), children, depth + 1, True)
        k = _int(node.get("SubSet")) or len(children) or 1
        name = de_en("Randomisierung", "Randomisation")
        found = self.b.rand(f"rand{len(self.b.flow) + depth}", name, children, k=min(k, max(len(children), 1)),
                            shuffle=k > 1, flow=target)
        found["balanced"] = node.get("EvenPresentation") is not False

    def flow_branch(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        try:
            cond, text = self.condition(node.get("BranchLogic"))
        except Unsupported:
            cond, text = ALWAYS, ""
            self.b.adapted.append(de_en("Eine Verzweigung im Ablauf nennt etwas, das hier nicht geht (z. B. eingebettete "
                                        "Daten); ihre Blöcke stehen ohne Bedingung.", "A branch in the flow names something "
                                        "not possible here (e.g. embedded data); its blocks stand without a condition."))
        inner = self.b.branch(cond, [], text, flow=target)
        self.walk(node.get("Flow"), inner, depth + 1, True)

    def flow_end(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        if inside:
            self.b.end({}, flow=target)
            self.b.adapted.append(de_en("Ein Ende im Ablauf ist jetzt ein Ende mit dem Status Screen-out; bitte prüfen.",
                                        "An end in the flow is now an end with the status screen-out; please check."))

    def flow_skip(self, node: dict[str, Any], target: list[dict[str, Any]], depth: int, inside: bool) -> None:
        kind = _str(node.get("Type"))
        self.b.adapted.append(de_en("Element „{kind}“ im Ablauf nicht übernommen.", "Element “{kind}” in the flow not carried over.",
                                    kind=kind))
        if isinstance(node.get("Flow"), list):
            self.walk(node.get("Flow"), target, depth + 1, inside)

    def block(self, bid: str, target: list[dict[str, Any]]) -> None:
        self.placed.add(bid)
        found = self.blocks[bid]
        options = _dict(found.get("Options"))
        randomized = _str(options.get("RandomizeQuestions")) not in ("", "false")
        name = richtext.plain_line(_str(found.get("Description")), 300)
        block = self.b.block({self.b.default: name}, randomize=randomized, flow=target)
        if randomized and _str(options.get("RandomizeQuestions")) != "true":
            self.b.note(de_en("Zufällige Reihenfolge der Fragen ohne Teilmengen und Sonderregeln übernommen.",
                              "Random order of the questions carried over without subsets and special rules."), block=block)
        listed = found.get("BlockElements")
        entries: list[Any] = listed if isinstance(listed, list) else []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("Type") == "Page Break":
                self.b.page_break(block)
            elif entry.get("Type") == "Question" and _str(entry.get("QuestionID")) in self.questions:
                self.question(_str(entry.get("QuestionID")), block)

    def question(self, qid: str, block: dict[str, Any]) -> None:
        q = self.questions[qid]
        self.images, self.piped = [], False
        kind = _str(q.get("QuestionType"))
        if kind in SKIPPED:
            self.b.adapted.append(de_en("{code}: Typ „{kind}“ nicht übernommen (Askurious misst Zeiten und Geräte selbst).",
                                        "{code}: type “{kind}” not carried over (Askurious measures times and devices itself).",
                                        code=_str(q.get("DataExportTag")) or qid, kind=kind))
            return
        handler = HANDLERS.get(kind)
        item = handler(self, qid, q, block) if handler else \
            elements.stand_in(self.b, block, _str(q.get("DataExportTag")) or qid, self.question_text(q), kind or "?")
        if item is None:
            return
        self._notes(item, q)

    def _notes(self, item: dict[str, Any], q: dict[str, Any]) -> None:
        if self.images:
            self.b.note(de_en("Bilder nicht geladen, nur genannt: {names}.", "Images not loaded, only named: {names}.",
                              names=", ".join(self.images[:5])), item=item)
        if self.piped:
            self.b.note(de_en("Platzhalter im Text (${{q://…}}) bitte als Platzhalter von Askurious neu setzen.",
                              "Placeholders in the text (${{q://…}}) please set again as placeholders of Askurious."), item=item)
        if _str(_dict(q.get("Randomization")).get("Type")) not in ("", "None", "All"):
            self.b.note(de_en("Zufällige Reihenfolge der Optionen ohne Teilmengen übernommen.",
                              "Random order of the options carried over without subsets."), item=item)
        if q.get("DisplayLogic"):
            try:
                cond, text = self.condition(q.get("DisplayLogic"))
            except Unsupported:
                self.b.note(de_en("Anzeigelogik nicht übernommen (sie nennt etwas, das hier nicht geht), das Element wird "
                                  "allen gezeigt.", "Display logic not carried over (it names something not possible here), "
                                  "the element is shown to everyone."), item=item)
                return
            self.b.when(item, cond, text)

    # --- one handler per question type ---------------------------------------------------------------------------

    def choice(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        selector = _str(q.get("Selector"))
        single = selector in SINGLE
        options = [Option(self.code_of(q, key), labels, text=_str(entry.get("TextEntry")) == "true",
                          exclusive=entry.get("ExclusiveAnswer") in (True, "true"))
                   for key, labels, entry in self.rows(q, "Choices")]
        code = _str(q.get("DataExportTag")) or qid
        item, changed = elements.choice(self.b, block, "single_choice" if single else "multiple_choice", code,
                                        self.question_text(q), options, self.mode(q),
                                        randomize=_str(_dict(q.get("Randomization")).get("Type")) not in ("", "None"),
                                        display="dropdown" if selector in ("DL", "SB") else "",
                                        layout="horizontal" if selector in ("SAHR", "MAHR", "NPS") else "vertical")
        keys = {key: changed.get(self.code_of(q, key), self.code_of(q, key)) for key, _, _ in self.rows(q, "Choices")}
        if single:
            self.b.var(qid, Var(item["id"], codes=keys))
        else:
            for key, new in keys.items():
                self.b.var(f"{qid}#{key}", Var(item["id"], "option", new, checked=("1",)))
        return item

    def matrix(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any] | None:
        code = _str(q.get("DataExportTag")) or qid
        tags = _dict(q.get("ChoiceDataExportTags"))
        statements = [(_str(tags.get(key)) or key, labels) for key, labels, _ in self.rows(q, "Choices")]
        scale = [(self.code_of(q, key), labels) for key, labels, _ in self.rows(q, "Answers")]
        if _str(q.get("Selector")) == "Likert" and _str(q.get("SubSelector")) in ("SingleAnswer", "DL", ""):
            item = elements.likert(self.b, block, code, self.question_text(q), statements, scale, self.mode(q),
                                   randomize=_str(_dict(q.get("Randomization")).get("Type")) not in ("", "None"))
            if item is not None:
                return item
        head = elements.info(self.b, block, f"{code}_text", self.question_text(q))
        for statement, labels in statements:
            kind = "multiple_choice" if _str(q.get("SubSelector")) == "MultipleAnswer" else "single_choice"
            elements.choice(self.b, block, kind, f"{code}_{statement}", labels, [Option(c, t) for c, t in scale], self.mode(q))
        elements.adapted(self.b, head, f"Matrix ({_str(q.get('Selector'))})",
                         de_en("Text und eine Auswahl je Zeile", "a text and one choice per row"))
        return head

    def text(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        code = _str(q.get("DataExportTag")) or qid
        content = _str(_dict(_dict(q.get("Validation")).get("Settings")).get("ContentType"))
        validation = "decimal" if content == "ValidNumber" else "email" if content == "ValidEmail" else "none"
        if _str(q.get("Selector")) == "FORM":
            head = elements.info(self.b, block, f"{code}_text", self.question_text(q))
            for key, labels, _ in self.rows(q, "Choices"):
                one = elements.text(self.b, block, f"{code}_{key}", labels, self.mode(q), validation=validation)
                self.b.var(f"{qid}#{key}", Var(one["id"]))
            elements.adapted(self.b, head, "Text Entry (Form)", de_en("Text und ein Eingabefeld je Zeile", "a text and one field per row"))
            return head
        item = elements.text(self.b, block, code, self.question_text(q), self.mode(q),
                             multiline=_str(q.get("Selector")) in ("ML", "ESTB"), validation=validation)
        self.b.var(qid, Var(item["id"]))
        return item

    def display(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        return elements.info(self.b, block, _str(q.get("DataExportTag")) or qid, self.question_text(q))

    def slider(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        config = _dict(q.get("Configuration"))
        low, high = _number(config.get("CSSliderMin"), 0), _number(config.get("CSSliderMax"), 100)
        rows = [(key, labels) for key, labels, _ in self.rows(q, "Choices")]
        return elements.slider(self.b, block, _str(q.get("DataExportTag")) or qid, self.question_text(q), rows, low, high,
                               step=1, mode=self.mode(q))

    def ranking(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        options = [Option(self.code_of(q, key), labels) for key, labels, _ in self.rows(q, "Choices")]
        item, _ = elements.choice(self.b, block, "ranking", _str(q.get("DataExportTag")) or qid, self.question_text(q),
                                  options, self.mode(q), randomize=_str(_dict(q.get("Randomization")).get("Type")) == "All")
        return item

    def constant_sum(self, qid: str, q: dict[str, Any], block: dict[str, Any]) -> dict[str, Any]:
        options = [Option(self.code_of(q, key), labels) for key, labels, _ in self.rows(q, "Choices")]
        item, _ = elements.choice(self.b, block, "constant_sum", _str(q.get("DataExportTag")) or qid, self.question_text(q),
                                  options, self.mode(q))
        return item


def _int(value: Any) -> int:
    try:
        return int(str(value))
    except ValueError:
        return 0


def _number(value: Any, default: float) -> float:
    try:
        found = float(str(value))
    except ValueError:
        return default
    return found if abs(found) < 1e9 else default


HANDLERS: dict[str, Callable[[_Survey, str, dict[str, Any], dict[str, Any]], dict[str, Any] | None]] = {
    "MC": _Survey.choice, "Matrix": _Survey.matrix, "TE": _Survey.text, "DB": _Survey.display, "Slider": _Survey.slider,
    "RO": _Survey.ranking, "CS": _Survey.constant_sum,
}
FLOW: dict[str, Callable[[_Survey, dict[str, Any], list[dict[str, Any]], int, bool], None]] = {
    "Block": _Survey.flow_block, "Standard": _Survey.flow_block, "Group": _Survey.flow_group,
    "BlockRandomizer": _Survey.flow_random, "Randomizer": _Survey.flow_random, "Branch": _Survey.flow_branch,
    "EndSurvey": _Survey.flow_end, "EmbeddedData": _Survey.flow_skip, "WebService": _Survey.flow_skip,
    "Authenticator": _Survey.flow_skip, "Quota": _Survey.flow_skip, "TableOfContents": _Survey.flow_skip,
    "Reference": _Survey.flow_skip,
}


def translate(raw: bytes, known: Collection[str]) -> list[Translated]:
    if sum(raw.count(mark) for mark in (b",", b"[", b"{")) > MAX_STRUCTURE:
        raise Unreadable(de_en("Die Datei enthält mehr Einträge, als ein Fragebogen haben kann.",
                               "The file holds more entries than a questionnaire can have."))
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise Unreadable(de_en("Die Datei ist keine lesbare JSON-Datei.", "The file is not a readable JSON file.")) from None
    if not isinstance(data, dict) or not isinstance(data.get("SurveyEntry"), dict) or not isinstance(data.get("SurveyElements"), list):
        raise Unreadable(de_en("Die .qsf-Datei enthält keinen lesbaren Fragebogen.", "The .qsf file holds no readable questionnaire."))
    return [_Survey(data, known).build()]
