"""Import cycles of app/, kept by a ratchet (code quality review 2026-12-02, E4).

Many modules of the app import each other inside functions: an import that would close a cycle at the top of a
module (and fail while the module loads) is moved into the function that needs it. That hides the cycle but does not
remove it, and it spreads: with the imports inside functions counted, most modules of the app reach each other.

Read from the syntax tree of every module under app/: each import of a module of the app (`import app.x`, `from app
import x` with x a module, else the package `app`; `from app.x import y` with y a submodule, else app.x; relative
imports alike) is an edge, at module level (also in a class body or under `if`) or inside a function. Imports of
other packages do not count: a heavy library (numpy, scipy, python-docx) may stay lazy inside a function. Imports
under `if TYPE_CHECKING:` are no edge: they never run, only a type checker reads them (an annotation naming a class
of a module that imports this one, as the models do; Ralf 2026-12-04, "wie empfohlen"). Their `else:` runs and
counts.

Kept in tests/cycles_rest.json, and every number only falls:

- "inside_functions": per module, its imports of modules of the app inside functions. A new module has none.
- "largest_cycle": the number of modules in the largest group that all reach each other, all edges counted.
- "module_level_cycles": the number of such groups (more than one module) with the module-level edges alone.

A module that needs another inside a function to avoid a cycle moves the helper both need into a lower module
instead. After removing imports or cycles

    python tests/platform/test_import_cycles.py --update

lowers the numbers. Never raise a number or add a module by hand.
"""
import ast
import functools
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "cycles_rest.json")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _targets(node, package, known):
    """The modules of the app an import node names."""
    out = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            found = next((".".join(parts[:n]) for n in range(len(parts), 0, -1) if ".".join(parts[:n]) in known), None)
            if found:
                out.append(found)
        return out
    base = node.module or ""
    if node.level:
        parts = package.split(".")
        parts = parts[:len(parts) - (node.level - 1)]
        base = ".".join(parts + ([base] if base else []))
    for alias in node.names:
        if f"{base}.{alias.name}" in known:
            out.append(f"{base}.{alias.name}")
        elif base in known:
            out.append(base)
    return out


def _type_checking(test):
    """True for the test `TYPE_CHECKING` or `typing.TYPE_CHECKING` of an if."""
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING" and isinstance(test.value, ast.Name)
        and test.value.id == "typing")


def edges(name, source, known, path=""):
    """(module-level targets, targets inside functions) of one module's imports of the app, each a list with
    repeats (one per import)."""
    package = name if path.endswith("__init__.py") else name.rpartition(".")[0]
    top, inner = [], []

    def walk(node, in_function):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If) and _type_checking(child.test):  # never runs: only its else counts
                for part in child.orelse:
                    walk(ast.Module(body=[part], type_ignores=[]), in_function)
                continue
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                found = [t for t in _targets(child, package, known) if t != name]
                (inner if in_function else top).extend(found)
            walk(child, in_function or isinstance(child, FUNCTIONS))

    walk(ast.parse(source, path or name), False)
    return top, inner


def components(graph):
    """The strongly connected components of {node: set of nodes} (Tarjan, without recursion)."""
    index, low, on_stack, stack, out, counter = {}, {}, set(), [], [], [0]
    for start in graph:
        if start in index:
            continue
        work = [(start, iter(sorted(graph.get(start, ()))))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = counter[0]
                    counter[0] += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph.get(child, ())))))
                elif child in on_stack:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                group = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    group.add(member)
                    if member == node:
                        break
                out.append(group)
    return out


