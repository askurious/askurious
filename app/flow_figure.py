"""The flow of a survey as a drawing: the page "Ablauf auf einen Blick" of the survey material (app/study_material.py;
Ralf 2026-12-18, E1–E9: "Abläufe des Fragebogens grafisch intuitiv darstellen").

`outline` turns the flow (app/flow.py) into the boxes of the drawing: a block with its pages, elements and the numbers
of its questions in parts 1 and 2 (E2); a condition with its two ways, "ja" and "sonst"; a randomisation with one
column per level in the letter and colour of part 3; a loop as a frame round its blocks; ends, quota calculations,
external sections and web services as marks on the line. Display logic of single elements is only counted at its
block (E3): the conditions themselves stand beside the element in part 2.

`Figure` draws the outline with reportlab's own shapes, as vectors, without a new dependency, as a flowable that goes
on over as many pages as it needs, cut between two steps of the outermost line (E5). No text is smaller than MIN_PT:
a randomisation of more than MAX_SIDE levels, or one whose columns would be too narrow, lists its levels one below the
other, each as one box; a step taller than a page is drawn the same way. A box of a block links to the block in
part 2 (E6, `anchor` there). The PDF of one variant greys what that variant does not show (E9).

`share` and `grid` serve the table of the variants for two or more randomisations (E4)."""
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from fractions import Fraction
from typing import Any

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Polygon, Rect
from reportlab.lib.colors import HexColor, white
from reportlab.platypus import Flowable

from app import pdf_fonts

Node = dict[str, Any]  # a node of the flow
Box = dict[str, Any]  # a node of the outline
Say = Callable[[str, str], str]  # (German, English) -> the text in the reader's language

MIN_PT = 7.0  # no text of the drawing is smaller (E5)
MAX_SIDE = 4  # levels side by side at most, as the columns of part 3 (study_conditions.MAX_COLUMNS)
BOX_W = 176.0  # pt: width of a box of a block
MIN_W = 92.0  # pt: a column narrower than this lists its levels one below the other
GAP_Y = 12.0  # pt between two steps
GAP_X = 10.0  # pt between two columns
BOX_H = 33.0  # pt: a box of a block, without the line of its display logic
LOGIC_H = 10.0  # pt: that line
MARK_H = 19.0  # pt: an end, a quota, a pill
HEAD_H = 18.0  # pt: the head of a condition or randomisation
TAG_H = 13.0  # pt: the tag above a column
JOIN_H = 14.0  # pt: below the columns to the line where they meet
ROW_H = 26.0  # pt: one level in a list
LOOP_HEAD = 27.0  # pt: name and rows of a loop above its blocks
PAD = 9.0  # pt: inside a loop's frame
GREY = "#b9bcc3"  # what the variant does not show
LINE = "#8a909c"
BLOCK_BG = "#f3f4f6"
BLOCK_LINE = "#c9cdd4"
ANCHOR = "block-{id}"  # the name of a block's place in part 2


# --- the outline ------------------------------------------------------------------------------------------------


def _span(numbers: Sequence[int], say: Say) -> str:
    if not numbers:
        return ""
    low, high = min(numbers), max(numbers)
    return say("Nr. {a}", "No. {a}").format(a=low) if low == high else say("Nr. {a}–{b}", "No. {a}–{b}").format(a=low, b=high)


def _count(n: int, one: tuple[str, str], many: tuple[str, str], say: Say) -> str:
    return (say(*one) if n == 1 else say(*many)).format(n=n)


def _block(block: Any, numbers: Mapping[Any, int], has_logic: Callable[[Any], bool], say: Say,
           title: Callable[[Any], str]) -> Box:
    shown = [i for i in block.items if not (i.kind.breaks_page or i.kind.computed)]
    nums = sorted(numbers[i.id] for i in block.items if i.id in numbers)
    logic = sum(1 for i in shown if has_logic(i))
    meta = [_count(len(block.pages()), ("{n} Seite", "{n} page"), ("{n} Seiten", "{n} pages"), say),
            _count(len(shown), ("{n} Element", "{n} element"), ("{n} Elemente", "{n} elements"), say)]
    return {"k": "block", "id": block.id, "title": title(block) or f"Block {block.id}",
            "meta": " · ".join(meta + ([_span(nums, say)] if nums else [])), "parts": meta + ([_span(nums, say)] if nums else []),
            "span": _span(nums, say), "nums": nums, "pages": len(block.pages()),
            "logic": _count(logic, ("{n} Element mit Anzeigelogik", "{n} element with display logic"),
                            ("{n} Elemente mit Anzeigelogik", "{n} elements with display logic"), say) if logic else ""}


