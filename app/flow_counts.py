"""Key figures of a flow (the editor and the flow page, design.stats; the survey material, study_material).

- `combinations`: the experimental conditions, what the randomisations assign. The levels of one randomisation are
  alternatives (added), independent randomisations multiply; the order in which drawn blocks are shown gives no new
  condition, it only balances order effects (`rotations`).
- `courses`: the different sequences of blocks a person can go through. Levels are added, an order of the blocks
  shown counts, and the conditions are read together where they ask the same single-choice question: "ja" and
  "nein" exclude each other, and a condition that repeats the one it lies in changes nothing. Conditions on
  different questions count as independent, so the number stays an upper bound there.
- `real_branches`: the conditions that can turn out either way for a person who reaches them.

Loops (micro-scenarios) run for everyone and the order of questions or statements inside a block is not counted:
neither changes which blocks someone sees.
"""

import itertools
import json
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

# no import of the app: flow.py reaches half the app inside functions; design.stats passes flow.holds
Node = dict[str, Any]
Holds = Callable[[Any, dict[Any, Any]], bool]  # flow.holds: whether a condition holds for these answers
GROUPS = ("rand", "branch", "loop", "else")  # flow.GROUPS
Courses = dict[frozenset[tuple[str, bool]], int]  # {the conditions a course met and how: number of courses}

LIMIT = 10_000  # subsets of a randomisation, or kinds of courses, beyond which the count turns to an upper bound
SCENARIOS = 512  # combinations of answers to the deciding questions tried at most
OPS = ("eq", "ne", "in", "nin", "answered", "empty")  # what a condition on a single choice can ask


class _TooMany(Exception):
    """Too many kinds of courses to keep apart: the count is taken again with every condition independent."""


def combinations(node: Node) -> int:
    """How many assignments the randomisations under a node can give together: independent ones multiply, the levels of
    one are alternatives. Behind a condition a randomisation counts as if reached, so this is the number of
    assignments, not of paths a person can take (concept 5.1, settled here). It says as much as
    `study_material.assignments` yields, without listing them. k of n with levels that hold randomisations and very
    many subsets: an upper bound."""
    children = node.get("children") or []
    if node.get("t") != "rand":
        return math.prod(combinations(child) for child in children)
    if not children:
        return 1
    inner = [combinations(child) for child in children]
    k = _drawn(node)
    if k == 1:
        return sum(inner)
    subsets = math.comb(len(children), k)
    if max(inner) == 1 or subsets > LIMIT:
        return subsets * max(inner) ** k
    return sum(math.prod(subset) for subset in itertools.combinations(inner, k))


def rotations(tree: Node) -> list[tuple[str, int]]:
    """The randomisations that show their drawn blocks in random order, each with the number of orders that gives:
    [(variable name, orders)]. Only counterbalancing, no condition to compare."""
    out = []
    for node in _walk(tree):
        if node["t"] == "rand" and node.get("shuffle") and node.get("children"):
            k = _drawn(node)
            if k > 1:
                out.append((node.get("code") or "", math.factorial(k)))
    return out


def real_branches(tree: Node) -> int:
    """The conditions of the flow that can turn out either way for whoever reaches them: one that repeats a condition
    it lies in (to label a part of the flow, say) always holds there and does not count."""
    def count(node: Node, around: frozenset[str]) -> int:
        found = 0
        if node["t"] == "branch":
            key = _key(node.get("cond"))
            found, around = int(key not in around), around | {key}
        return found + sum(count(child, around) for child in node.get("children") or [])

    return count(tree, frozenset())


def single_choices(survey: Any) -> dict[Any, list[str | None]]:
    """{question id: the answers it can have} for the single-choice questions of a survey, the conditions `courses`
    reads together; None stands for no answer where the question may be left out."""
    out: dict[Any, list[str | None]] = {}
    for block in survey.blocks:
        for item in block.items:
            if item.kind.key == "single_choice":
                codes = [str(o.get("code")) for o in (item.config or {}).get("options") or [] if o.get("code") is not None]
                out[item.id] = [*codes, *([] if item.required else [None])]
    return out


def courses(tree: Node, choices: Mapping[Any, Sequence[str | None]], holds: Holds) -> int:
    """How many different sequences of blocks the flow allows (see the module's docstring). choices: `single_choices`;
    holds: flow.holds."""
    deciding = _deciding(tree, choices, holds)
    if math.prod(len(c) for c in deciding.values()) > SCENARIOS:
        deciding = {}
    try:
        found: Courses = {}
        for answers in _scenarios(deciding):
            found.update(_Count(answers, set(deciding), holds).node(tree))  # the same conditions met: the same courses
    except _TooMany:
        found = _Count({}, set(), holds).node(tree)
    return sum(found.values())


# --- the parts -------------------------------------------------------------------------------------------------------


def _walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.get("children") or []:
        yield from _walk(child)