@functools.lru_cache(maxsize=1)
def measure():
    """{"inside_functions": {module: count}, "largest_cycle": n, "module_level_cycles": n} for app/."""
    found = modules()
    known = set(found)
    top_graph, all_graph, inside = {}, {}, {}
    for name, path in found.items():
        with open(path, encoding="utf-8") as f:
            top, inner = edges(name, f.read(), known, path)
        top_graph[name] = set(top)
        all_graph[name] = set(top) | set(inner)
        if inner:
            inside[name] = len(inner)
    return {"inside_functions": dict(sorted(inside.items())),
            "largest_cycle": max(len(g) for g in components(all_graph)),
            "module_level_cycles": sum(1 for g in components(top_graph) if len(g) > 1)}


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def compare(now, allowed):
    """(more, fewer): lines for every number above the list, and below it."""
    more, fewer = [], []
    have, may = now["inside_functions"], allowed["inside_functions"]
    for name in sorted(set(have) | set(may)):
        n, m = have.get(name, 0), may.get(name, 0)
        if n > m:
            more.append(f"{name}: {n} Importe in Funktionen statt {m}")
        elif n < m:
            fewer.append(f"{name}: {n} Importe in Funktionen statt {m}")
    for key in ("largest_cycle", "module_level_cycles"):
        if now[key] > allowed[key]:
            more.append(f"{key}: {now[key]} statt {allowed[key]}")
        elif now[key] < allowed[key]:
            fewer.append(f"{key}: {now[key]} statt {allowed[key]}")
    return more, fewer


def test_no_new_import_cycles():
    more, _ = compare(measure(), rest())
    assert not more, ("Mehr Importe der App in Funktionen oder größere Importzyklen als in tests/cycles_rest.json; den "
                      "Helfer, den beide Module brauchen, in ein tieferes Modul legen (tests/platform/test_import_cycles.py): "
                      + "; ".join(more[:20]))


def test_the_rest_list_only_shrinks():
    _, fewer = compare(measure(), rest())
    assert not fewer, ("Weniger Importe in Funktionen oder kleinere Zyklen als in tests/cycles_rest.json notiert, bitte "
                       "die Liste senken: python tests/platform/test_import_cycles.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_reading_of_imports():
    known = {"app", "app.a", "app.b", "app.c", "app.pkg", "app.pkg.part"}
    source = ("import os\n"
              "import app.a\n"                      # a module
              "from app import b, helper\n"         # a module and a name of the package app
              "from app.pkg.part import thing\n"    # a name of a module
              "from . import c\n"                   # relative, from app.pkg: app.pkg.c is no module, so app.pkg
              "class K:\n"
              "    from app import c\n"             # a class body runs at import: module level
              "def f():\n"
              "    import numpy\n"                  # not the app
              "    from app.pkg import part\n"      # inside a function
              "    g = lambda: __import__('x')\n"
              "    return g\n")
    top, inner = edges("app.pkg.other", source, known, "app/pkg/other.py")
    assert top == ["app.a", "app.b", "app", "app.pkg.part", "app.pkg", "app.c"]
    assert inner == ["app.pkg.part"]


def test_imports_for_the_type_checker_are_no_edge():
    known = {"app", "app.a", "app.b", "app.c", "app.d"}
    source = ("import typing\n"
              "from typing import TYPE_CHECKING\n"
              "if TYPE_CHECKING:\n"
              "    from app import a\n"                 # never runs
              "else:\n"
              "    from app import b\n"                 # runs
              "if typing.TYPE_CHECKING:\n"
              "    import app.c\n"                      # never runs
              "def f():\n"
              "    if TYPE_CHECKING:\n"
              "        from app import d\n"             # never runs, inside a function either
              "    from app import c\n")
    top, inner = edges("app.x", source, known, "app/x.py")
    assert top == ["app.b"]
    assert inner == ["app.c"]


def test_the_cycles_and_the_comparison():
    groups = components({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}, "e": set()})
    assert sorted(sorted(g) for g in groups) == [["a", "b", "c"], ["d"], ["e"]]
    more, fewer = compare({"inside_functions": {"app.x": 3, "app.new": 1}, "largest_cycle": 5, "module_level_cycles": 1},
                          {"inside_functions": {"app.x": 2, "app.gone": 4}, "largest_cycle": 6, "module_level_cycles": 1})
    assert more == ["app.new: 1 Importe in Funktionen statt 0", "app.x: 3 Importe in Funktionen statt 2"]
    assert fewer == ["app.gone: 0 Importe in Funktionen statt 4", "largest_cycle: 5 statt 6"]


def update():
    now = measure()
    more, _ = compare(now, rest()) if os.path.exists(REST) else ([], [])
    if more:  # the list only shrinks: a new import inside a function is moved, not written down
        print("Mehr als in der Liste, sie wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(now, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(now['inside_functions'].values())} Importe der App in Funktionen in {len(now['inside_functions'])} "
          f"Modulen; größter Zyklus {now['largest_cycle']} Module; {now['module_level_cycles']} Zyklen auf Modulebene")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