class Words:
    """What the drawing says of the survey, worked out by the material (app/study_material.py), so that this module
    needs no other part of the app: numbers {item id: its number in parts 1 and 2}; has_logic(item): the element has
    display logic; title(block); condition(cond): a condition of the flow in words; end(node): (the triggers of an end,
    everybody who reaches it leaves there); level_name(randomisation, i): the name of a level, as part 3 gives it."""

    def __init__(self, say: Say, numbers: Mapping[Any, int], has_logic: Callable[[Any], bool], title: Callable[[Any], str],
                 condition: Callable[[Mapping[str, Any]], str], end: Callable[[Node], tuple[str, bool]],
                 level_name: Callable[[Node, int], str]) -> None:
        self.say, self.numbers, self.has_logic, self.title = say, numbers, has_logic, title
        self.condition, self.end, self.level_name = condition, end, level_name


def outline(tree: Node, blocks_of_survey: Sequence[Any], words: Words) -> Box:
    """The boxes of the drawing, from the flow (flow.tree) and the blocks of a survey: {"k": "seq", "items": [...]}.
    Blocks the flow does not name come last, as in the parts; a block without elements shows nothing."""
    say, numbers, has_logic, title, level_name = words.say, words.numbers, words.has_logic, words.title, words.level_name
    blocks = {b.id: b for b in blocks_of_survey}
    named: set[Any] = set()

    def seq(children: Sequence[Node]) -> Box:
        items: list[Box] = []
        skip: set[Any] = set()
        for n, child in enumerate(children):
            if child.get("id") in skip:
                continue
            kind = child.get("t")
            if kind == "block":
                named.add(child.get("block"))
                if child.get("block") in blocks and blocks[child["block"]].items:  # an empty block shows nothing
                    items.append(_block(blocks[child["block"]], numbers, has_logic, say, title))
            elif kind == "branch":
                other = next((c for c in children[n + 1:n + 2] if c.get("t") == "else" and c.get("of") == child.get("id")), None)
                if other:
                    skip.add(other.get("id"))
                text = words.condition(child.get("cond") or {})
                items.append({"k": "decide", "kind": "branch", "label": say("Wenn ", "If ") + text, "arms": [
                    {"tag": say("ja", "yes"), "body": seq(child.get("children") or [])},
                    {"tag": say("sonst", "otherwise"), "body": seq(other.get("children") or []) if other else None}]})
            elif kind == "else":  # an "else" without its condition before it
                items += seq(child.get("children") or [])["items"]
            elif kind == "rand":
                items.append(_rand(child, seq, say, level_name))
            elif kind == "loop":
                items.append({"k": "loop", "label": say("Schleife „{name}“", "Loop “{name}”").format(
                    name=child.get("name") or child.get("code")), "meta": loop_meta(child, say),
                    "body": seq(child.get("children") or [])})
            elif kind == "end":
                names, everybody = words.end(child)
                items.append({"k": "end", "label": say("Ende: ", "End: ") + (names or "-"), "stops": everybody})
            elif kind in MARKS:
                items.append({"k": "mark", "kind": kind, "label": say(*MARKS[kind]).format(
                    name=child.get("name") or child.get("code") or "", code=child.get("code") or "")})
        return {"k": "seq", "items": items}

    def no_empty_split(box: Box) -> Box:  # every survey has a separated section; empty, it says nothing (E12)
        if box["items"] and box["items"][-1].get("kind") == "split":
            box["items"].pop()
        return box

    out = no_empty_split(seq(tree.get("children") or []))
    out["items"] += [_block(b, numbers, has_logic, say, title) for b in blocks_of_survey if b.id not in named and b.items]
    return out


MARKS = {"quota": ("Quotenberechnung", "Quota calculation"),
         "ext": ("Externer Abschnitt „{name}“", "External section “{name}”"),
         "ws": ("Web Service „{code}“", "Web service “{code}”"),
         "split": ("Getrennter Abschnitt (eigener Datensatz)", "Separated section (own data set)")}


def drawing(node: Node, say: Say) -> str:
    """How a randomisation draws, in the same words in the drawing, in part 2 and in part 3 (E3): "1 von 3 je Person,
    ausbalanciert"."""
    children = node.get("children") or []
    n, k = len(children), min(max(node.get("k", 1), 1), max(len(children), 1))
    how = say("ausbalanciert", "balanced") if node.get("balanced", True) else say("rein zufällig", "purely at random")
    text = say("{k} von {n} je Person, {how}", "{k} of {n} per person, {how}").format(k=k, n=n, how=how)
    if k > 1 and node.get("shuffle"):
        text += say(", Reihenfolge zufällig", ", random order")
    return text


