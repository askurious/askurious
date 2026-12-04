"""A jump at a filter question: "Bei Antwort … weiter mit Frage …".

Without it, every question between the filter question and the one to go on with had to carry a condition of its own
(app/item_condition.py). Now the filter question says it once, in its config as "jump": [{"op", "value", "to"}]: the
answers as a condition stores them (read on the question itself, flow.holds) and where the survey goes on, the id of
a question on a later page of the same block or "end", the end of the block. Only forward and only inside the block:
the order of blocks belongs to the flow, with its randomisers and loops.

A rule that holds leaves out every element after the page of the filter question up to its target. runtime.shown
combines this with the question's own condition, wherever the runtime, the quality indicators and the dropping of
answers ask (runtime.applies), so everything follows as it does for "Nur zeigen, wenn …": no required answer, pages
on which nothing is left are skipped, answers given before the filter was changed are dropped, export columns stay
empty. A question is left out when any jump that holds leaves it out, and its own condition counts as well. A filter
question that was not shown itself does not jump. In a loop the answers of the current pass count (runtime.row_view).

A rule whose target is gone, stands in another block or not on a later page has no effect; the pre-launch check warns.
Like every other change to what people are asked, jumps are set only in a draft and in the source language.
"""
from collections.abc import Callable
from typing import Any

from app.lang import de_en

KEY = "jump"  # in Item.config
FIELD = "jump"  # the fields of the form: jump_shown, jump (the numbers of the rules), jump_<n>_mode, _codes, _to
END = "end"  # the target "end of the block"
MAX_RULES = 20
OPS = ("eq", "ne", "in", "nin", "answered", "empty")  # what the form sets (conditions.MODES, "choice")


# --- the rules of a question ---------------------------------------------------------------------------------------


def supported(item: Any) -> bool:
    """Can this question carry a jump? Every question with answers to tick, as a condition can be put on it, in a
    survey with pages (not a live poll, not an interview guide)."""
    from app import flow

    if item.block is None or item.type == "consent" or not item.kind.collects_answer or not flow.answer_codes(item):
        return False
    survey = item.block.survey
    return survey is None or (survey.live is None and survey.interview is None)


def stored(item: Any) -> list[dict[str, Any]]:
    """Every rule as stored, also the ones without effect."""
    found = (item.config or {}).get(KEY)
    return [r for r in found if isinstance(r, dict)] if isinstance(found, list) and item.kind.collects_answer else []


def condition(item: Any, rule: dict[str, Any]) -> dict[str, Any]:
    """The answers of a rule as a condition on the question itself."""
    return {"item": item.id, "op": rule.get("op", "eq"), "value": rule.get("value", "")}


def _complete(rule: dict[str, Any]) -> bool:
    return rule.get("op") in OPS and (rule["op"] in ("answered", "empty") or str(rule.get("value", "")).strip() != "")


def _pages(block: Any) -> list[Any]:
    """The pages of the block as a participation has them (runtime.build_layout: in a loop without pages of their own
    for single elements)."""
    from app import loops
    from app.runtime import split_alone

    return block.pages() if loops.active(block) else split_alone(block.pages())


def spans(block: Any) -> list[tuple[Any, dict[str, Any], frozenset[Any]]]:
    """[(filter question, rule, ids of the elements it leaves out)] of the rules of a block that have an effect.
    Worked out once per state of the block: the runtime and the quality indicators ask for every question."""
    items = list(block.items)
    if not any((i.config or {}).get(KEY) for i in items):
        return []
    state = [(i, i.config) for i in items]
    kept = block.__dict__.get("_jump_spans")
    if kept is not None and len(kept[0]) == len(state) and all(
            a is c and b is d for (a, b), (c, d) in zip(kept[0], state, strict=True)):
        return kept[1]
    page_of = {i.id: n for n, page in enumerate(_pages(block)) for i in page}
    order = [i for i in items if i.id in page_of and not i.kind.computed]
    place = {i.id: n for n, i in enumerate(order)}
    out: list[tuple[Any, dict[str, Any], frozenset[Any]]] = []
    for source in order:
        for rule in stored(source):
            to = rule.get("to")
            if not _complete(rule) or (to != END and (to not in place or page_of[to] <= page_of[source.id])):
                continue
            last = len(order) if to == END else place[to]
            # after the page of the filter question, whatever the order of the questions on a page is
            covered = frozenset(i.id for i in order[:last] if page_of[i.id] > page_of[source.id])
            if covered:
                out.append((source, rule, covered))
    block.__dict__["_jump_spans"] = (state, out)
    return out


