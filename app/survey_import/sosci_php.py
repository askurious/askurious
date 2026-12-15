"""The frequent patterns of SoSci Survey's PHP code on a page, read as steps the translator can take over.

SoSci Survey filters with PHP inside the questionnaire (`<php>` on a page). Read are: `question('A101')` and
`text('label')` (an element shown here), `goToPage('P')` and `setNextPage('P')` (a jump), `if (…) { … } elseif (…)
{ … } else { … }` around these with conditions of `value('A101') == 2`, `!=`, `<`, `>`, `and`/`or` and `!`, and the
shuffled page order `$pages = array('P1', 'P2'); shuffle($pages); setPageOrder($pages, …)`. Comments, `debug()`,
`registerVariable()` and `option()` change nothing a participant answers and are passed over. Everything else stays
as it is written and becomes a comment on the page (`Step.kind == "rest"`).
"""
import re
from dataclasses import dataclass, field

from app.survey_import.conditions import Cond, Leaf, Unsupported, combine, negate, parse

MAX_CODE = 50_000  # characters of the code of one page that are read; longer code is kept as it is
_COMMENTS = re.compile(r"/\*.*?\*/|(?<![:\"'\w])//[^\n]*|^\s*#[^\n]*", re.S | re.M)
_CALL = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_ARG = re.compile(r"""^\s*(?:'([^'\\]*)'|"([^"\\]*)")\s*$""")
_QUIET = ("debug", "registervariable", "option", "buttonhide", "pagestop")
_ARRAY = re.compile(r"""\$(\w+)\s*=\s*(?:array\s*\(|\[)([^)\]]*)[)\]]\s*;""", re.I)


@dataclass
class Step:
    """kind: "question" | "text" (name: the element), "jump" (name: the page), "switch" (name: the random generator,
    cases {code: [Step]}), "order" (pages, shuffled), "rest" (text: the code as written). cond: shown only if it holds."""

    kind: str
    name: str = ""
    cond: Cond | None = None
    cond_text: str = ""
    cases: dict[str, list["Step"]] = field(default_factory=dict)
    pages: list[str] = field(default_factory=list)
    text: str = ""
    fallback: list["Step"] = field(default_factory=list)  # a switch as steps with conditions (no random generator)


def _closing(text: str, start: int, opening: str, closing: str) -> int:
    """The index of the bracket that closes the one at `start` (strings skipped), or -1."""
    depth, quote, n = 0, "", start
    while n < len(text):
        char = text[n]
        if quote:
            if char == "\\":
                n += 1
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return n
        n += 1
    return -1


def _value(args: list[str]) -> str:
    if not args:
        raise Unsupported("value")
    return args[0]


def condition(text: str) -> Cond:
    """A condition of PHP in SoSci Survey: value('A101') compared with a number or a text."""
    return parse(text, lambda name: None if name.startswith("$") else name, {"value": _value})