def _rand(node: Node, seq: Callable[[Sequence[Node]], Box], say: Say, level_name: Callable[[Node, int], str]) -> Box:
    children = node.get("children") or []
    main = say("Randomisierung {code} „{name}“", "Randomisation {code} “{name}”").format(
        code=node.get("code"), name=node.get("name") or node.get("code"))
    return {"k": "decide", "kind": "rand", "id": node.get("id"), "label": f"{main}: {drawing(node, say)}", "main": main,
            "sub": drawing(node, say), "arms": [
        {"tag": f"{_letter(i)} {level_name(node, i)}", "level": i, "body": seq([child])} for i, child in enumerate(children)]}


def _letter(i: int) -> str:
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[i] if i < 26 else str(i + 1)


def loop_meta(node: Node, say: Say) -> str:
    """How many rows of a loop a person gets and in which order, in the drawing and in part 2 (E4)."""
    rows = len(node.get("rows") or [])
    mode = node.get("mode") or "all"
    if mode == "k":
        text = say("{k} von {n} Zeilen je Person", "{k} of {n} rows per person").format(k=node.get("k", 1), n=rows)
    elif mode == "level":
        text = say("eine Zeile je Stufe, {n} Zeilen", "one row per level, {n} rows").format(n=rows)
    else:
        text = say("alle {n} Zeilen", "all {n} rows").format(n=rows)
    return text + (say(", zufällige Reihenfolge", ", random order") if node.get("order") == "random" else "")


def blocks_in(box: Box | None) -> list[Box]:
    """The boxes of blocks under a box, in their order."""
    if not box:
        return []
    if box["k"] == "block":
        return [box]
    if box["k"] == "seq":
        return [b for item in box["items"] for b in blocks_in(item)]
    if box["k"] == "loop":
        return blocks_in(box["body"])
    if box["k"] == "decide":
        return [b for arm in box["arms"] for b in blocks_in(arm.get("body"))]
    return []


def summary(box: Box | None, say: Say) -> str:
    """One line for what a column or a loop holds: "2 Blöcke · 3 Seiten · Nr. 8–15"."""
    found = blocks_in(box)
    if len(found) == 1:
        return found[0]["title"]
    if not found:
        return say("weiter ohne Block", "on without a block")
    nums = [n for b in found for n in b["nums"]]
    parts = [_count(len(found), ("{n} Block", "{n} block"), ("{n} Blöcke", "{n} blocks"), say),
             _count(sum(b["pages"] for b in found), ("{n} Seite", "{n} page"), ("{n} Seiten", "{n} pages"), say)]
    return " · ".join(parts + ([_span(nums, say)] if nums else []))


def stops(box: Box | None) -> bool:
    """Nobody comes out at the foot of this box: its line ends in an end for everybody."""
    if not box:
        return False
    if box["k"] == "end":
        return bool(box["stops"])
    if box["k"] == "seq":
        return any(stops(item) for item in box["items"])
    if box["k"] == "decide":
        return all(stops(arm.get("body")) for arm in box["arms"])
    return False


# --- measuring and drawing ----------------------------------------------------------------------------------------


class Look:
    """The colours of the drawing and the language of its few words of its own: those of part 2 (study_material.colours),
    the levels' colours of part 3, and what the variant of a PDF shows (E9: {randomisation id: indices}, or None)."""

    def __init__(self, palette: Mapping[str, str], levels: Sequence[str], say: Say,
                 chosen: Mapping[Any, Iterable[int]] | None = None, links: bool = False) -> None:
        self.palette, self.levels, self.say, self.links = dict(palette), list(levels), say, links
        self.chosen = {key: set(value) for key, value in chosen.items()} if chosen is not None else None

    def colour(self, key: str, grey: bool) -> Any:
        return HexColor(GREY if grey else self.palette.get(key, self.palette.get("ink", "#1c1c1a")))

    def level(self, i: int, grey: bool) -> Any:
        return HexColor(GREY if grey else self.levels[i % len(self.levels)])


def _tint(colour: Any, share: float = 0.13) -> Any:
    return HexColor("#{:02x}{:02x}{:02x}".format(*(round(255 - (255 - c * 255) * share) for c in colour.rgb())))


def fit(text: str, size: float, width: float, bold: bool = False) -> str:
    """The text cut with "…" where it would run past width."""
    base = pdf_fonts.font(bold=bold)
    if pdf_fonts.width(text, size, base) <= width:
        return text
    while text and pdf_fonts.width(text + "…", size, base) > width:
        text = text[:-1]
    return text.rstrip() + "…"


