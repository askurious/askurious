"""Branches on the name of an element type outside app/items, kept by a ratchet.

Every element type is a class in app/items (Strategy with a registry, app/items/__init__.py): what a type does, it
says itself, and a new type is one module. A module elsewhere that asks `item.type == "likert"` or
`item.type in ("consent", "page_break")` decides for the type instead, and a new type has to be added there by hand,
where nobody looks. So the type is asked what it can (`item.kind.collects_answer`, `item.kind.structural`), and the
questionnaire is walked with `survey.elements(...)` (app/models/surveys.py).

Counted per module outside app/items: every comparison of an attribute `.type` with the key of an element type, or
with a tuple, list or set holding one (design pattern review 2026-12-18, E1). The counts of today stand in
tests/type_switches_rest.json and only become fewer: one more in a module fails here, and after replacing branches

    python tests/platform/test_type_switches.py --update

lowers the count. Never raise a count or add a module by hand.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "type_switches_rest.json")
ITEMS = os.path.join(ROOT, "app", "items")


def type_keys():
    """The keys of the element types, read from `key = "..."` in the classes of app/items (without importing it)."""
    keys = set()
    for name in sorted(os.listdir(ITEMS)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(ITEMS, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            for node in cls.body:
                if (isinstance(node, ast.Assign) and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "key"
                        and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                        and node.value.value):  # the base class: key = ""
                    keys.add(node.value.value)
    return keys


def _names_a_type(node, keys):
    if isinstance(node, ast.Constant):
        return node.value in keys
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(isinstance(e, ast.Constant) and e.value in keys for e in node.elts)
    return False


def _is_type(node):
    return isinstance(node, ast.Attribute) and node.attr == "type"


def switches(source, keys, path="<source>"):
    """How many comparisons of `.type` with the key of an element type the source makes."""
    found = 0
    for node in ast.walk(ast.parse(source, path)):
        if not isinstance(node, ast.Compare):
            continue
        sides = [node.left, *node.comparators]
        if any(_is_type(s) for s in sides) and any(_names_a_type(s, keys) for s in sides):
            found += 1
    return found


def now():
    """{module: switches}, only modules outside app/items that have one."""
    keys, counts = type_keys(), {}
    for name, path in modules().items():
        if name == "app.items" or name.startswith("app.items."):
            continue
        with open(path, encoding="utf-8") as f:
            found = switches(f.read(), keys, path)
        if found:
            counts[name] = found
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_new_branch_on_a_type_name():
    allowed = rest()
    more = [f"{name}: {count} statt {allowed.get(name, 0)}" for name, count in sorted(now().items())
            if count > allowed.get(name, 0)]
    assert not more, ("Weichen auf den Namen eines Elementtyps gehören in die Typklasse unter app/items "
                      "(tests/platform/test_type_switches.py): " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    counts = now()
    fewer = [f"{name}: {counts.get(name, 0)} statt {count}" for name, count in sorted(rest().items())
             if counts.get(name, 0) < count]
    assert not fewer, ("Weniger Weichen auf Typnamen als in tests/type_switches_rest.json notiert, bitte die Liste "
                       "senken: python tests/platform/test_type_switches.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_rule_sees_what_it_should():
    source = (
        "def f(item, node, kind):\n"
        "    if item.type == 'likert':\n"                        # 1
        "        pass\n"
        "    if item.type not in ('consent', 'page_break'):\n"   # 2
        "        pass\n"
        "    if 'maxdiff' == item.type:\n"                       # 3
        "        pass\n"
        "    if node.type == 'gate':\n"                          # no element type
        "        pass\n"
        "    if kind == 'likert':\n"                             # no attribute .type
        "        pass\n"
        "    return item.type in LIVE\n"                         # a named list: not counted
    )
    assert switches(source, {"likert", "consent", "page_break", "maxdiff"}) == 3


def test_the_keys_are_those_of_the_registry():
    from app import items

    assert type_keys() == set(items.REGISTRY)


if __name__ == "__main__" and "--update" in sys.argv:
    counts = now()
    with open(REST, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(counts.items())), f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(counts.values())} Weichen auf Typnamen in {len(counts)} Modulen")
