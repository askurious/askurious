"""What the three translators share: a survey file of Askurious (app/transfer.py) written block by block.

A translator opens blocks, adds elements with their texts in every language, page breaks, the variables a condition
may name (`var`), conditions on elements (`when`) and on parts of the flow (`branch`), random assignment (`rand`) and
ends. `finish` then turns the conditions into those of Askurious: one that reads a single question becomes "Nur
zeigen, wenn …" of the element (app/item_condition.py; "a or b" of one question as "einer von", "von … bis" for a
range); one that needs several questions goes into the flow as a condition around the block, with "and" as one
condition inside the other; an element whose condition needs the flow gets a block of its own for it. What cannot be
expressed stays without condition, named in the list of the preview and in a comment on its element (`note`).
"""
import re
from dataclasses import dataclass, field
from typing import Any

from app.lang import de_en
from app.survey_import.conditions import ALWAYS, Cond, Group, Leaf, Unsupported, leaves

FORMAT, VERSION = "askurious-survey", 6  # as transfer.FORMAT and transfer.VERSION
MAX_ELEMENTS = 3000  # elements of one questionnaire read from another program (transfer.MAX_ITEMS: 5000)
MAX_OPTIONS = 1000  # answer options or statements of one question; more are left out with a note
MAX_CONDS = 8  # conditions of one element "Bedingung" of the flow (flow.MAX_CONDS)
_CODE_CHARS = re.compile(r"[^A-Za-z0-9_]")


class Unreadable(ValueError):
    """The file cannot be translated; the message is for the researcher."""


@dataclass
class Translated:
    """A questionnaire of another program as a survey file of Askurious: `data` for transfer.create, `adapted`
    the notes of the preview, `comments` [(block id, element id or None, text)] by the ids of `data`."""

    data: dict[str, Any]
    source: str
    adapted: list[str] = field(default_factory=list)
    comments: list[tuple[int | None, int | None, str]] = field(default_factory=list)


@dataclass
class Var:
    """A variable of the foreign file as a condition reads it: the answer of an element ("value"; `codes` turns the
    foreign value into the answer code here) or one option of a multiple choice ("option", ticked if its value is
    one of `checked`)."""

    item: int
    kind: str = "value"
    code: str = ""
    checked: tuple[str, ...] = ()
    codes: dict[str, str] = field(default_factory=dict)


def variable_name(name: str, fallback: str = "v") -> str:
    """A variable name as Askurious allows it (app/variable_names.py): letters, digits and _, a letter first."""
    code = _CODE_CHARS.sub("_", (name or "").strip())[:64].strip("_")
    if not code or not code[0].isalpha() or not code.isascii():
        code = (fallback + "_" + code)[:64] if code else fallback
    return code