TITLE_PT, META_PT, HEAD_PT, LINE2_H = 8.5, 7.2, 7.8, 10.0  # a box's title, the line below it, a head; a second line


def title_lines(text: str, width: float, pt: float = TITLE_PT) -> list[str]:
    """A bold title in one line, or in two where it is wider than width; only the second is cut (E10)."""
    base = pdf_fonts.font(bold=True)
    if pdf_fonts.width(text, pt, base) <= width:
        return [text]
    words, first = text.split(), ""
    for n, word in enumerate(words):
        if first and pdf_fonts.width(f"{first} {word}", pt, base) > width:
            return [first, fit(" ".join(words[n:]), pt, width, True)]
        first = f"{first} {word}".strip()
    return [fit(text, pt, width, True)]


def head_lines(box: Box, width: float) -> list[str]:
    """The words of the head of a condition or randomisation in one line, or two; a randomisation keeps how it draws
    whole on its second line."""
    base = pdf_fonts.font(bold=True)
    if box.get("main") and pdf_fonts.width(box["label"], HEAD_PT, base) > width:
        return [fit(box["main"], HEAD_PT, width, True), fit(box["sub"], HEAD_PT, width, True)]
    return title_lines(box["label"], width, HEAD_PT)


def head_h(box: Box, width: float) -> float:
    """The height of the head of a condition or randomisation: a second line where its words need one."""
    return HEAD_H + LINE2_H * (len(head_lines(box, width - 24)) - 1)


def meta_line(box: Box, width: float) -> str:
    """The line below a block's title: pages, elements, numbers; where it is too wide the pages go first, then the
    elements, so the numbers are never cut (E10)."""
    parts = list(box.get("parts") or [box.get("meta", "")])
    while len(parts) > 1 and pdf_fonts.width(" · ".join(parts), META_PT, pdf_fonts.font()) > width:
        parts.pop(0)
    return fit(" · ".join(parts), META_PT, width)


def _empty(arm: Box) -> bool:
    return not (arm.get("body") and arm["body"]["items"])


def arm_widths(box: Box, width: float) -> list[float]:
    """The width each way of a condition or randomisation may take side by side: an empty way only what its line
    needs, the others share the rest (E10)."""
    n = len(box["arms"])
    full = [arm for arm in box["arms"] if not _empty(arm)]
    rest = width - GAP_X * (n - 1) - 40.0 * (n - len(full))
    return [40.0 if _empty(arm) else rest / max(len(full), 1) for arm in box["arms"]]


def _list_mode(box: Box, width: float) -> bool:
    """A randomisation or condition lists its ways one below the other: too many, or columns too narrow."""
    n = len(box["arms"])
    return box.get("collapsed", False) or n > MAX_SIDE or any(
        w < MIN_W for arm, w in zip(box["arms"], arm_widths(box, width), strict=True) if not _empty(arm))


def arm_lines(arm: Box, say: Say) -> list[str]:
    """The lines below a way's tag in a list: the line of its one block, else one line per block with its name and
    numbers (E11)."""
    found = blocks_in(arm.get("body"))
    if len(found) == 1:
        return [found[0]["meta"]]
    if not found:
        return [say("weiter ohne Block", "on without a block")]
    return [b["title"] + (f" · {b['span']}" if b.get("span") else "") for b in found]


def _row_h(arm: Box) -> float:
    return ROW_H + 9.0 * (max(len(blocks_in(arm.get("body"))), 1) - 1)


def size(box: Box | None, width: float) -> tuple[float, float]:
    """(width, height) in pt of a box drawn in at most width."""
    if not box:
        return 0.0, 0.0
    kind = box["k"]
    if kind == "seq":
        sizes = [size(item, width) for item in box["items"]]
        return (max((w for w, _ in sizes), default=0.0),
                sum(h for _, h in sizes) + GAP_Y * max(len(sizes) - 1, 0))
    if kind == "block":
        w = min(BOX_W, width)
        return w, BOX_H + (LOGIC_H if box.get("logic") else 0) + LINE2_H * (len(title_lines(box["title"], w - 14)) - 1)
    if kind in ("end", "mark", "pill"):
        return min(BOX_W, width), MARK_H
    if kind == "loop":
        w, h = size(box["body"], width - 2 * PAD) if not box.get("collapsed") else (min(BOX_W, width - 2 * PAD), BOX_H)
        return max(w, min(BOX_W, width - 2 * PAD)) + 2 * PAD, LOOP_HEAD + h + PAD
    if kind == "decide":
        if _list_mode(box, width):
            rows = sum(_row_h(arm) + 4 for arm in box["arms"])
            return min(width, BOX_W + 40), head_h(box, width) + 8 + rows + JOIN_H
        sizes = [size(arm.get("body"), per) if not _empty(arm) else (40.0, 0.0)
                 for arm, per in zip(box["arms"], arm_widths(box, width), strict=True)]
        w = sum(max(sw, 40.0) for sw, _ in sizes) + GAP_X * (len(sizes) - 1)
        return max(w, min(BOX_W, width)), head_h(box, width) + 8 + TAG_H + max(h for _, h in sizes) + JOIN_H
    raise ValueError(kind)