def over(item: Any) -> list[tuple[Any, dict[str, Any]]]:
    """[(filter question, rule)] that can leave out this element."""
    if item.block is None or item.kind.computed or item.type in ("consent", "page_break"):
        return []
    return [(source, rule) for source, rule, covered in spans(item.block) if item.id in covered]


def active(item: Any, answers: dict[Any, Any] | None) -> list[tuple[Any, dict[str, Any]]]:
    """[(filter question, rule)] that leave out this element for a person with these answers so far (item id ->
    answer); the preview says with them why it is missing."""
    found = over(item)
    if not found or answers is None:
        return []
    from app import flow, runtime

    return [(source, rule) for source, rule in found
            if flow.holds(condition(source, rule), answers, item.survey) and runtime.applies(source, answers)]


def skips(item: Any, answers: dict[Any, Any] | None) -> bool:
    """Is the element left out by a jump of a person with these answers so far?"""
    return bool(active(item, answers))


def any_in(survey: Any) -> bool:
    """True if an element of the survey can be left out by a jump (paths_differ, the duration estimate)."""
    return any(spans(b) for b in survey.blocks)


def ways(survey: Any) -> tuple[int, int]:
    """(number of filter questions with a jump, the ways they open multiplied), for the key figures of the flow."""
    count, product = 0, 1
    for block in survey.blocks:
        rules: dict[Any, set[frozenset[Any]]] = {}
        for source, _, covered in spans(block):
            rules.setdefault(source.id, set()).add(covered)
        count += len(rules)
        for found in rules.values():
            product *= len(found) + 1  # each place to go on with, and no jump
    return count, product


# --- in words ------------------------------------------------------------------------------------------------------


def _say(ui: str | None, shown: bool) -> Callable[..., str]:
    def say(de: str, en: str, **values: Any) -> str:
        if ui:
            return (en if ui == "en" else de).format(**values)
        return de_en(de, en, **values) if shown else de.format(**values)
    return say


def _target(item: Any, rule: dict[str, Any], name: Callable[[Any], str] | None = None) -> str:
    found = next((i for i in item.block.items if i.id == rule.get("to")), None)
    return "?" if found is None else name(found) if name else found.code


def rule_text(item: Any, rule: dict[str, Any], lang: str | None = None, ui: str | None = None, shown: bool = False,
              name: Callable[[Any], str] | None = None) -> str:
    """A rule in words: "Bei Nein: weiter mit gesund". lang: the survey language of the answers; ui: the words around
    them for the reader of a file ("de"/"en"); shown: in the language of the page; name(element): what the target is
    called (default: its variable name)."""
    from app import conditions

    say = _say(ui, shown)
    answers = conditions.text(item.survey, condition(item, rule), lang, short=True, ui=ui, shown=shown)
    if rule.get("to") == END:
        return say("Bei {answers}: weiter am Ende des Blocks", "If {answers}: continue at the end of the block",
                   answers=answers)
    return say("Bei {answers}: weiter mit {to}", "If {answers}: continue with {to}", answers=answers,
               to=_target(item, rule, name))


def rule_texts(item: Any, lang: str | None = None, ui: str | None = None, shown: bool = False,
               name: Callable[[Any], str] | None = None) -> list[str]:
    """The rules of the question that have an effect, in words."""
    if item.block is None or not stored(item):
        return []
    return [rule_text(item, rule, lang, ui, shown, name) for source, rule, _ in spans(item.block) if source is item]


def conds(item: Any) -> list[dict[str, Any]]:
    """The conditions under which the element is left out (as conditions of the flow), each once."""
    out: list[dict[str, Any]] = []
    for source, rule in over(item):
        cond = condition(source, rule)
        if cond not in out:
            out.append(cond)
    return out


def skip_text(item: Any, lang: str | None = None, ui: str | None = None, shown: bool = False) -> str:
    """When the element is left out ("raucher: Nein"), "" if no jump can leave it out."""
    from app import conditions

    joined = _say(ui, shown)(" oder ", " or ")
    return joined.join(conditions.text(item.survey, cond, lang, ui=ui, shown=shown) for cond in conds(item))


# --- the editor ----------------------------------------------------------------------------------------------------


