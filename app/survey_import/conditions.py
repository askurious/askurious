"""The simple conditions of other survey programs: read, turned around and written as conditions of Askurious.

A condition is a tree of `Leaf` (a variable of the foreign file, an operator of flow.OPS, a value) and `Group` (all
or any of its parts). `parse` reads the expressions of LimeSurvey (ExpressionScript: `Q1.NAOK == "A1" and Q2 > 3`,
`!is_empty(Q3)`) and the conditions of SoSci Survey's PHP (`value('A101') == 2 || value('A102') != 1`); Qualtrics
builds the tree itself from its display logic. What these readers do not know (functions, arithmetic, variables of
PHP) raises Unsupported, and the condition is not taken over: the element then says so in a comment.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass

MIRROR = {"eq": "eq", "ne": "ne", "lt": "gt", "gt": "lt", "le": "ge", "ge": "le"}
OPPOSITE = {"eq": "ne", "ne": "eq", "lt": "ge", "ge": "lt", "gt": "le", "le": "gt", "answered": "empty",
            "empty": "answered"}
SYMBOLS = {"==": "eq", "===": "eq", "!=": "ne", "!==": "ne", "<>": "ne", "<": "lt", ">": "gt", "<=": "le", ">=": "ge",
           "eq": "eq", "ne": "ne", "lt": "lt", "gt": "gt", "le": "le", "ge": "ge"}
MAX_TOKENS = 400  # of one condition: a long one is no simple condition


class Unsupported(ValueError):
    """The condition holds something only the program it comes from understands."""


@dataclass(frozen=True)
class Leaf:
    var: str
    op: str
    value: str = ""


@dataclass(frozen=True)
class Group:
    rule: str  # "all" | "any"
    parts: tuple["Leaf | Group", ...]


Cond = Leaf | Group
ALWAYS = Group("all", ())  # a condition that always holds ("1", "true"): no condition


def negate(cond: Cond) -> Cond:
    """The condition that holds exactly when `cond` does not."""
    if isinstance(cond, Leaf):
        return Leaf(cond.var, OPPOSITE[cond.op], cond.value)
    if not cond.parts:
        raise Unsupported("never")
    return Group("any" if cond.rule == "all" else "all", tuple(negate(p) for p in cond.parts))


def combine(rule: str, parts: list[Cond]) -> Cond:
    """A group without the parts that always hold, flattened where its parts have the same rule."""
    flat: list[Cond] = []
    for part in parts:
        if part == ALWAYS:
            if rule == "any":
                return ALWAYS
            continue
        if isinstance(part, Group) and part.rule == rule:
            flat.extend(part.parts)
        else:
            flat.append(part)
    if not flat:
        return ALWAYS
    return flat[0] if len(flat) == 1 else Group(rule, tuple(flat))


def leaves(cond: Cond) -> list[Leaf]:
    if isinstance(cond, Leaf):
        return [cond]
    return [leaf for part in cond.parts for leaf in leaves(part)]


# --- reading an expression ------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(?P<num>-?\d+(?:\.\d+)?)|"""
                    r"""(?P<op>===|!==|==|!=|<>|<=|>=|&&|\|\||[<>!(),])|(?P<name>\$?[A-Za-z_][A-Za-z0-9_.]*))""")
_WORDS = {"and": "&&", "or": "||", "not": "!", "AND": "&&", "OR": "||", "NOT": "!"}


def _tokens(text: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if m is None or m.end() == pos:
            raise Unsupported(text[pos:pos + 20])
        kind = m.lastgroup or ""
        value = m.group(kind)
        if kind == "name" and value in _WORDS:
            kind, value = "op", _WORDS[value]
        elif kind == "name" and value in SYMBOLS:
            kind = "op"
        elif kind == "str":
            value = re.sub(r"\\(.)", r"\1", value[1:-1])
        out.append((kind, value))
        pos = m.end()
        if len(out) > MAX_TOKENS:
            raise Unsupported("long")
    return out


class _Reader:
    """A recursive descent over the tokens: or, and, not, comparison, atom."""

    def __init__(self, tokens: list[tuple[str, str]], name: Callable[[str], str | None],
                 calls: dict[str, Callable[[list[str]], "Cond | str"]]) -> None:
        self.tokens, self.pos, self.name, self.calls = tokens, 0, name, calls

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        token = self.peek()
        if token is None or (value is not None and token[1] != value):
            raise Unsupported("syntax")
        self.pos += 1
        return token

    def either(self) -> Cond:
        parts = [self.both()]
        while self.peek() == ("op", "||"):
            self.take()
            parts.append(self.both())
        return combine("any", parts)

    def both(self) -> Cond:
        parts = [self.unary()]
        while self.peek() == ("op", "&&"):
            self.take()
            parts.append(self.unary())
        return combine("all", parts)

    def unary(self) -> Cond:
        if self.peek() == ("op", "!"):
            self.take()
            return negate(self.unary())
        return self.comparison()

    def comparison(self) -> Cond:
        left = self.atom()
        token = self.peek()
        if token is not None and token[0] == "op" and token[1] in SYMBOLS:
            self.take()
            right = self.atom()
            return _compare(left, SYMBOLS[token[1]], right)
        if isinstance(left, (Leaf, Group)):
            return left
        if left in ("1", "true", "TRUE", "True"):
            return ALWAYS
        if left.startswith("@"):
            return Leaf(left[1:], "answered")
        raise Unsupported(left)

    def atom(self) -> "Cond | str":
        """A condition (in brackets, or a function that is one), "@name" for a variable, or a literal."""
        kind, value = self.take()
        if (kind, value) == ("op", "("):
            inner = self.either()
            self.take(")")
            return inner
        if kind == "name" and self.peek() == ("op", "("):
            return self.call(value)
        if kind == "name":
            found = self.name(value)
            if found is None:
                raise Unsupported(value)
            return "@" + found
        if kind in ("str", "num"):
            return value
        raise Unsupported(value)

    def call(self, function: str) -> "Cond | str":
        self.take("(")
        args: list[str] = []
        while self.peek() != ("op", ")"):
            kind, value = self.take()
            if kind not in ("str", "num", "name"):
                raise Unsupported(function)
            args.append(value)
            if self.peek() == ("op", ","):
                self.take()
        self.take(")")
        handle = self.calls.get(function.lower())
        if handle is None:
            raise Unsupported(function)
        found = handle(args)
        if isinstance(found, str) and not found.startswith("@"):
            name = self.name(found)
            if name is None:
                raise Unsupported(found)
            return "@" + name
        return found


def _compare(left: "Cond | str", op: str, right: "Cond | str") -> Cond:
    if isinstance(left, str) and left.startswith("@") and isinstance(right, str) and not right.startswith("@"):
        return Leaf(left[1:], op, right)
    if isinstance(right, str) and right.startswith("@") and isinstance(left, str) and not left.startswith("@"):
        return Leaf(right[1:], MIRROR[op], left)
    raise Unsupported("comparison")


def parse(text: str, name: Callable[[str], str | None],
          calls: dict[str, Callable[[list[str]], "Cond | str"]] | None = None) -> Cond:
    """The condition `text`; `name` turns a variable as written into the name the translator knows it by (None:
    not one), `calls` reads the functions the program allows in a condition (a condition, or a variable's name).
    Raises Unsupported for anything else."""
    tokens = _tokens(text)
    if not tokens:
        return ALWAYS
    reader = _Reader(tokens, name, calls or {})
    cond = reader.either()
    if reader.peek() is not None:
        raise Unsupported("rest")
    return cond