def _text(g: Group, x: float, y: float, text: str, pt: float, colour: Any, bold: bool = False, anchor: str = "start") -> None:
    for s in pdf_fonts.strings(x, y, text, pt, pdf_fonts.font(bold=bold), anchor, fillColor=colour):
        g.add(s)


def _arrow(g: Group, x: float, top: float, bottom: float, colour: Any) -> None:
    g.add(Line(x, top, x, bottom + 3, strokeColor=colour, strokeWidth=0.9))
    g.add(Polygon([x - 2.6, bottom + 4, x + 2.6, bottom + 4, x, bottom], fillColor=colour, strokeColor=None))


def draw(g: Group, box: Box | None, width: float, cx: float, top: float, look: Look, grey: bool = False,
         level: int | None = None, links: list[tuple[float, float, float, float, str]] | None = None) -> None:
    """Draw a box with the middle of its top at (cx, top), in at most width; level: the colour of the column it is in;
    links: where to put the rectangles of the blocks that link to part 2."""
    if not box:
        return
    _DRAW[box["k"]](g, box, width, cx, top, look, grey, level, links)


def _draw_seq(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool, level: int | None,
              links: list[tuple[float, float, float, float, str]] | None) -> None:
    y = top
    line = HexColor(GREY if grey else LINE)
    for n, item in enumerate(box["items"]):
        _, h = size(item, width)
        draw(g, item, width, cx, y, look, grey, level, links)
        if n < len(box["items"]) - 1 and not stops(item):
            _arrow(g, cx, y - h, y - h - GAP_Y, line)
        y -= h + GAP_Y


def _draw_block(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool, level: int | None,
                links: list[tuple[float, float, float, float, str]] | None) -> None:
    w, h = size(box, width)
    x = cx - w / 2
    edge = look.level(level, grey) if level is not None else HexColor(GREY if grey else BLOCK_LINE)
    g.add(Rect(x, top - h, w, h, rx=4, ry=4, fillColor=HexColor("#f7f7f8" if grey else BLOCK_BG), strokeColor=edge,
               strokeWidth=1.1 if level is not None else 0.7))
    ink, muted = look.colour("ink", grey), look.colour("muted", grey)
    lines = title_lines(box["title"], w - 14)
    for n, line in enumerate(lines):
        _text(g, x + 7, top - 13 - LINE2_H * n, line, TITLE_PT, ink, True)
    down = LINE2_H * (len(lines) - 1)
    _text(g, x + 7, top - 25 - down, meta_line(box, w - 14), META_PT, muted)
    if box.get("logic"):
        colour = look.colour("logic", grey)
        g.add(Polygon([x + 8, top - 37 - down, x + 11, top - 34 - down, x + 14, top - 37 - down, x + 11, top - 40 - down],
                      fillColor=colour, strokeColor=None))
        _text(g, x + 18, top - 39.5 - down, fit(box["logic"], META_PT, w - 25), META_PT, colour)
    if links is not None and box.get("id") is not None and not grey:
        links.append((x, top - h, w, h, ANCHOR.format(id=box["id"])))