def _described(item: Any, lang: str | None = None) -> dict[str, dict[str, Any]]:
    """The question itself, as conditions.describe describes it (also in a loop, where a condition cannot read it)."""
    from app import flow
    from app.items.base import plain

    return {str(item.id): {"label": item.code, "name": item.code, "kind": "choice", "modes": "choice",
                           "options": [(code, plain(label) or code) for code, label in flow.answer_codes(item, lang)],
                           "multi": item.type == "multiple_choice"}}


def targets(item: Any, lang: str | None = None) -> list[tuple[Any, str]]:
    """[(id, label)] of the questions and other elements a jump can go to: on later pages of the same block."""
    from app.items.base import plain

    pages = _pages(item.block)
    here = next((n for n, page in enumerate(pages) if any(i.id == item.id for i in page)), None)
    if here is None:
        return []
    return [(i.id, f"{i.code} · {(plain(i.text('question', lang) or '') or i.kind.label)[:50]}")
            for page in pages[here + 1:] for i in page if not i.kind.computed]


def editor_view(item: Any, lang: str | None = None) -> dict[str, Any]:
    """What the editor's fold "Sprung" shows (items/_item_jump.html)."""
    from app import conditions

    described, aims = _described(item, lang), targets(item, lang)
    known = {i for i, _ in aims}
    rules = [{"view": conditions.view(condition(item, rule), described), "to": rule.get("to"),
              "gone": rule.get("to") not in (None, END) and rule.get("to") not in known,
              "name": _target(item, rule)} for rule in stored(item)]
    return {"rules": rules, "targets": aims, "end": END, "data": conditions.page_data(described), "ref": str(item.id),
            "options": described[str(item.id)]["options"], "modes": conditions.MODES["choice"], "max": MAX_RULES,
            "text": "; ".join(rule_texts(item, lang, shown=True))}


def from_form(item: Any, form: Any, before: Any, editable: bool, lang: str | None = None) -> None:
    """Sets the rules from the editor form. before: the rules as stored before the form was read (an element's
    update_from_form may build its config anew). Not editable (a running survey, another language) or a form without
    the fields: the rules stay as they were."""
    config = {k: v for k, v in (item.config or {}).items() if k != KEY}
    rules = before if isinstance(before, list) else []
    if editable and f"{FIELD}_shown" in form and supported(item):
        rules = _rules(item, form, rules, lang)
    if rules:
        config[KEY] = rules
    if config != (item.config or {}):
        item.config = config


def _rules(item: Any, form: Any, before: list[Any], lang: str | None) -> list[dict[str, Any]]:
    from app import conditions

    described = _described(item, lang)
    allowed = {i for i, _ in targets(item, lang)} | {r.get("to") for r in before if isinstance(r, dict)}
    out: list[dict[str, Any]]
    seen: set[str]
    out, seen = [], set()
    for n in form.getlist(FIELD):
        if n in seen or not n.isascii() or not n.isdigit() or len(out) >= MAX_RULES:
            continue
        seen.add(n)
        cond = conditions.from_form(_WithItem(form, f"{FIELD}_{n}_item", str(item.id)), f"{FIELD}_{n}", described)
        to = form.get(f"{FIELD}_{n}_to", "")
        if to != END:
            to = int(to) if to.isascii() and to.isdigit() and int(to) in allowed else None
        rule = {"op": cond["op"], "value": cond["value"], "to": to}
        if to is not None or _complete(rule):  # an empty line is no rule
            out.append(rule)
    return out


class _WithItem:
    """The form with the question of a rule, which the page does not let anyone choose: it is the question itself."""

    def __init__(self, form: Any, name: str, value: str) -> None:
        self.form, self.name, self.value = form, name, value

    def get(self, name: str, default: Any = None) -> Any:
        return self.value if name == self.name else self.form.get(name, default)

    def getlist(self, name: str) -> Any:
        return self.form.getlist(name)


# --- the pre-launch check and the questionnaire page ---------------------------------------------------------------


