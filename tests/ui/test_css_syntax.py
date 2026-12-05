"""Every style sheet holds only whole rules (UX evaluation 2026-12-04, E27).

Moving rules between sheets and removing unused ones had left declarations without a selector and a lone "}" in
app.css, and a cut-off rule and a lost "@media (prefers-reduced-motion: no-preference) {" in css/public.css. A
browser reads such a remainder together with the next selector as one invalid rule and drops that rule too, so
nothing on the page says it is missing. This test reads the braces of every sheet: a "}" with nothing open, a
declaration outside of a rule and a block left open are refused, with the line."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"
GROUPS = ("@media", "@supports", "@layer", "@container")  # at-rules whose block holds rules, not declarations


def _blank(match):
    return re.sub(r"[^\n]", " ", match.group(0))


def problems(text):
    """(line, message) for each break in the structure of the style sheet [text]."""
    text = re.sub(r"/\*.*?\*/", _blank, text, flags=re.S)
    text = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', _blank, text)
    out, stack, seg = [], [], 0

    def line(i):
        return text.count("\n", 0, i) + 1

    def first(i, j):  # the first character of the segment text[i:j] that is not blank
        part = text[i:j]
        return i + len(part) - len(part.lstrip())

    for i, c in enumerate(text):
        among_rules = not stack or stack[-1] == "group"
        if c == "{":
            prelude = text[seg:i].strip()
            if among_rules and ";" in prelude:
                out.append((line(first(seg, i)), "declaration outside of a rule: " + prelude[:60]))
            stack.append("group" if among_rules and prelude.startswith(GROUPS) else "block")
            seg = i + 1
        elif c == "}":
            if stack:
                stack.pop()
            else:
                out.append((line(i), "a } with no rule open"))
            seg = i + 1
        elif c == ";":
            statement = text[seg:i].strip()
            if among_rules and statement and not statement.startswith("@"):
                out.append((line(first(seg, i)), "declaration outside of a rule: " + statement[:60]))
            seg = i + 1
    if stack:
        out.append((line(len(text)), f"{len(stack)} rule(s) not closed at the end"))
    elif text[seg:].strip():
        out.append((line(first(seg, len(text))), "text after the last rule: " + text[seg:].strip()[:60]))
    return out


def test_every_sheet_holds_only_whole_rules():
    found = []
    for path in sorted(STATIC.rglob("*.css")):
        found += [f"{path.relative_to(STATIC).as_posix()}:{n}: {msg}" for n, msg in problems(path.read_text(encoding="utf-8"))]
    assert found == []


def test_the_check_finds_what_the_split_left():
    """The three kinds of remainder are found; nested media blocks and strings with braces are fine."""
    assert problems(".a { color: red; }\n  padding: 4px; }\n.b { margin: 0; }") == [
        (2, "declaration outside of a rule: padding: 4px"), (2, "a } with no rule open")]
    assert problems(".a { color: red;\n") == [(2, "1 rule(s) not closed at the end")]
    assert problems('@media (max-width: 9px) { .a { content: "}"; } }\n/* } */') == []