class Builder:
    def __init__(self, source: str, languages: list[str], default: str) -> None:
        self.source, self.languages, self.default = source, languages, default
        self.blocks: list[dict[str, Any]] = []
        self.flow: list[dict[str, Any]] = []
        self.settings: dict[str, Any] = {"languages": languages, "default_language": default}
        self.adapted: list[str] = []
        self.comments: list[tuple[int | None, int | None, str]] = []
        self.vars: dict[str, Var] = {}
        self.codes: set[str] = set()
        self.next_id = 0
        self.count = 0
        self.pending: list[tuple[dict[str, Any], dict[str, Any], Cond, str]] = []

    # --- blocks and elements ---------------------------------------------------------------------------------------

    def new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    def block(self, titles: dict[str, str], randomize: bool = False, flow: list[dict[str, Any]] | None = None,
              show_title: bool = False) -> dict[str, Any]:
        """A new block; it goes into `flow` (the root of the flow if None) where it stands."""
        block = {"id": self.new_id(), "titles": {k: v[:300] for k, v in titles.items() if v},
                 "show_title": show_title and any(titles.values()), "randomize_items": randomize, "settings": {}, "items": []}
        self.blocks.append(block)
        (self.flow if flow is None else flow).append({"t": "block", "block": block["id"]})
        return block

    def code(self, wanted: str, fallback: str = "Q") -> str:
        """A free variable name for an element; one that had to change is named in the list of the preview."""
        code = variable_name(wanted, fallback)
        base, n = code, 2
        while code.lower() in self.codes:
            code = f"{base[:60]}_{n}"
            n += 1
        self.codes.add(code.lower())
        if wanted and code != wanted:
            self.adapted.append(de_en("Variablenname „{was}“ heißt jetzt „{code}“.",
                                      "Variable name “{was}” is now “{code}”.", was=wanted[:64], code=code))
        return code

    def item(self, block: dict[str, Any], kind: str, code: str, texts: dict[str, dict[str, Any]],
             config: dict[str, Any] | None = None, mode: str = "optional") -> dict[str, Any]:
        self.count += 1
        if self.count > MAX_ELEMENTS:
            raise Unreadable(de_en("Der Fragebogen hat mehr als {n} Elemente.", "The questionnaire has more than {n} elements.",
                                   n=MAX_ELEMENTS))
        row = {"id": self.new_id(), "type": kind, "code": self.code(code, "Q") if kind != "page_break" else
               f"_pb{self.next_id}", "answer_mode": mode if mode in ("optional", "nudge", "required") else "optional",
               "config": config or {}, "texts": {lang: t for lang, t in texts.items() if lang in self.languages}}
        block["items"].append(row)
        return row

    def page_break(self, block: dict[str, Any]) -> None:
        if block["items"] and block["items"][-1]["type"] != "page_break":
            self.item(block, "page_break", "", {})

    def var(self, name: str, variable: Var) -> None:
        self.vars.setdefault(name, variable)
        self.vars.setdefault(name.lower(), variable)

    def note(self, text: str, item: dict[str, Any] | None = None, block: dict[str, Any] | None = None) -> None:
        """Something that could not be carried over as it was: in the list of the preview and, where it belongs to an
        element or a page, as a comment on it in the editor."""
        prefix = f"{item['code']}: " if item is not None else ""
        self.adapted.append(prefix + text)
        if item is not None or block is not None:
            owner = block if block is not None else self._block_of(item)
            self.comments.append((owner["id"] if owner else None, item["id"] if item is not None else None,
                                  de_en("Beim Einlesen ({source}-Datei): {text}", "When read in ({source} file): {text}",
                                        source=self.source, text=text)))

    def _block_of(self, item: dict[str, Any] | None) -> dict[str, Any] | None:
        return next((b for b in self.blocks if any(i is item for i in b["items"])), None)

    # --- conditions and the flow -----------------------------------------------------------------------------------

    def when(self, item: dict[str, Any], cond: Cond, original: str) -> None:
        """Show `item` only if `cond` holds; resolved in finish, when every variable is known."""
        if cond != ALWAYS:
            block = self._block_of(item)
            if block is not None:
                self.pending.append((item, block, cond, original))

    def branch(self, cond: Cond, children: list[dict[str, Any]], original: str,
               flow: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """A part of the flow shown only if `cond` holds; returns the list its blocks go into."""
        if cond == ALWAYS:
            return self.flow if flow is None else flow
        node = {"t": "pending", "cond": cond, "original": original, "children": children}
        (self.flow if flow is None else flow).append(node)
        return children

    def rand(self, code: str, name: str, children: list[dict[str, Any]], k: int = 1, shuffle: bool = False,
             flow: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        wanted = variable_name(code, "cond")
        found, n = wanted, 2
        while found.lower() in self.codes:  # its export column must not take the name of an element
            found, n = f"{wanted[:60]}_{n}", n + 1
        self.codes.add(found.lower())
        node = {"t": "rand", "code": found, "name": name[:100] or code, "k": max(1, k),
                "balanced": True, "shuffle": shuffle, "children": children}
        (self.flow if flow is None else flow).append(node)
        return node

    def end(self, texts: dict[str, str], flow: list[dict[str, Any]] | None = None) -> None:
        (self.flow if flow is None else flow).append({"t": "end", "kind": "screenout",
                                                      "text": {k: v[:3000] for k, v in texts.items() if k in self.languages}})

    def leaf(self, leaf: Leaf) -> dict[str, Any]:
        """A single condition of Askurious for `leaf`; Unsupported if its variable is not known."""
        var = self.vars.get(leaf.var) or self.vars.get(leaf.var.lower())
        if var is None:
            raise Unsupported(leaf.var)
        if var.kind == "option":
            chosen = leaf.op == "answered" or (leaf.op == "eq" and leaf.value in var.checked) or \
                (leaf.op == "ne" and leaf.value not in var.checked and leaf.value in ("", "0", "1", "N"))
            not_chosen = leaf.op == "empty" or (leaf.op == "ne" and leaf.value in var.checked) or \
                (leaf.op == "eq" and leaf.value not in var.checked)
            if not (chosen or not_chosen):
                raise Unsupported(leaf.var)
            return {"item": var.item, "op": "contains" if chosen else "nin", "value": var.code}
        value = "" if leaf.op in ("answered", "empty") else var.codes.get(leaf.value, leaf.value)
        return {"item": var.item, "op": leaf.op, "value": str(value)[:200]}

    def single(self, cond: Cond) -> dict[str, Any] | None:
        """`cond` as one condition on one question ("Nur zeigen, wenn …"), or None if it needs more."""
        if isinstance(cond, Leaf):
            return self.leaf(cond)
        if not all(isinstance(p, Leaf) for p in cond.parts):
            return None
        found = [self.leaf(p) for p in cond.parts if isinstance(p, Leaf)]
        if len({f["item"] for f in found}) != 1:
            return None
        ops = {f["op"] for f in found}
        values = ", ".join(dict.fromkeys(f["value"] for f in found))
        if cond.rule == "any" and ops <= {"eq", "contains", "in"}:
            return {"item": found[0]["item"], "op": "in", "value": values}
        if cond.rule == "all" and ops <= {"ne", "nin"}:
            return {"item": found[0]["item"], "op": "nin", "value": values}
        if cond.rule == "all" and len(found) == 2 and {found[0]["op"], found[1]["op"]} == {"ge", "le"}:
            low, high = (found[0], found[1]) if found[0]["op"] == "ge" else (found[1], found[0])
            return {"item": low["item"], "op": "between", "value": f"{low['value']}..{high['value']}"}
        return None

    def levels(self, cond: Cond) -> list[dict[str, Any]]:
        """`cond` as conditions of the flow, the first around the second: "a and (b or c)" as a condition on a with
        one on "b or c" inside. Unsupported if it does not fit ("(a and b) or c", more than MAX_CONDS parts)."""
        if isinstance(cond, Leaf):
            return [self.leaf(cond)]
        plain = [p for p in cond.parts if isinstance(p, Leaf)]
        groups = [p for p in cond.parts if isinstance(p, Group)]
        if cond.rule == "any" and groups:
            raise Unsupported("nested")
        out = [self._group(cond.rule, plain)] if plain else []
        for group in groups:
            if not all(isinstance(p, Leaf) for p in group.parts):
                raise Unsupported("nested")
            out.append(self._group(group.rule, list(group.parts)))
        return out

    def _group(self, rule: str, parts: list[Any]) -> dict[str, Any]:
        if len(parts) > MAX_CONDS:
            raise Unsupported("many")
        if len(parts) == 1:
            return self.leaf(parts[0])
        return {"conds": [self.leaf(p) for p in parts], "rule": rule}

    # --- the end -----------------------------------------------------------------------------------------------------

    def _resolve_flow(self, nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for node in nodes:
            if "children" in node:
                node["children"] = self._resolve_flow(node["children"])
            if node["t"] != "pending":
                out.append(node)
                continue
            try:
                conds = self.levels(node["cond"])
            except Unsupported:
                first = next((self._by_id(c["block"]) for c in node["children"] if c.get("t") == "block"), None)
                self.note(de_en("Bedingung im Ablauf nicht übernommen, die Blöcke stehen ohne sie: {cond}",
                                "Condition in the flow not carried over, the blocks stand without it: {cond}",
                                cond=node["original"][:300]), block=first)
                out.extend(node["children"])
                continue
            inner = node["children"]
            for cond in reversed(conds):
                inner = [{"t": "branch", "cond": cond, "children": inner}]
            out.extend(inner)
        return out

    def _by_id(self, block_id: int) -> dict[str, Any] | None:
        return next((b for b in self.blocks if b["id"] == block_id), None)

    def _split(self, item: dict[str, Any], block: dict[str, Any], conds: list[dict[str, Any]]) -> None:
        """Put `item` into a block of its own right after the part of `block` before it, inside conditions of the flow."""
        at = next(n for n, i in enumerate(block["items"]) if i is item)
        before, after = block["items"][:at], block["items"][at + 1:]
        while before and before[-1]["type"] == "page_break":
            before.pop()
        while after and after[0]["type"] == "page_break":
            after.pop(0)
        own = {**block, "id": self.new_id(), "show_title": False, "items": [item]}
        rest = {**block, "id": self.new_id(), "show_title": False, "items": after}
        block["items"] = before
        position = self.blocks.index(block)
        self.blocks[position + 1:position + 1] = [own] + ([rest] if after else [])
        inner: list[dict[str, Any]] = [{"t": "block", "block": own["id"]}]
        for cond in reversed(conds):
            inner = [{"t": "branch", "cond": cond, "children": inner}]
        tail = inner + ([{"t": "block", "block": rest["id"]}] if after else [])
        if not self._replace(self.flow, block["id"], tail, keep=bool(before)):
            self.flow.extend(tail)
        if not before:
            self.blocks.remove(block)

    def _replace(self, nodes: list[dict[str, Any]], block_id: int, tail: list[dict[str, Any]], keep: bool) -> bool:
        for n, node in enumerate(nodes):
            if node.get("t") == "block" and node.get("block") == block_id:
                nodes[n + 1:n + 1] = tail
                if not keep:
                    del nodes[n]
                return True
            if "children" in node and self._replace(node["children"], block_id, tail, keep):
                return True
        return False

    def _resolve_items(self) -> None:
        for item, block, cond, original in self.pending:
            try:
                found = self.single(cond)
                if found is not None:
                    item["config"]["when"] = found
                    continue
                conds = self.levels(cond)
            except Unsupported:
                self.note(de_en("Bedingung nicht übernommen, das Element wird allen gezeigt: {cond}",
                                "Condition not carried over, the element is shown to everyone: {cond}",
                                cond=original[:300]), item=item)
                continue
            self._split(item, self._block_of(item) or block, conds)
            self.note(de_en("Seine Bedingung braucht mehrere Fragen; es steht deshalb in einem eigenen Block mit einer "
                            "Bedingung im Ablauf.", "Its condition needs several questions; it therefore stands in a block of "
                            "its own with a condition in the flow."), item=item)

    def finish(self, title: str) -> Translated:
        self._resolve_items()
        children = self._resolve_flow(self.flow)
        for block in self.blocks:
            while block["items"] and block["items"][-1]["type"] == "page_break":
                block["items"].pop()
        blocks = [b for b in self.blocks if b["items"]]
        kept = {b["id"] for b in blocks}
        data = {"format": FORMAT, "version": VERSION, "survey": {**self.settings, "title": title[:300]},
                "blocks": blocks, "flow": {"t": "root", "children": _without_empty(children, kept)},
                "quotas": [], "files": {}}
        return Translated(data, self.source, list(dict.fromkeys(self.adapted)), self.comments)

    def uses(self, cond: Cond) -> bool:
        """Does every variable of `cond` name an element of this file?"""
        return all((leaf.var in self.vars or leaf.var.lower() in self.vars) for leaf in leaves(cond))


def _without_empty(nodes: list[dict[str, Any]], kept: set[int]) -> list[dict[str, Any]]:
    """The flow without blocks that are gone and groups left empty (an end stays)."""
    out = []
    for node in nodes:
        if node["t"] == "block":
            if node["block"] in kept:
                out.append(node)
            continue
        if "children" in node:
            node["children"] = _without_empty(node["children"], kept)
            if not node["children"]:
                continue
        out.append(node)
    return out
