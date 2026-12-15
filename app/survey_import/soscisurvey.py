"""A SoSci Survey project (XML export of "Projekt-Einstellungen › Import/Export") as survey files of Askurious.

The XML has a root <surveyProject> (or <surveyContent> for a part of a project) with the catalogue of questions in
<section> (rubrics: <title>, the id in <attributes.specific>) and <question> (<class>, <title>, <explanation>,
<lead>, <labels>, <residualOptions>, <item> each with <text>), the text elements <textelement> (<label>,
<content>) and one <questionnaire> per questionnaire, whose pages stand as XML of their own in its attribute
"content": <page ident> with <question id="A101"/>, <text id="label"/>, <php> and <html>. Each questionnaire becomes a
survey of its own. IDs become variable names as SoSci Survey forms them: rubric and question number, "A101", an item
"A101_01". The PHP on a page is read by app/survey_import/sosci_php.py: elements shown under a condition get it as
"Nur zeigen, wenn …", jumps forward make the pages they skip a block with a condition in the flow, the cases of a
random generator a randomisation, a shuffled page order a randomisation that shows all pages in random order; any
other code becomes a comment on its page. A project without a questionnaire is read one rubric per block.
"""
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from app.lang import de_en
from app.survey_import import elements, langs, richtext, safe_xml, sosci_php
from app.survey_import.builder import Builder, Translated, Unreadable, Var
from app.survey_import.conditions import ALWAYS, Cond, Unsupported, combine, negate
from app.survey_import.elements import Labels, Option
from app.survey_import.sosci_php import Step

SOURCE = ".xml"  # the file kind as the preview and the comments name it (no program names in the interface)
MAX_QUESTIONS = 3000
MAX_QUESTIONNAIRES = 20
_PLACEHOLDER = re.compile(r"%[A-Za-z_][A-Za-z0-9_]*%")
_NAMED = re.compile(r"""\b(question|text)\s*\(\s*['"]([A-Za-z0-9_]{1,40})['"]""", re.I)
SKIPPED = ("internal", "client", "random", "comment", "timer")


def detect(head: bytes) -> bool:
    return b"<surveyProject" in head or b"<surveyContent" in head


def _attrs(node: Any) -> dict[str, str]:
    found = node.find("attributes.specific") if node is not None else None
    return {a.get("id", ""): (a.text or "").strip() for a in found.findall("attr")} if found is not None else {}


def _text(node: Any, name: str) -> str:
    found = node.find(name)
    return (found.text or "").strip() if found is not None else ""


@dataclass
class Question:
    ident: str
    cls: str
    node: Any
    attrs: dict[str, str]
    items: list[tuple[str, str, Any]] = field(default_factory=list)  # (item id "01", text, node)

    def mode(self) -> str:
        return {"yes": "required", "probe": "nudge"}.get(self.attrs.get("restrictions.answered", ""), "optional")


@dataclass
class Page:
    ident: str
    info: str
    steps: list[Step]
    html: bool = False
    cond: Cond = ALWAYS
    cond_text: str = ""
    shuffled: int = 0  # pages of one shuffled order share a number


class _Project:
    def __init__(self, root: Any, known: Collection[str]) -> None:
        self.root, self.known = root, known
        self.project_title = richtext.plain_line(_text(root, "title"))
        code = _attrs(root).get("language") or _text(root, "language") or "ger"
        self.notes: list[str] = []
        self.lang = langs.mapping([code], known, self.notes)
        self.default = next(iter(self.lang.values()))
        self.questions: dict[str, Question] = {}
        self.order: list[tuple[str, Labels, list[str]]] = []  # rubrics: (id, title, question ids)
        self.texts = {_text(t, "label"): _text(t, "content") for t in root.iter("textelement") if _text(t, "label")}
        self._catalogue()

    def _catalogue(self) -> None:
        for s, section in enumerate(self.root.iter("section"), 1):
            sid = _attrs(section).get("id") or f"R{s}"
            idents = []
            for n, node in enumerate(section.findall("question"), 1):
                attrs = _attrs(node)
                ident = f"{sid}{int(attrs['id']):02d}" if _digits(attrs.get("id", "")) else f"{sid}{n:02d}"
                items = []
                for m, item in enumerate(node.findall("item"), 1):
                    iid = _attrs(item).get("id", "")
                    items.append((f"{int(iid):02d}" if _digits(iid) else f"{m:02d}", _text(item, "text"), item))
                self.questions[ident] = Question(ident, _text(node, "class"), node, attrs, items)
                idents.append(ident)
                if len(self.questions) > MAX_QUESTIONS:
                    raise Unreadable(de_en("Die Datei enthält mehr als {n} Fragen.", "The file holds more than {n} questions.",
                                           n=MAX_QUESTIONS))
            self.order.append((sid, self.labels(_text(section, "title")), idents))

    def labels(self, text: str) -> Labels:
        converted, _ = richtext.from_sosci(text)
        return {self.default: converted} if converted else {}

    def translate(self) -> list[Translated]:
        questionnaires = self.root.findall("questionnaire")[:MAX_QUESTIONNAIRES]
        if len(self.root.findall("questionnaire")) > MAX_QUESTIONNAIRES:
            self.notes.append(de_en("Nur die ersten {n} Fragebögen wurden übernommen.", "Only the first {n} questionnaires "
                                    "were carried over.", n=MAX_QUESTIONNAIRES))
        if not questionnaires:
            return [_Survey(self, None).build()]
        built = [_Survey(self, q).build(many=len(questionnaires) > 1) for q in questionnaires]
        kept = [t for t in built if t.data["blocks"]]  # a questionnaire that only sends on to others has no elements
        return kept or built[:1]