def _parts(cond: Any) -> list[Node]:
    """The single conditions of a condition (flow.parts)."""
    if isinstance(cond, dict) and isinstance(cond.get("conds"), list):
        return [c for c in cond["conds"] if isinstance(c, dict)]
    return [cond] if isinstance(cond, dict) else []


def _drawn(node: Node) -> int:
    return min(max(int(node.get("k") or 1), 1), len(node.get("children") or []))


def _key(cond: Any) -> str:
    return json.dumps(cond, sort_keys=True, default=str)


def _asks(part: Node, choices: Mapping[Any, Sequence[str | None]]) -> bool:
    return part.get("item") in choices and part.get("op", "eq") in OPS


def _deciding(tree: Node, choices: Mapping[Any, Sequence[str | None]], holds: Holds) -> dict[Any, list[str | None]]:
    """{question: one answer for each way the conditions of the flow can read it}: answers that every condition on the
    question treats alike stand for each other."""
    parts: dict[Any, list[Node]] = {}
    for node in _walk(tree):
        if node["t"] == "branch":
            found = _parts(node.get("cond"))
            if found and all(_asks(p, choices) for p in found):
                for p in found:
                    parts.setdefault(p["item"], []).append(p)
    out: dict[Any, list[str | None]] = {}
    for item, asked in parts.items():
        kinds: dict[tuple[bool, ...], str | None] = {}
        for answer in choices[item]:
            given = {} if answer is None else {item: answer}
            kinds.setdefault(tuple(holds(p, given) for p in asked), answer)
        out[item] = list(kinds.values())
    return out


def _scenarios(deciding: Mapping[Any, Sequence[str | None]]) -> Iterator[dict[Any, str]]:
    items = list(deciding)
    for values in itertools.product(*(deciding[i] for i in items)):
        yield {item: value for item, value in zip(items, values, strict=True) if value is not None}


def _times(a: Courses, b: Courses) -> Courses:
    out: Courses = {}
    for ka, na in a.items():
        for kb, nb in b.items():
            out[ka | kb] = out.get(ka | kb, 0) + na * nb
    if len(out) > LIMIT:
        raise _TooMany
    return out


def _plus(*found: Courses) -> Courses:
    out: Courses = {}
    for part in found:
        for key, n in part.items():
            out[key] = out.get(key, 0) + n
    return out


def _scaled(found: Courses, factor: int) -> Courses:
    return {key: n * factor for key, n in found.items()}


def _shows(node: Node) -> bool:
    """Whether anything under the node can be seen (a block or an end)."""
    return any(n["t"] in ("block", "end") for n in _walk(node))


ONE: Courses = {frozenset(): 1}


class _Count:
    """The courses under a node for one combination of answers to the deciding questions."""

    def __init__(self, answers: Mapping[Any, str], deciding: set[Any], holds: Holds):
        self.answers, self.deciding, self.holds = answers, deciding, holds

    def node(self, node: Node) -> Courses:
        if node["t"] == "rand":
            return self.rand(node)
        return self.sequence(node.get("children") or [])

    def sequence(self, children: Sequence[Node]) -> Courses:
        found = ONE
        for i, child in enumerate(children):
            if child["t"] == "else":
                continue  # taken with its condition
            if child["t"] == "branch":
                after = children[i + 1] if i + 1 < len(children) else None
                other = after if after and after["t"] == "else" and after.get("of") == child.get("id") else None
                found = _times(found, self.branch(child, other))
            elif child.get("children") or child["t"] in GROUPS:
                found = _times(found, self.node(child))
        return found

    def branch(self, node: Node, other: Node | None) -> Courses:
        if not _shows(node) and not (other and _shows(other)):
            return ONE
        inside = self.sequence(node.get("children") or [])
        outside = self.sequence(other.get("children") or []) if other else ONE
        cond = node.get("cond")
        parts = _parts(cond)
        if not parts or not all(p.get("item") in self.deciding and p.get("op", "eq") in OPS for p in parts):
            return _plus(inside, outside)  # either way
        holds = self.holds(cond, dict(self.answers))
        mark = frozenset({(str(node.get("id")), holds)})
        return _times({mark: 1}, inside if holds else outside)

    def rand(self, node: Node) -> Courses:
        children = node.get("children") or []
        if not children:
            return ONE
        inner = [self.sequence([child]) for child in children]  # a level: a block, a group or a condition
        k = _drawn(node)
        orders = math.factorial(k) if node.get("shuffle") else 1
        if k == 1:
            return _plus(*inner)
        subsets = math.comb(len(children), k)
        if subsets > LIMIT:
            if any(set(i) != {frozenset()} for i in inner):
                raise _TooMany
            return {frozenset(): subsets * max(i[frozenset()] for i in inner) ** k * orders}
        found: Courses = {}
        for picked in itertools.combinations(inner, k):
            one = ONE
            for part in picked:
                one = _times(one, part)
            found = _plus(found, one)
        return _scaled(found, orders)