class _Reader:
    def __init__(self, code: str) -> None:
        self.code = _COMMENTS.sub("", code)
        self.pos = 0
        self.arrays = {m.group(1): [_arg(a) for a in m.group(2).split(",") if _arg(a)] for m in _ARRAY.finditer(self.code)}
        self.shuffled = set(re.findall(r"shuffle\s*\(\s*\$(\w+)\s*\)", self.code))

    def rest(self) -> str:
        return self.code[self.pos:].strip()

    def statements(self, end: int) -> list[Step]:
        out: list[Step] = []
        while True:
            while self.pos < end and self.code[self.pos] in " \t\r\n;":
                self.pos += 1
            if self.pos >= end:
                return out
            out.append(self.statement(end))

    def statement(self, end: int) -> Step:
        start = self.pos
        if re.match(r"if\s*\(", self.code[self.pos:end]):
            return self.branches(end, start)
        m = _CALL.match(self.code, self.pos, end)
        if m is not None:
            close = _closing(self.code, m.end() - 1, "(", ")")
            semi = self.code.find(";", close, end) if close > 0 else -1
            if close > 0 and semi > 0 and not self.code[close + 1:semi].strip():
                self.pos = semi + 1
                return self.call(m.group(1).lower(), self.code[m.end():close], self.code[start:semi + 1])
        return self.skip(end, start)

    def skip(self, end: int, start: int) -> Step:
        """A statement this reader does not know: up to its ";" or its closing brace, kept as written."""
        n, depth = self.pos, 0
        while n < end:
            char = self.code[n]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth <= 0:
                    n += 1
                    break
            elif char == ";" and depth == 0:
                n += 1
                break
            n += 1
        self.pos = n
        return Step("rest", text=self.code[start:n].strip())

    def call(self, name: str, args: str, raw: str) -> Step:
        parts = [_arg(a) for a in _split(args)]
        if name in ("question", "text") and parts and parts[0]:
            return Step(name, parts[0])
        if name in ("gotopage", "setnextpage") and parts and parts[0]:
            return Step("jump", parts[0])
        if name == "setpageorder":
            variable = re.match(r"\s*\$(\w+)", args)
            if variable and variable.group(1) in self.arrays and variable.group(1) in self.shuffled:
                return Step("order", pages=self.arrays[variable.group(1)])
            return Step("rest", text=raw)
        if name in _QUIET:
            return Step("quiet", text=raw)
        return Step("rest", text=raw)

    def body(self, end: int) -> list[Step]:
        while self.pos < end and self.code[self.pos] in " \t\r\n":
            self.pos += 1
        if self.pos < end and self.code[self.pos] == "{":
            close = _closing(self.code, self.pos, "{", "}")
            if close < 0:
                raise Unsupported("brace")
            self.pos += 1
            found = self.statements(close)
            self.pos = close + 1
            return found
        return [self.statement(end)]

    def branches(self, end: int, start: int) -> Step:
        """An if with its elseif and else: a switch over a random generator, or each part a condition of its steps."""
        cases: list[tuple[str, list[Step]]] = []
        while True:
            open_ = self.code.index("(", self.pos)
            close = _closing(self.code, open_, "(", ")")
            if close < 0:
                raise Unsupported("bracket")
            text = self.code[open_ + 1:close]
            self.pos = close + 1
            cases.append((text, self.body(end)))
            follow = re.match(r"\s*(?:else\s*if|elseif)\s*(?=\()", self.code[self.pos:end])
            if follow:
                self.pos += follow.end()
                continue
            other = re.match(r"\s*else\b", self.code[self.pos:end])
            if other:
                self.pos += other.end()
                cases.append(("", self.body(end)))
            return self.decide(cases, self.code[start:self.pos].strip())

    def decide(self, cases: list[tuple[str, list[Step]]], raw: str) -> Step:
        try:
            conds = [condition(text) if text else None for text, _ in cases]
        except Unsupported:
            return Step("rest", text=raw)
        if any(s.kind not in ("question", "text", "jump", "quiet") for _, steps in cases for s in steps):
            return Step("rest", text=raw)
        out = Step("group")
        before: list[Cond] = []
        for (text, steps), cond in zip(cases, conds, strict=True):
            own = combine("all", [negate(c) for c in before] + ([cond] if cond is not None else []))
            for step in steps:
                if step.kind != "quiet":
                    out.cases.setdefault("", []).append(Step(step.kind, step.name, own, text or "else"))
            if cond is not None:
                before.append(cond)
        jumps = any(s.kind == "jump" for _, steps in cases for s in steps)
        switch = None if jumps else _switch(conds, cases)
        if switch is not None:
            switch.fallback = out.cases.get("", [])
            return switch
        return out


def _switch(conds: list[Cond | None], cases: list[tuple[str, list[Step]]]) -> Step | None:
    """value('RG01') == 1 … elseif == 2 …: a random generator's cases; None if the conditions are of another kind."""
    named = [c for c in conds if c is not None]
    if not named or not all(isinstance(c, Leaf) and c.op == "eq" for c in named):
        return None
    if len({c.var for c in named if isinstance(c, Leaf)}) != 1:
        return None
    first = named[0]
    out = Step("switch", first.var if isinstance(first, Leaf) else "")
    for cond, (_, steps) in zip(conds, cases, strict=True):
        key = cond.value if isinstance(cond, Leaf) else "else"
        out.cases[key] = [s for s in steps if s.kind in ("question", "text")]
    return out


def _arg(text: str) -> str:
    m = _ARG.match(text)
    return (m.group(1) if m.group(1) is not None else m.group(2)) if m else ""


def _split(args: str) -> list[str]:
    """The arguments of a call, split at the commas outside strings and brackets."""
    out, depth, quote, current = [], 0, "", ""
    for char in args:
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char == "," and depth == 0:
            out.append(current)
            current = ""
            continue
        current += char
    return out + [current] if current.strip() else out


def read(code: str) -> list[Step]:
    """The steps of a page's PHP code, in order; what is not read stays one step "rest" with its text."""
    if len(code) > MAX_CODE:
        return [Step("rest", text=code[:2000] + " …")]
    reader = _Reader(code)
    try:
        steps = reader.statements(len(reader.code))
    except (Unsupported, ValueError):
        return [Step("rest", text=reader.code.strip())]
    out: list[Step] = []
    for step in steps:
        if step.kind == "group":
            out.extend(step.cases.get("", []))
        elif step.kind != "quiet":
            out.append(step)
    return out