def _problem(item: Any, rule: dict[str, Any]) -> str | None:
    """Why a rule has no effect, or None."""
    to = rule.get("to")
    if not _complete(rule):
        return de_en("keine Antwort angekreuzt", "no answer is ticked")
    if to is None:
        return de_en("kein Ziel gewählt", "no target is chosen")
    pages = _pages(item.block)
    page_of = {i.id: n for n, page in enumerate(pages) for i in page}
    here = page_of.get(item.id, len(pages))
    if to == END:
        return None if here < len(pages) - 1 else de_en("nach der Seite der Frage kommt in diesem Block nichts mehr",
                                                        "nothing follows the page of the question in this block")
    found = next((i for b in item.survey.blocks for i in b.items if i.id == to), None)
    if found is None:
        return de_en("das Ziel gibt es nicht mehr", "the target no longer exists")
    if to not in page_of:
        return de_en("das Ziel {code} steht nicht mehr im selben Block", "the target {code} is no longer in the same block",
                     code=found.code)
    if page_of[to] <= here:
        return de_en("das Ziel {code} steht nicht auf einer späteren Seite", "the target {code} is not on a later page",
                     code=found.code)
    if not any(source is item and r is rule for source, r, _ in spans(item.block)):
        return de_en("zwischen der Seite der Frage und dem Ziel {code} steht nichts, das entfallen könnte",
                     "nothing that could be left out stands between the page of the question and the target {code}",
                     code=found.code)
    return None


def check(survey: Any) -> list[tuple[str, str, Any, Any]]:
    """[(severity, message, item id, block id)] for the pre-launch check: rules without effect."""
    out: list[tuple[str, str, Any, Any]] = []
    for block in survey.blocks:
        for item in block.items:
            for rule in stored(item):
                problem = _problem(item, rule)
                if problem:
                    out.append(("warning", de_en("{code}, Sprung „{rule}“ ist ohne Wirkung: {problem}.",
                                                 "{code}, jump “{rule}” has no effect: {problem}.", code=item.code,
                                                 rule=rule_text(item, rule, shown=True), problem=problem), item.id, block.id))
    return out


def referring(survey: Any, item_id: Any) -> list[Any]:
    """The questions of `survey` with a jump to the question `item_id` (deleting it leaves the jump without effect)."""
    return [i for b in survey.blocks for i in b.items
            if i.id != item_id and any(r.get("to") == item_id for r in stored(i))]


def labels(survey: Any, lang: str | None = None) -> tuple[dict[Any, tuple[str, str]], dict[Any, str]]:
    """The labels of the questionnaire page: ({item id: (codes of the filter questions, when it is left out)},
    {item id of a filter question: its rules in words})."""
    skipped: dict[Any, tuple[str, str]]
    jumping: dict[Any, str]
    skipped, jumping = {}, {}
    for block in survey.blocks:
        found_here = spans(block)
        for source in dict.fromkeys(s for s, _, _ in found_here):
            jumping[source.id] = "; ".join(rule_texts(source, lang, shown=True))
        for item in block.items if found_here else ():
            found = over(item)
            if found:
                skipped[item.id] = (", ".join(dict.fromkeys(s.code for s, _ in found)), skip_text(item, lang, shown=True))
    return skipped, jumping


# --- copies and files ----------------------------------------------------------------------------------------------


def remap(config: dict[str, Any] | None, twin: Callable[[int], Any]) -> tuple[dict[str, Any] | None, bool]:
    """(config, dropped) for a copy of the question: the jumps go to the questions of the copy (twin(old id) -> new id
    or None); a jump to a question that did not come along is dropped, dropped is then True."""
    rules = (config or {}).get(KEY)
    if not isinstance(rules, list):
        return config, False
    out: list[dict[str, Any]] = []
    for rule in rules:
        to = rule.get("to")
        new = twin(to) if isinstance(to, int) else to
        if new is not None or to is None:
            out.append({**rule, "to": new})
    return {**without(config)[0], **({KEY: out} if out else {})}, len(out) < len(rules)


def without(config: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    """(config, had one) for a copy of the question alone in another survey: nothing to jump over there."""
    return {k: v for k, v in (config or {}).items() if k != KEY}, bool((config or {}).get(KEY))


def r_jump(value: Any) -> list[dict[str, Any]]:
    """Rule for a survey file: the jumps as the editor stores them."""
    from app.items.base import Unfit

    if not isinstance(value, list) or len(value) > MAX_RULES:
        raise Unfit
    out: list[dict[str, Any]] = []
    for rule in value:
        if not isinstance(rule, dict) or set(rule) - {"op", "value", "to"}:
            raise Unfit
        op, text, to = rule.get("op"), rule.get("value", ""), rule.get("to")
        if op not in OPS or not isinstance(text, str) or len(text) > 200:
            raise Unfit
        if isinstance(to, bool) or not (to is None or to == END or isinstance(to, int)):
            raise Unfit
        out.append({"op": op, "value": text, "to": to})
    return out
