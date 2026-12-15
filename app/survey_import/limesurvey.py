"""A LimeSurvey questionnaire (.lss, "Survey structure") as a survey file of Askurious.

The .lss file is XML: a root <document> with <LimeSurveyDocType>Survey</LimeSurveyDocType> and one element per table
(<surveys>, <surveys_languagesettings>, <groups>, <questions>, <subquestions>, <answers>, <question_attributes>, from
LimeSurvey 4 on also <group_l10ns>, <question_l10ns>, <answer_l10ns>), each with <rows><row> and one child per column.
Before version 4 the texts stand in the rows themselves, one row per language. Groups become blocks, questions
elements (one handler per question type, `HANDLERS`), the relevance of questions and groups conditions (ExpressionScript,
app/survey_import/conditions.py), groups of the same randomisation group a randomisation that shows all of them in
random order. Quotas, assessments and equations are named in the preview and not carried over.
"""
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from app.lang import de_en
from app.survey_import import elements, langs, richtext, safe_xml
from app.survey_import.builder import Builder, Translated, Unreadable, Var
from app.survey_import.conditions import ALWAYS, Cond, Leaf, Unsupported, parse
from app.survey_import.elements import Labels, Option

SOURCE = ".lss"  # the file kind as the preview and the comments name it (no program names in the interface)
MAX_QUESTIONS = 3000
_PIPING = re.compile(r"\{(?:INSERTANS:|TOKEN:)?[A-Za-z][A-Za-z0-9_:.]*\}")
FIXED = {  # the answers of the question types with fixed ones, German and English (other languages: English)
    "C": [("Y", "Ja", "Yes"), ("U", "Unsicher", "Uncertain"), ("N", "Nein", "No")],
    "E": [("I", "Zunahme", "Increase"), ("S", "Gleich", "Same"), ("D", "Abnahme", "Decrease")],
    "G": [("F", "Weiblich", "Female"), ("M", "Männlich", "Male")],
    "Y": [("Y", "Ja", "Yes"), ("N", "Nein", "No")],
}
KINDS = {"1": "Array dual scale", "5": "5 point choice", "A": "Array (5 point choice)", "B": "Array (10 point choice)",
         "C": "Array (Yes/Uncertain/No)", "D": "Date", "E": "Array (Increase/Same/Decrease)", "F": "Array",
         "G": "Gender", "H": "Array by column", "I": "Language switch", "K": "Multiple numerical input",
         "L": "List (radio)", "M": "Multiple choice", "N": "Numerical input", "O": "List with comment",
         "P": "Multiple choice with comments", "Q": "Multiple short text", "R": "Ranking", "S": "Short free text",
         "T": "Long free text", "U": "Huge free text", "X": "Text display", "Y": "Yes/No", "!": "List (dropdown)",
         ":": "Array (Numbers)", ";": "Array (Texts)", "|": "File upload", "*": "Equation"}


def detect(head: bytes) -> bool:
    return b"<LimeSurveyDocType>" in head


def _rows(root: Any, table: str) -> list[dict[str, str]]:
    node = root.find(table)
    if node is None or node.find("rows") is None:
        return []
    return [{child.tag: (child.text or "").strip() for child in row} for row in node.find("rows").findall("row")]


@dataclass
class Question:
    qid: str
    kind: str
    title: str
    mandatory: str
    other: bool
    relevance: str
    attrs: dict[str, str]
    text: Labels
    subs: list[tuple[str, Labels, str]] = field(default_factory=list)  # (title, texts, scale id)
    answers: list[tuple[str, Labels, str]] = field(default_factory=list)  # (code, texts, scale id)

    def mode(self) -> str:
        return {"Y": "required", "S": "nudge"}.get(self.mandatory, "optional")