def _draw_mark(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool, level: int | None,
               links: list[tuple[float, float, float, float, str]] | None) -> None:
    """A pill (start, finish), an end, a quota calculation, an external section, a web service, a separated section."""
    kind = str(box["k"] if box["k"] != "mark" else box.get("kind"))
    key = {"end": "check", "quota": "check", "ext": "logic", "ws": "logic", "split": "muted"}.get(kind, "ink")
    colour = look.colour(key, grey)
    text = fit(box["label"], 7.6, min(width, BOX_W) - 22, kind in ("end", "pill"))
    tw = pdf_fonts.width(text, 7.6, pdf_fonts.font(bold=kind in ("end", "pill"))) + (22 if kind == "end" else 18)
    left = cx - tw / 2
    if kind == "end" and not box.get("stops"):  # an end for some: beside the line, which goes on
        left = cx + 14
        g.add(Line(cx, top - MARK_H / 2, left, top - MARK_H / 2, strokeColor=colour, strokeWidth=0.8,
                   strokeDashArray=[2, 1.5]))
        g.add(Line(cx, top, cx, top - MARK_H, strokeColor=HexColor(GREY if grey else LINE), strokeWidth=0.9))
    if kind == "pill":
        g.add(Rect(left, top - MARK_H, tw, MARK_H, rx=MARK_H / 2, ry=MARK_H / 2, fillColor=colour, strokeColor=None))
        _text(g, cx, top - 12.5, text, 7.6, white, True, "middle")
        return
    if kind == "end":
        g.add(Rect(left, top - MARK_H, tw, MARK_H, rx=MARK_H / 2, ry=MARK_H / 2, fillColor=_tint(colour), strokeColor=colour,
                   strokeWidth=0.9))
        g.add(Circle(left + 9, top - MARK_H / 2, 2.6, fillColor=colour, strokeColor=None))
        _text(g, left + 15, top - 12.5, text, 7.6, colour, True)
        return
    dash = [3, 2] if kind in ("ext", "ws", "split") else None
    g.add(Polygon([left, top - MARK_H / 2, left + 6, top, left + tw - 6, top, left + tw, top - MARK_H / 2,
                   left + tw - 6, top - MARK_H, left + 6, top - MARK_H], fillColor=_tint(colour, 0.1), strokeColor=colour,
                  strokeWidth=0.8, strokeDashArray=dash))
    _text(g, cx, top - 12.5, text, 7.6, colour, False, "middle")


def _draw_loop(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool, level: int | None,
               links: list[tuple[float, float, float, float, str]] | None) -> None:
    w, h = size(box, width)
    colour = look.colour("random", grey)
    g.add(Rect(cx - w / 2, top - h, w, h, rx=6, ry=6, fillColor=None, strokeColor=colour, strokeWidth=0.9,
               strokeDashArray=[4, 2]))
    _text(g, cx - w / 2 + 7, top - 11, fit(box["label"], 7.8, w - 14, True), 7.8, colour, True)
    _text(g, cx - w / 2 + 7, top - 21, fit(box["meta"], 7.2, w - 14), 7.2, look.colour("muted", grey))
    if box.get("collapsed"):
        inner = {"k": "block", "title": summary(box["body"], look.say), "meta": "", "nums": [], "pages": 0}
        draw(g, inner, w - 2 * PAD, cx, top - LOOP_HEAD, look, grey, level, None)
    else:
        draw(g, box["body"], w - 2 * PAD, cx, top - LOOP_HEAD, look, grey, level, links)


def _head(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool) -> None:
    """The head of a condition (a hexagon in the colour of conditions) or a randomisation (a bar in that of random)."""
    rand = box["kind"] == "rand"
    colour = look.colour("random" if rand else "logic", grey)
    lines = head_lines(box, width - 24)
    tw = max(pdf_fonts.width(line, HEAD_PT, pdf_fonts.font(bold=True)) for line in lines) + 24
    left, hh = cx - tw / 2, head_h(box, width)
    if rand:
        g.add(Rect(left, top - hh, tw, hh, rx=3, ry=3, fillColor=colour, strokeColor=None))
    else:
        g.add(Polygon([left, top - hh / 2, left + 9, top, left + tw - 9, top, left + tw, top - hh / 2,
                       left + tw - 9, top - hh, left + 9, top - hh], fillColor=_tint(colour), strokeColor=colour,
                      strokeWidth=0.9))
    for n, line in enumerate(lines):
        _text(g, cx, top - 12.3 - LINE2_H * n, line, HEAD_PT, white if rand else colour, True, "middle")


def _arm_grey(box: Box, arm: Box, look: Look, grey: bool) -> bool:
    """A level the variant of this PDF does not show is grey (E9)."""
    if grey or look.chosen is None or box["kind"] != "rand":
        return grey
    return arm.get("level") not in look.chosen.get(box.get("id"), set())