class _Survey:
    """One questionnaire of the project as one survey."""

    def __init__(self, project: _Project, questionnaire: Any) -> None:
        self.p, self.q = project, questionnaire
        self.b = Builder(SOURCE, [project.default], project.default)
        self.b.adapted.extend(project.notes)
        self.used_random: set[str] = set()
        self.placed: set[str] = set()

    # --- the pages ---------------------------------------------------------------------------------------------------

    def pages(self) -> list[Page]:
        content = _attrs(self.q).get("content", "").strip()
        if not content:
            return []
        if "<questionnaire" not in content[:500]:  # the pages without their root
            content = f"<questionnaire>{content}</questionnaire>"
        inner = safe_xml.parse(content)
        out = []
        for page in inner.iter("page"):
            steps: list[Step] = []
            html = False
            for child in page:
                if child.tag in ("question", "text") and child.get("id"):
                    steps.append(Step(child.tag, child.get("id", "")))
                elif child.tag == "php":
                    steps.extend(sosci_php.read("".join(child.itertext())))
                elif child.tag == "html":
                    html = True
            out.append(Page(page.get("ident", "") or page.get("intID", ""), richtext.plain_line(_text(page, "info"), 100),
                            steps, html))
        return out

    def conditions(self, pages: list[Page]) -> None:
        """Jumps forward: the pages a jump skips are shown only if its condition does not hold."""
        index = {p.ident: n for n, p in enumerate(pages) if p.ident}
        shuffled = 0
        for n, page in enumerate(pages):
            for step in page.steps:
                if step.kind == "order":
                    shuffled += 1
                    for name in step.pages:
                        if name in index:
                            pages[index[name]].shuffled = shuffled
                if step.kind != "jump":
                    continue
                target = index.get(step.name, len(pages) if step.name.lower() == "end" else None)
                if target is None or target <= n:
                    self.b.adapted.append(de_en("Seite „{page}“: Sprung zu „{to}“ nicht übernommen (nur Sprünge nach vorn).",
                                                "Page “{page}”: jump to “{to}” not carried over (only forward jumps).",
                                                page=page.ident, to=step.name))
                    continue
                skip = negate(step.cond) if step.cond is not None else None
                for between in pages[n + 1:target]:
                    if skip is None:
                        between.cond_text = "never"
                        continue
                    between.cond = combine("all", [between.cond, skip])
                    between.cond_text = " und ".join(t for t in (between.cond_text, f"nicht ({step.cond_text})") if t)

    # --- building ----------------------------------------------------------------------------------------------------

    def build(self, many: bool = False) -> Translated:
        b, title = self.b, self.p.project_title or de_en("Eingelesener Fragebogen", "Questionnaire read in")
        if self.q is not None:
            own = richtext.plain_line(_text(self.q, "title"))
            title = f"{title} – {own}" if many and own else title
            goodbye = self.p.labels(_attrs(self.q).get("goodbye", ""))
            if goodbye:
                b.settings["end_texts"] = {lang: {"thanks": t[:3000]} for lang, t in goodbye.items()}
            pages = self.pages()
            self.conditions(pages)
            self.questionnaire(pages)
        else:
            for _, titles, idents in self.p.order:
                block = b.block({k: richtext.plain_line(v) for k, v in titles.items()}, show_title=True)
                for ident in idents:
                    self.element(ident, block)
        description = richtext.plain_line(_text(self.p.root, "description"), 2000)
        if description:
            b.settings["description"] = description
        return b.finish(title)

    def questionnaire(self, pages: list[Page]) -> None:
        segment: list[Page] = []
        for page in pages:
            if segment and (page.cond != segment[0].cond or page.shuffled or segment[0].shuffled):
                self.segment(segment)
                segment = []
            segment.append(page)
        if segment:
            self.segment(segment)

    def segment(self, pages: list[Page]) -> None:
        """Pages with the same condition: one block in the flow (inside a condition, if they have one)."""
        first = pages[0]
        if first.cond_text == "never":
            self.b.adapted.append(de_en("Seite „{page}“ wird laut Datei immer übersprungen; sie steht ohne Bedingung.",
                                        "Page “{page}” is always skipped according to the file; it stands without a condition.",
                                        page=first.ident))
        target = self.b.branch(first.cond, [], first.cond_text) if first.cond != ALWAYS else self.b.flow
        if first.shuffled:
            target = self._shuffled(first.shuffled, target)
        block = self.b.block({self.p.default: first.info or first.ident}, flow=target)
        for page in pages:
            self.b.page_break(block)
            block = self.page(page, block, target)

    def _shuffled(self, number: int, target: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The randomisation of a shuffled page order: the first of its pages makes it, the others go into it."""
        found = getattr(self, "_orders", {})
        if number not in found:
            node = self.b.rand("order", de_en("Zufällige Seitenreihenfolge", "Random page order"), [], k=1, shuffle=True,
                               flow=target)
            found[number] = node
            self._orders = found
        node = found[number]
        node["k"] = len(node["children"]) + 1
        return node["children"]

    def page(self, page: Page, block: dict[str, Any], target: list[dict[str, Any]]) -> dict[str, Any]:
        """The steps of one page in `block`; returns the block the next page goes on (a random generator ends it)."""
        if page.html:
            self.b.note(de_en("Die Seite enthält eigenes HTML/JavaScript; es wurde nicht übernommen.",
                              "The page holds HTML/JavaScript of its own; it was not carried over."), block=block)
        for step in page.steps:
            handle = STEPS.get(step.kind)
            if handle is not None:
                block = handle(self, step, block, target)
        return block

    def step_element(self, step: Step, block: dict[str, Any], target: list[dict[str, Any]]) -> dict[str, Any]:
        item = self.element(step.name, block) if step.kind == "question" else self.text_element(step.name, block)
        if item is not None and step.cond is not None:
            self.b.when(item, step.cond, step.cond_text)
        return block

    def step_rest(self, step: Step, block: dict[str, Any], target: list[dict[str, Any]]) -> dict[str, Any]:
        """Code not read: the elements it names stand here without a condition, the code goes into a comment."""
        for kind, name in _NAMED.findall(step.text):
            self.step_element(Step(kind.lower(), name), block, target)
        self.b.note(de_en("PHP-Code nicht übernommen: {code}", "PHP code not carried over: {code}", code=step.text[:1500]),
                    block=block)
        return block

    def step_switch(self, step: Step, block: dict[str, Any], target: list[dict[str, Any]]) -> dict[str, Any]:
        """The cases of a random generator: a randomisation with one block per case; the page goes on after it."""
        generator = self.p.questions.get(step.name)
        if generator is None or generator.cls != "random" or step.name in self.used_random:
            for inner in step.fallback:  # the cases as conditions of their elements
                self.step_element(inner, block, target)
            return block
        self.used_random.add(step.name)
        labels = self._random_labels(generator)
        children: list[dict[str, Any]] = []
        self.b.rand(step.name, richtext.plain_line(_text(generator.node, "description"), 100) or step.name, children,
                    flow=target)
        rest = [c for c in labels if c not in step.cases]
        for key, steps in step.cases.items():
            code = rest[0] if key == "else" and len(rest) == 1 else key
            case = self.b.block({self.p.default: labels.get(code, code)}, flow=children)
            if _digits(code):
                children[-1]["level"] = int(code)
            for inner in steps:
                self.step_element(inner, case, target)
        if "else" in step.cases and len(rest) != 1:
            self.b.note(de_en("Der Fall „sonst“ von „{name}“ steht für mehrere Codes; bitte die Randomisierung prüfen.",
                              "The case “else” of “{name}” stands for several codes; please check the randomisation.",
                              name=step.name), block=block)
        return self.b.block({}, flow=target)

    @staticmethod
    def _random_labels(generator: Question) -> dict[str, str]:
        """{code: label} of a random generator's urn ("1 label" per line)."""
        out = {}
        for line in generator.attrs.get("data", "").splitlines():
            m = re.match(r"\s*(\d+)\s*(.*)", line)
            if m:
                out[m.group(1)] = m.group(2).strip()[:100] or m.group(1)
        return out

    def step_order(self, step: Step, block: dict[str, Any], target: list[dict[str, Any]]) -> dict[str, Any]:
        return block

    # --- elements ----------------------------------------------------------------------------------------------------

    def text_element(self, label: str, block: dict[str, Any]) -> dict[str, Any] | None:
        content = self.p.texts.get(label)
        if content is None:
            self.b.adapted.append(de_en("Textbaustein „{label}“ fehlt in der Datei.", "Text element “{label}” is missing in the file.",
                                        label=label))
            return None
        item = elements.info(self.b, block, label, self.p.labels(content))
        self._marks(item, content)
        return item

    def element(self, ident: str, block: dict[str, Any]) -> dict[str, Any] | None:
        question = self.p.questions.get(ident)
        if question is None:
            self.b.adapted.append(de_en("Frage „{ident}“ fehlt in der Datei.", "Question “{ident}” is missing in the file.",
                                        ident=ident))
            return None
        if ident in self.placed:
            self.b.adapted.append(de_en("Frage „{ident}“ steht mehrfach im Fragebogen; übernommen wurde die erste Stelle.",
                                        "Question “{ident}” stands more than once in the questionnaire; the first place was "
                                        "carried over.", ident=ident))
            return None
        self.placed.add(ident)
        if question.cls in SKIPPED:
            if question.cls != "random":
                self.b.adapted.append(de_en("{ident}: Typ „{cls}“ nicht übernommen (interne Variablen, Zufall und "
                                            "Geräteangaben ermittelt Askurious selbst).", "{ident}: type “{cls}” not "
                                            "carried over (Askurious determines internal variables, chance and devices itself).",
                                            ident=ident, cls=question.cls))
            return None
        handler = HANDLERS.get(question.cls)
        text = self.wording(question)
        item = handler(self, question, block, text) if handler else elements.stand_in(self.b, block, ident, text, question.cls or "?")
        if item is not None:
            self._marks(item, " ".join(ET_text(question.node)))
            if question.node.find("filter") is not None:
                self.b.note(de_en("Filter der Frage nicht übernommen; bitte als Bedingung oder Sprung neu setzen.",
                                  "Filter of the question not carried over; please set it again as a condition or jump."), item=item)
        return item

    def wording(self, question: Question) -> Labels:
        """Question text, explanation and lead of a question as one text."""
        parts = [self.p.labels(_text(question.node, name)).get(self.p.default, "") for name in ("title", "explanation", "lead")]
        joined = "\n\n".join(p for p in parts if p)
        return {self.p.default: joined} if joined else {}

    def _marks(self, item: dict[str, Any], raw: str) -> None:
        _, images = richtext.from_sosci(raw)
        if images:
            self.b.note(de_en("Bilder nicht geladen, nur genannt: {names}.", "Images not loaded, only named: {names}.",
                              names=", ".join(images[:5])), item=item)
        if _PLACEHOLDER.search(raw):
            self.b.note(de_en("Platzhalter im Text (%…%) bitte als Platzhalter von Askurious neu setzen.",
                              "Placeholders in the text (%…%) please set again as placeholders of Askurious."), item=item)

    def _residuals(self, question: Question) -> list[Option]:
        found = question.node.find("residualOptions")
        if found is None:
            return []
        return [Option(str(-1 - n), self.p.labels(li.text or ""), missing=True) for n, li in enumerate(found.findall("li"))]

    def select(self, question: Question, block: dict[str, Any], text: Labels) -> dict[str, Any]:
        options = [Option(str(int(iid)), self.p.labels(label), text=_text(node, "textinput") == "yes")
                   for iid, label, node in question.items] + self._residuals(question)
        item, changed = elements.choice(self.b, block, "single_choice", question.ident, text, options, question.mode(),
                                        randomize=_text(question.node, "order") == "random",
                                        display="dropdown" if question.cls == "dropdown" else "",
                                        layout="horizontal" if question.cls == "selscale" else "vertical")
        self.b.var(question.ident, Var(item["id"], codes=changed))
        return item

    def checkbox(self, question: Question, block: dict[str, Any], text: Labels) -> dict[str, Any]:
        options = [Option(iid, self.p.labels(label), text=_text(node, "textinput") == "yes") for iid, label, node in question.items]
        item, changed = elements.choice(self.b, block, "multiple_choice", question.ident, text, options, question.mode(),
                                        randomize=_text(question.node, "order") == "random")
        for iid, _, _ in question.items:
            self.b.var(f"{question.ident}_{iid}", Var(item["id"], "option", changed.get(iid, iid), checked=("2",)))
        return item

    def scale(self, question: Question, block: dict[str, Any], text: Labels) -> dict[str, Any] | None:
        labels = {int(li.get("i", "0")): self.p.labels(li.text or "") for li in question.node.findall("labels/li")
                  if _digits(li.get("i", "").lstrip("-"))}
        niveau = question.attrs.get("scale.niveau", "")
        points = int(niveau) if _digits(niveau) else max([5] + list(labels))
        scale = [(str(n), labels.get(n, {})) for n in range(1, points + 1)]
        statements = [(iid, self.p.labels(label)) for iid, label, _ in question.items]
        item = elements.likert(self.b, block, question.ident, text, statements, scale, question.mode(),
                               randomize=_text(question.node, "order") == "random",
                               endpoints=question.attrs.get("scale.display") == "extrema")
        if item is None:
            return elements.stand_in(self.b, block, question.ident, text, question.cls)
        if self._residuals(question):
            item["config"]["dont_know"] = True
            self.b.note(de_en("Die Ausweichoption heißt jetzt „weiß nicht“ (Wert -98 statt -1).",
                              "The residual option is now “don't know” (value -98 instead of -1)."), item=item)
        return item

    def text_input(self, question: Question, block: dict[str, Any], text: Labels) -> dict[str, Any] | None:
        first = None
        if len(question.items) > 1 or not question.items:
            first = elements.info(self.b, block, f"{question.ident}_text", text)
        for iid, label, node in question.items or [("01", "", None)]:
            attrs = _attrs(node)
            number = attrs.get("restrictions.charset") == "number"
            wording = text if first is None else self.p.labels(label)
            one = elements.text(self.b, block, f"{question.ident}_{iid}", wording, question.mode(),
                                multiline=_digits(attrs.get("height", "")) and int(attrs.get("height", "0")) > 40,
                                validation="decimal" if number else "none", low=_float(attrs.get("restrictions.min")),
                                high=_float(attrs.get("restrictions.max")),
                                prefix=self.p.labels(label) if first is None and label else None,
                                suffix=self.p.labels(_text(node, "suffix")) if node is not None else None)
            self.b.var(f"{question.ident}_{iid}", Var(one["id"]))
            first = first or one
        if question.cls == "suggest" and first is not None:
            elements.adapted(self.b, first, question.cls, de_en("Texteingabe", "text input"))
        return first

    def content(self, question: Question, block: dict[str, Any], text: Labels) -> dict[str, Any]:
        return elements.info(self.b, block, question.ident, text)


def ET_text(node: Any) -> list[str]:  # noqa: N802 - all texts of an element of ElementTree
    return [t for t in node.itertext()] if node is not None else []


def _digits(text: str) -> bool:
    """Only the digits 0 to 9 (str.isdigit also takes other scripts' digits, which int() reads differently)."""
    return text.isascii() and text.isdigit() and len(text) < 10


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


HANDLERS: dict[str, Callable[[_Survey, Question, dict[str, Any], Labels], dict[str, Any] | None]] = {
    "select": _Survey.select, "dropdown": _Survey.select, "selscale": _Survey.select, "checkbox": _Survey.checkbox,
    "scale": _Survey.scale, "text": _Survey.text_input, "suggest": _Survey.text_input, "TextContent": _Survey.content,
}
STEPS: dict[str, Callable[[_Survey, Step, dict[str, Any], list[dict[str, Any]]], dict[str, Any]]] = {
    "question": _Survey.step_element, "text": _Survey.step_element, "rest": _Survey.step_rest,
    "switch": _Survey.step_switch, "order": _Survey.step_order,
}


def translate(raw: bytes, known: Collection[str]) -> list[Translated]:
    root = safe_xml.parse(raw)
    if root.tag not in ("surveyProject", "surveyContent"):
        raise Unreadable(de_en("Die .xml-Datei enthält kein lesbares Projekt mit Fragebogen.", "The .xml file holds no readable project with a questionnaire."))
    try:
        return _Project(root, known).translate()
    except Unsupported:
        raise Unreadable(de_en("Der Fragebogen der Datei lässt sich nicht lesen.", "The questionnaire of the file cannot be read.")) from None