class _Survey:
    """One .lss file read into its tables; `build` writes the survey file."""

    def __init__(self, root: Any, known: Collection[str]) -> None:
        self.root = root
        self.notes: list[str] = []
        surveys = _rows(root, "surveys")
        self.survey = surveys[0] if surveys else {}
        codes = [self.survey.get("language", "")] + self.survey.get("additional_languages", "").split()
        codes += [(n.text or "").strip() for n in root.findall("languages/language")]
        self.lang = langs.mapping([c for c in codes if c], known, self.notes)
        if not self.lang:
            raise Unreadable(de_en("Die .lss-Datei nennt keine Sprache.", "The .lss file names no language."))
        self.default = next(iter(self.lang))
        self.b = Builder(SOURCE, list(self.lang.values()), self.lang[self.default])
        self.b.adapted.extend(self.notes)
        self.images: list[str] = []
        self.piped = False
        self.cached: tuple[dict, dict, dict] | None = None

    # --- texts ---------------------------------------------------------------------------------------------------

    def labels(self, by_lang: dict[str, str]) -> Labels:
        """Texts of the file by its languages as texts of Askurious by language."""
        out = {}
        for code, value in by_lang.items():
            if code in self.lang and value:
                converted, images = richtext.from_html(value)
                self.images += images
                self.piped = self.piped or bool(_PIPING.search(value))
                out[self.lang[code]] = converted
        return out

    def _texts(self) -> tuple[dict, dict, dict]:
        """({qid: {lang: (question, help)}}, {(qid, scale, code): {lang: answer}}, {gid: {lang: (name, description)}})."""
        if self.cached is None:
            self.cached = self._read_texts()
        return self.cached

    def _read_texts(self) -> tuple[dict, dict, dict]:
        questions: dict[str, dict[str, tuple[str, str]]] = {}
        for row in _rows(self.root, "question_l10ns") or _rows(self.root, "questions") + _rows(self.root, "subquestions"):
            if row.get("language"):
                questions.setdefault(row.get("qid", ""), {})[row["language"]] = (row.get("question", ""), row.get("help", ""))
        answers: dict[tuple[str, str, str], dict[str, str]] = {}
        by_aid = {r.get("aid"): r for r in _rows(self.root, "answers") if r.get("aid")}
        for row in _rows(self.root, "answer_l10ns"):
            owner = by_aid.get(row.get("aid"))
            if owner:
                answers.setdefault((owner.get("qid", ""), owner.get("scale_id", "0") or "0", owner.get("code", "")),
                                   {})[row.get("language", "")] = row.get("answer", "")
        for row in _rows(self.root, "answers"):
            if row.get("language"):
                answers.setdefault((row.get("qid", ""), row.get("scale_id", "0") or "0", row.get("code", "")),
                                   {})[row["language"]] = row.get("answer", "")
        groups: dict[str, dict[str, tuple[str, str]]] = {}
        for row in _rows(self.root, "group_l10ns") or _rows(self.root, "groups"):
            if row.get("language"):
                groups.setdefault(row.get("gid", ""), {})[row["language"]] = (row.get("group_name", ""), row.get("description", ""))
        return questions, answers, groups

    # --- the structure -------------------------------------------------------------------------------------------

    def questions(self) -> dict[str, list[Question]]:
        """{gid: [Question]} in the order of the questionnaire."""
        q_texts, a_texts, _ = self._texts()
        attrs: dict[str, dict[str, str]] = {}
        for row in _rows(self.root, "question_attributes"):
            if row.get("language") in ("", None, self.default):
                attrs.setdefault(row.get("qid", ""), {})[row.get("attribute", "")] = row.get("value", "")
        rows = {r["qid"]: r for r in _rows(self.root, "questions") + _rows(self.root, "subquestions") if r.get("qid")}
        top = sorted((r for r in rows.values() if r.get("parent_qid", "0") in ("0", "")),
                     key=lambda r: _number(r.get("question_order")))
        if len(rows) > MAX_QUESTIONS:
            raise Unreadable(de_en("Die Datei enthält mehr als {n} Fragen.", "The file holds more than {n} questions.", n=MAX_QUESTIONS))
        subs: dict[str, list[dict[str, str]]] = {}
        for row in sorted(rows.values(), key=lambda r: _number(r.get("question_order"))):
            if row.get("parent_qid", "0") not in ("0", ""):
                subs.setdefault(row["parent_qid"], []).append(row)
        order = {(r.get("qid"), r.get("scale_id", "0") or "0", r.get("code")): _number(r.get("sortorder"))
                 for r in _rows(self.root, "answers")}
        out: dict[str, list[Question]] = {}
        for row in top:
            qid = row["qid"]
            text = self._question_text(q_texts.get(qid, {}))
            question = Question(qid, row.get("type", ""), row.get("title", ""), row.get("mandatory", "N"),
                                row.get("other", "N") == "Y", row.get("relevance", ""), attrs.get(qid, {}), text)
            question.subs = [(s.get("title", ""), self.labels({k: v[0] for k, v in q_texts.get(s["qid"], {}).items()}),
                              s.get("scale_id", "0") or "0") for s in subs.get(qid, [])]
            keys = sorted((k for k in a_texts if k[0] == qid), key=lambda k: (k[1], order.get(k, 0)))
            question.answers = [(k[2], self.labels(a_texts[k]), k[1]) for k in keys]
            out.setdefault(row.get("gid", ""), []).append(question)
        return out

    def _question_text(self, by_lang: dict[str, tuple[str, str]]) -> Labels:
        text = self.labels({k: v[0] for k, v in by_lang.items()})
        hints = self.labels({k: v[1] for k, v in by_lang.items()})
        return {lang: (text.get(lang, "") + ("\n" + hints[lang] if hints.get(lang) else "")).strip()
                for lang in set(text) | set(hints)}

    # --- conditions ----------------------------------------------------------------------------------------------

    def name(self, raw: str) -> str | None:
        for suffix in (".NAOK", ".value", ".code"):
            if raw.endswith(suffix):
                raw = raw[:-len(suffix)]
        return None if "." in raw or raw in ("self", "that", "this") else raw

    def condition(self, text: str) -> Cond:
        text = (text or "").strip()
        if text in ("", "1"):
            return ALWAYS
        calls: dict[str, Callable[[list[str]], Cond | str]] = {
            "is_empty": lambda args: Leaf(self.name(args[0]) or "?", "empty") if args else ALWAYS}
        return parse(text, self.name, calls)

    # --- building ------------------------------------------------------------------------------------------------

    def build(self) -> Translated:
        b = self.b
        settings = {s.get("surveyls_language", ""): s for s in _rows(self.root, "surveys_languagesettings")}
        title = richtext.plain_line(settings.get(self.default, {}).get("surveyls_title", "")) or de_en("Eingelesener Fragebogen", "Questionnaire read in")
        b.settings["title_translations"] = {self.lang[c]: richtext.plain_line(s.get("surveyls_title", ""))
                                            for c, s in settings.items() if c in self.lang and c != self.default}
        b.settings["description"] = self.labels({c: s.get("surveyls_description", "") for c, s in settings.items()}).get(b.default, "")
        b.settings["allow_back"] = self.survey.get("allowprev", "Y") != "N"
        b.settings["show_progress"] = self.survey.get("showprogress", "Y") != "N"
        thanks = self.labels({c: s.get("surveyls_endtext", "") for c, s in settings.items()})
        if thanks:
            b.settings["end_texts"] = {lang: {"thanks": t[:3000]} for lang, t in thanks.items()}
        welcome = self.labels({c: s.get("surveyls_welcometext", "") for c, s in settings.items()})
        if welcome:
            elements.info(b, b.block({b.default: de_en("Begrüßung", "Welcome")}), "welcome", welcome)
        self._groups()
        for table, what in (("quota", de_en("Quoten", "Quotas")), ("assessments", de_en("Bewertungen", "Assessments"))):
            if _rows(self.root, table):
                b.adapted.append(de_en("{what} der Datei wurden nicht übernommen.",
                                       "{what} of the file were not carried over.", what=what))
        if self.survey.get("format") == "A":
            b.adapted.append(de_en("„Alles auf einer Seite“: Jede Fragengruppe steht jetzt auf einer eigenen Seite.",
                                   "“All in one”: each question group now stands on a page of its own."))
        return b.finish(title)

    def _groups(self) -> None:
        _, _, g_texts = self._texts()
        groups = {r["gid"]: r for r in _rows(self.root, "groups") if r.get("gid")}
        by_group = self.questions()
        shuffled: dict[str, list[dict[str, Any]]] = {}
        for gid, row in sorted(groups.items(), key=lambda kv: _number(kv[1].get("group_order"))):
            target = self.b.flow
            together = row.get("randomization_group", "")
            if together:
                if together not in shuffled:
                    count = sum(1 for g in groups.values() if g.get("randomization_group") == together)
                    shuffled[together] = self.b.rand(together, together, [], k=count, shuffle=True)["children"]
                target = shuffled[together]
            try:
                cond = self.condition(row.get("grelevance", ""))
            except Unsupported:
                cond = ALWAYS
                self.b.adapted.append(de_en("Bedingung der Gruppe „{gid}“ nicht übernommen: {cond}",
                                            "Condition of the group “{gid}” not carried over: {cond}", gid=gid, cond=row.get("grelevance", "")[:300]))
            target = self.b.branch(cond, [], row.get("grelevance", ""), flow=target)
            self._group(gid, g_texts.get(gid, {}), by_group.get(gid, []), target)

    def _group(self, gid: str, texts: dict[str, tuple[str, str]], questions: list[Question],
               target: list[dict[str, Any]]) -> None:
        titles = {lang: richtext.plain_line(t) for lang, t in self.labels({k: v[0] for k, v in texts.items()}).items()}
        groups = {q.attrs.get("random_group", "") for q in questions}
        block = self.b.block(titles, randomize=groups != {""} and len(groups) == 1, flow=target, show_title=True)
        description = self.labels({k: v[1] for k, v in texts.items()})
        if description:
            elements.info(self.b, block, f"g{gid}_text", description)
        for question in questions:
            if self.survey.get("format") == "S" and block["items"]:
                self.b.page_break(block)
            self._question(question, block)

    def _question(self, question: Question, block: dict[str, Any]) -> None:
        handler = HANDLERS.get(question.kind)
        self.images, self.piped = [], False
        item: dict[str, Any] | None
        if handler is None:
            item = elements.stand_in(self.b, block, question.title, question.text, KINDS.get(question.kind, question.kind))
        else:
            item = handler(self, question, block)
        if item is None:
            return
        if self.images:
            self.b.note(de_en("Bilder nicht geladen, nur genannt: {names}.", "Images not loaded, only named: {names}.",
                              names=", ".join(self.images[:5])), item=item)
        if self.piped:
            self.b.note(de_en("Platzhalter im Text (z. B. {{Q1}}) bitte als Platzhalter von Askurious neu setzen.",
                              "Placeholders in the text (e.g. {{Q1}}) please set again as placeholders of Askurious."), item=item)
        try:
            self.b.when(item, self.condition(question.relevance), question.relevance)
        except Unsupported:
            self.b.note(de_en("Bedingung nicht übernommen, das Element wird allen gezeigt: {cond}",
                              "Condition not carried over, the element is shown to everyone: {cond}",
                              cond=question.relevance[:300]), item=item)

    # --- one handler per question type ---------------------------------------------------------------------------

    def _other(self, question: Question) -> list[Option]:
        if not question.other:
            return []
        replaced = {lang: question.attrs.get("other_replace_text", "") for lang in self.b.languages}
        labels = {lang: replaced[lang] or ("Sonstiges:" if lang in ("de", "de-du") else "Other:") for lang in self.b.languages}
        return [Option("other", labels, text=True)]

    def list_(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        options = [Option(code, labels) for code, labels, scale in question.answers if scale == "0"] + self._other(question)
        item, changed = elements.choice(self.b, block, "single_choice", question.title, question.text, options,
                                        question.mode(), randomize=question.attrs.get("random_order") == "1",
                                        display="dropdown" if question.kind == "!" else "")
        self.b.var(question.title, Var(item["id"], codes={**changed, "-oth-": "other"}))
        if question.kind == "O":
            elements.adapted(self.b, item, KINDS["O"], de_en("Einfachauswahl ohne Kommentarfeld", "single choice without a comment field"))
        return item

    def fixed(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        options = [Option(code, {lang: de if lang in ("de", "de-du") else en for lang in self.b.languages})
                   for code, de, en in FIXED[question.kind]]
        if question.kind == "5":
            options = [Option(str(n), {lang: str(n) for lang in self.b.languages}) for n in range(1, 6)]
        item, _ = elements.choice(self.b, block, "single_choice", question.title, question.text, options, question.mode(),
                                  layout="horizontal" if question.kind in ("5", "Y") else "vertical")
        self.b.var(question.title, Var(item["id"]))
        return item

    def multiple(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        exclusive = set(question.attrs.get("exclude_all_others", "").replace(",", ";").split(";"))
        options = [Option(title, labels, exclusive=title in exclusive) for title, labels, _ in question.subs] + self._other(question)
        item, changed = elements.choice(self.b, block, "multiple_choice", question.title, question.text, options,
                                        question.mode(), randomize=question.attrs.get("random_order") == "1")
        for title, _, _ in question.subs:
            self.b.var(f"{question.title}_{title}", Var(item["id"], "option", changed.get(title, title), checked=("Y",)))
        if question.kind == "P":
            elements.adapted(self.b, item, KINDS["P"], de_en("Mehrfachauswahl ohne Kommentarfelder", "multiple choice without comment fields"))
        return item

    def array(self, question: Question, block: dict[str, Any]) -> dict[str, Any] | None:
        statements = [(title, labels) for title, labels, scale in question.subs if scale == "0"]
        if question.kind in FIXED:
            scale = [(code, {lang: de if lang in ("de", "de-du") else en for lang in self.b.languages})
                     for code, de, en in FIXED[question.kind]]
        elif question.kind in ("A", "B"):
            scale = [(str(n), {lang: str(n) for lang in self.b.languages}) for n in range(1, 6 if question.kind == "A" else 11)]
        else:
            scale = [(code, labels) for code, labels, s in question.answers if s == "0"]
        item = elements.likert(self.b, block, question.title, question.text, statements, scale, question.mode(),
                               randomize=question.attrs.get("random_order") == "1")
        if item is None:  # more steps than a Likert scale has: one single choice per statement
            first = None
            for title, labels in statements:
                one, _ = elements.choice(self.b, block, "single_choice", f"{question.title}_{title}", labels,
                                         [Option(c, t) for c, t in scale], question.mode())
                self.b.var(f"{question.title}_{title}", Var(one["id"]))
                first = first or one
            if first is not None:
                elements.adapted(self.b, first, KINDS.get(question.kind, question.kind),
                                 de_en("eine Einfachauswahl je Aussage", "one single choice per statement"))
            return first
        if question.kind in ("1", "H"):
            elements.adapted(self.b, item, KINDS[question.kind], de_en("Likert-Skala (nur die erste Skala, Zeilen als Aussagen)",
                                                                      "Likert scale (only the first scale, rows as statements)"))
        return item

    def cells(self, question: Question, block: dict[str, Any]) -> dict[str, Any] | None:
        rows = [(t, labels) for t, labels, scale in question.subs if scale == "0"]
        columns = [(t, labels) for t, labels, scale in question.subs if scale == "1"]
        head = elements.info(self.b, block, f"{question.title}_text", question.text)
        for row_code, row_labels in rows:
            for column_code, column_labels in columns:
                labels = {lang: f"{row_labels.get(lang, '')} – {column_labels.get(lang, '')}" for lang in self.b.languages}
                code = f"{question.title}_{row_code}_{column_code}"
                cell = elements.text(self.b, block, code, labels, question.mode(),
                                     validation="decimal" if question.kind == ":" else "none")
                self.b.var(code, Var(cell["id"]))
        elements.adapted(self.b, head, KINDS[question.kind], de_en("Text und ein Eingabefeld je Zelle", "a text and one field per cell"))
        return head

    def many(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        head = elements.info(self.b, block, f"{question.title}_text", question.text)
        for title, labels, _ in question.subs:
            field_ = elements.text(self.b, block, f"{question.title}_{title}", labels, question.mode(),
                                   validation="decimal" if question.kind == "K" else "none")
            self.b.var(f"{question.title}_{title}", Var(field_["id"]))
        elements.adapted(self.b, head, KINDS[question.kind], de_en("Text und ein Eingabefeld je Zeile", "a text and one field per row"))
        return head

    def free(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        validation = "none"
        if question.kind == "N":
            validation = "integer" if question.attrs.get("num_value_int_only") == "1" else "decimal"
        item = elements.text(self.b, block, question.title, question.text, question.mode(), multiline=question.kind in ("T", "U"),
                             validation=validation, low=_float(question.attrs.get("min_num_value_n")),
                             high=_float(question.attrs.get("max_num_value_n")),
                             prefix=self._attr_labels(question, "prefix"), suffix=self._attr_labels(question, "suffix"))
        self.b.var(question.title, Var(item["id"]))
        return item

    def _attr_labels(self, question: Question, name: str) -> Labels:
        value = question.attrs.get(name, "")
        return {lang: value for lang in self.b.languages} if value else {}

    def date(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        form = question.attrs.get("date_format", "")
        parts = "datetime" if "H" in form and ("d" in form or "Y" in form) else "time" if "H" in form else "date"
        item = elements.date(self.b, block, question.title, question.text, question.mode(), parts)
        self.b.var(question.title, Var(item["id"]))
        return item

    def ranking(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        source = [(c, t) for c, t, s in question.answers if s == "0"] or [(t, labels) for t, labels, _ in question.subs]
        item, _ = elements.choice(self.b, block, "ranking", question.title, question.text,
                                  [Option(c, t) for c, t in source], question.mode(),
                                  randomize=question.attrs.get("random_order") == "1")
        return item

    def display(self, question: Question, block: dict[str, Any]) -> dict[str, Any]:
        return elements.info(self.b, block, question.title, question.text)

    def equation(self, question: Question, block: dict[str, Any]) -> None:
        self.b.adapted.append(de_en("{code}: Gleichung nicht übernommen ({text}).", "{code}: equation not carried over ({text}).",
                                    code=question.title, text=question.text.get(self.b.default, "")[:200]))

    def language(self, question: Question, block: dict[str, Any]) -> None:
        self.b.adapted.append(de_en("{code}: Sprachwechsel nicht übernommen; Askurious bietet die Sprachen selbst an.",
                                    "{code}: language switch not carried over; Askurious offers the languages itself.",
                                    code=question.title))


def _number(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


HANDLERS: dict[str, Callable[[_Survey, Question, dict[str, Any]], dict[str, Any] | None]] = {
    "L": _Survey.list_, "!": _Survey.list_, "O": _Survey.list_, "5": _Survey.fixed, "G": _Survey.fixed, "Y": _Survey.fixed,
    "M": _Survey.multiple, "P": _Survey.multiple, "F": _Survey.array, "A": _Survey.array, "B": _Survey.array,
    "C": _Survey.array, "E": _Survey.array, "H": _Survey.array, "1": _Survey.array, ":": _Survey.cells,
    ";": _Survey.cells, "K": _Survey.many, "Q": _Survey.many, "N": _Survey.free, "S": _Survey.free, "T": _Survey.free,
    "U": _Survey.free, "D": _Survey.date, "R": _Survey.ranking, "X": _Survey.display, "*": _Survey.equation,
    "I": _Survey.language,
}


def translate(raw: bytes, known: Collection[str]) -> list[Translated]:
    root = safe_xml.parse(raw)
    if root.tag != "document" or (root.findtext("LimeSurveyDocType") or "").strip() != "Survey":
        raise Unreadable(de_en("Die .lss-Datei enthält keine Fragebogenstruktur.",
                               "The .lss file holds no questionnaire structure."))
    return [_Survey(root, known).build()]