def _draw_decide(g: Group, box: Box, width: float, cx: float, top: float, look: Look, grey: bool, level: int | None,
                 links: list[tuple[float, float, float, float, str]] | None) -> None:
    w, h = size(box, width)
    line = HexColor(GREY if grey else LINE)
    _head(g, box, width, cx, top, look, grey)
    bar, bottom = top - head_h(box, width) - 8, top - h + JOIN_H / 2
    g.add(Line(cx, top - head_h(box, width), cx, bar, strokeColor=line, strokeWidth=0.9))
    rand = box["kind"] == "rand"
    if _list_mode(box, width):
        left = cx - w / 2 + 16
        g.add(Line(left - 8, bar, left - 8, bottom, strokeColor=line, strokeWidth=0.9))
        g.add(Line(left - 8, bar, cx, bar, strokeColor=line, strokeWidth=0.9))
        y = bar - 4
        for arm in box["arms"]:
            dim = _arm_grey(box, arm, look, grey)
            colour = look.level(arm["level"], dim) if rand else look.colour("logic", dim)
            row = _row_h(arm)
            g.add(Line(left - 8, y - row / 2, left, y - row / 2, strokeColor=line, strokeWidth=0.9))
            g.add(Rect(left, y - row, w - 24, row, rx=4, ry=4, fillColor=HexColor("#f7f7f8" if dim else BLOCK_BG),
                       strokeColor=colour, strokeWidth=1.0))
            _text(g, left + 7, y - 11, fit(arm["tag"], 7.8, w - 38, True), 7.8, colour, True)
            for n, detail in enumerate(arm_lines(arm, look.say)):
                _text(g, left + 7, y - 21 - 9 * n, fit(detail, META_PT, w - 38), META_PT, look.colour("muted", dim))
            y -= row + 4
        g.add(Line(left - 8, bottom, cx, bottom, strokeColor=line, strokeWidth=0.9))
        g.add(Line(cx, bottom, cx, top - h, strokeColor=line, strokeWidth=0.9))
        return
    avail = arm_widths(box, width)
    widths = [max(size(arm.get("body"), per)[0], 40.0) if not _empty(arm) else 40.0
              for arm, per in zip(box["arms"], avail, strict=True)]
    x = cx - (sum(widths) + GAP_X * (len(widths) - 1)) / 2
    centres = []
    for cw in widths:
        centres.append(x + cw / 2)
        x += cw + GAP_X
    g.add(Line(centres[0], bar, centres[-1], bar, strokeColor=line, strokeWidth=0.9))
    joined = [cx]
    for i, (ccx, arm) in enumerate(zip(centres, box["arms"], strict=True)):
        dim = _arm_grey(box, arm, look, grey)
        colour = look.level(arm["level"], dim) if rand else look.colour("logic", dim)
        _text(g, ccx, bar - 9.5, fit(arm["tag"], 7.6, widths[i] + GAP_X - 2, True), 7.6, colour, True, "middle")
        body = arm.get("body")
        start = bar - TAG_H
        g.add(Line(ccx, bar, ccx, bar - 2, strokeColor=line, strokeWidth=0.9))
        if body and body["items"]:
            draw(g, body, avail[i], ccx, start, look, dim, arm.get("level") if rand else level, links)
            if stops(body):
                continue
            g.add(Line(ccx, start - size(body, avail[i])[1], ccx, bottom, strokeColor=line, strokeWidth=0.9))
        else:
            g.add(Line(ccx, bar - TAG_H + 2, ccx, bottom, strokeColor=line, strokeWidth=0.9))
        joined.append(ccx)
    g.add(Line(min(joined), bottom, max(joined), bottom, strokeColor=line, strokeWidth=0.9))
    g.add(Line(cx, bottom, cx, top - h, strokeColor=line, strokeWidth=0.9))


_DRAW: dict[str, Callable[..., None]] = {"seq": _draw_seq, "block": _draw_block, "end": _draw_mark, "mark": _draw_mark,
                                         "pill": _draw_mark, "loop": _draw_loop, "decide": _draw_decide}


# --- the flowable -----------------------------------------------------------------------------------------------


def collapse(box: Box) -> Box:
    """The same box drawn smaller: a condition or randomisation lists its ways, a loop shows one line for its blocks."""
    return {**box, "collapsed": True} if box["k"] in ("decide", "loop") else box


class Figure(Flowable):  # type: ignore[misc]  # reportlab has no types
    """The drawing as a flowable of platypus: it fills what is left of a page and goes on over the next ones, cut
    between two steps of the outermost line. A step taller than max_height is drawn collapsed."""

    def __init__(self, items: Sequence[Box], look: Look, max_height: float, first: bool = True, last: bool = True) -> None:
        super().__init__()
        self.items, self.look, self.max_height, self.first, self.last = list(items), look, max_height, first, last
        self.width = 0.0

    @classmethod
    def of(cls, tree: Box, look: Look, width: float, max_height: float) -> "Figure":
        say = look.say
        items = [{"k": "pill", "label": say("Start", "Start")}] + list(tree["items"])
        if not stops(tree):
            items.append({"k": "pill", "label": say("Abgeschlossen", "Completed")})
        items = [collapse(item) if size(item, width)[1] > max_height - 2 * GAP_Y else item for item in items]
        return cls(items, look, max_height)

    def _height(self, items: Sequence[Box], width: float) -> float:
        return sum(size(item, width)[1] for item in items) + GAP_Y * len(items) + (0 if self.last else 12)

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        self.width = avail_width
        return avail_width, self._height(self.items, avail_width)

    def split(self, avail_width: float, avail_height: float) -> list[Any]:
        n, used = 0, 12.0
        while n < len(self.items):
            step = size(self.items[n], avail_width)[1] + GAP_Y
            if used + step > avail_height:
                break
            used, n = used + step, n + 1
        if n == 0:
            return []
        return [Figure(self.items[:n], self.look, self.max_height, self.first, False),
                Figure(self.items[n:], self.look, self.max_height, False, self.last)]

    def draw(self) -> None:
        width = self.width
        height = self._height(self.items, width)
        g = Group()
        links: list[tuple[float, float, float, float, str]] | None = [] if self.look.links else None
        cx, y = width / 2, height
        line = HexColor(LINE)
        if not self.first:  # the line comes from the page before
            g.add(Line(cx, height, cx, height - 2, strokeColor=line, strokeWidth=0.9))
        for n, item in enumerate(self.items):
            _, h = size(item, width)
            draw(g, item, width, cx, y, self.look, False, None, links)
            if (n < len(self.items) - 1 or not self.last) and not stops(item):
                _arrow(g, cx, y - h, y - h - GAP_Y, line)
            y -= h + GAP_Y
        if not self.last:
            _text(g, cx + 6, y + 2, self.look.say("weiter auf der nächsten Seite", "continued on the next page"), 7.2,
                  self.look.colour("muted", False))
        drawing = Drawing(width, height)
        drawing.add(g)
        drawing.drawOn(self.canv, 0, 0)
        for x, y0, w, h, key in links or []:
            self.canv.linkRect("", key, (x, y0, x + w, y0 + h), relative=1, thickness=0)


class Anchor(Flowable):  # type: ignore[misc]  # reportlab has no types
    """The place of a block in part 2, where its box in the drawing links to (E6), or of a part (key); with a title
    also an entry of the PDF's bookmarks at `level` (0: a part, 1: a block or a randomisation; E6 of the review)."""

    def __init__(self, block_id: Any = None, title: str = "", level: int = 1, key: str = "") -> None:
        super().__init__()
        self.key = key or ANCHOR.format(id=block_id)
        self.title, self.level = title, level
        self.keepWithNext = True  # stays on the page of what it marks

    def wrap(self, *_: Any) -> tuple[float, float]:
        return 0, 0

    def draw(self) -> None:
        self.canv.bookmarkHorizontal(self.key, 0, 12)
        if self.title:
            self.canv.addOutlineEntry(self.title, self.key, self.level, closed=self.level > 0)
            self.canv.showOutline()


# --- the variants of two or more randomisations (E4) ---------------------------------------------------------------


def share(rands: Sequence[Node], choice: Mapping[Any, Sequence[int]]) -> Fraction:
    """The share of participations a variant is meant to get: for each randomisation it draws, one of the C(n, k) sets
    of levels; a balanced randomisation holds it in its counts, one at random on average (flow.choose)."""
    out = Fraction(1)
    for node in rands:
        if node.get("id") in choice:
            n = len(node.get("children") or [])
            out /= math.comb(n, min(max(node.get("k", 1), 1), n))
    return out


def grid(rands: Sequence[Node], found: Sequence[Mapping[Any, Sequence[int]]]) -> list[list[int]] | None:
    """For two randomisations of one level each that every variant draws: [[number of the variant]] with a row per
    level of the first and a column per level of the second, numbered as in the ZIP of all variants
    (study_material.variants_zip); None where the variants are no such cross (one lies behind the other, k > 1)."""
    if len(rands) != 2 or any(node.get("k", 1) != 1 for node in rands):
        return None
    if not all(node.get("id") in choice for node in rands for choice in found):
        return None
    first, second = (len(node.get("children") or []) for node in rands)
    out = [[0] * second for _ in range(first)]
    for number, choice in enumerate(found, start=1):
        out[choice[rands[0]["id"]][0]][choice[rands[1]["id"]][0]] = number
    return out if all(all(row) for row in out) else None
