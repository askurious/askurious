"""The layers of the code, kept by a ratchet (architecture review 2026-11-29, E2).

Two rules, read from the syntax tree of every module under app/ (imports inside functions count like those at the
top: they are how the code avoids import cycles today, and a rule that looked only at the top would see none):

- The computing core stays free of the web and the database. The modules named under "core" in tests/layers_rest.json
  import neither Flask nor SQLAlchemy, neither app.models nor app.extensions themselves. So an estimation, a design
  or a statistic runs in a job, on the Rechenknecht (app/compute_node.py) or in a test without an app. The list only
  grows: a module that becomes free joins it with --update, and one that is on it does not leave. What a module of
  the core imports from the app is not followed further: app.lang and app.units (the language of a text, the
  format of a number) read the request where there is one and are imported by many of them.
- Logic does not depend on pages. A module without routes does not import a module with routes: what two parts
  need belongs in a module without routes (CLAUDE.md, "Packages instead of one big file"). The imports that break
  this today stand under "upward" in tests/layers_rest.json, per importing module. That list only shrinks: a new
  one fails here, and after moving a helper

      python tests/platform/test_layers.py --update

  takes its entry out. Never add an entry by hand.

Left out: app/__init__.py and its steps in app/factory/ (create_app registers every blueprint) and the __init__.py
of a package (it re-exports the names of its modules). An import of a package itself (`from app.surveys import get_survey`) counts as the package,
not as the module the name comes from.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REST = os.path.join(ROOT, "tests", "layers_rest.json")
SKIP_DIRS = {"static", "templates", "data", "__pycache__"}
# what the computing core does not import: the web framework and its extensions, the ORM, the models and the session
OUTSIDE = ("flask", "flask_login", "flask_wtf", "flask_sqlalchemy", "sqlalchemy", "werkzeug", "alembic")
INSIDE = ("app.models", "app.extensions")
ROUTE_METHODS = ("get", "post", "put", "patch", "delete")


def modules():
    """{module name: path} of every Python file under app/."""
    found = {}
    for folder, dirs, files in os.walk(os.path.join(ROOT, "app")):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            dotted = os.path.relpath(path, ROOT)[:-3].replace(os.sep, ".")
            found[dotted[:-len(".__init__")] if dotted.endswith(".__init__") else dotted] = path
    return found


def _is_route(decorator):
    """@bp.route(...), @cron_bp.post(...): a view of a blueprint or of the app."""
    if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)):
        return False
    owner = decorator.func.value
    name = owner.id if isinstance(owner, ast.Name) else owner.attr if isinstance(owner, ast.Attribute) else ""
    return decorator.func.attr == "route" or (decorator.func.attr in ROUTE_METHODS
                                               and (name == "app" or name.endswith("bp")))


def read(name, path, known):
    """(modules of the app it imports, outside packages it imports, has routes) of one module."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), path)
    package = name if path.endswith("__init__.py") else name.rpartition(".")[0]
    inside, outside, routes = set(), set(), False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                (inside if alias.name in known else outside).add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                parts = parts[:len(parts) - (node.level - 1)]
                base = ".".join(parts + ([base] if base else []))
            for alias in node.names:
                target = base + "." + alias.name
                if target in known:
                    inside.add(target)
                elif base in known:
                    inside.add(base)
                else:
                    outside.add(base)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            routes = routes or any(_is_route(d) for d in node.decorator_list)
    inside.discard(name)
    return inside, outside, routes


def graph():
    known = modules()
    return {name: read(name, path, known) for name, path in known.items()}, known


def _plain(name, known):
    """Not create_app's module or one of its steps, and not the __init__.py of a package."""
    return name != "app" and not name.startswith("app.factory.") and not known[name].endswith("__init__.py")


def free(found):
    """The modules that touch neither the web nor the database themselves."""
    alone = {name for name, (inside, outside, _routes) in found.items()
             if not (name + ".").startswith("app.factory.")  # the steps of create_app are no computing code
             and not any(o == p or o.startswith(p + ".") for o in outside for p in OUTSIDE)
             and not inside & set(INSIDE)}
    # a package counts with all of its modules: the __init__.py of app/models imports only its own parts
    return {name for name in alone if all(other in alone for other in found if other.startswith(name + "."))}


def upward_now(found, known):
    """{module without routes: [modules with routes it imports]}."""
    with_routes = {name for name, (_inside, _outside, routes) in found.items() if routes}
    result = {}
    for name, (inside, _outside, routes) in found.items():
        if routes or not _plain(name, known):
            continue
        targets = sorted(inside & with_routes)
        if targets:
            result[name] = targets
    return result


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_the_core_stays_free_of_web_and_database():
    found, _known = graph()
    core = set(rest()["core"])
    gone = sorted(core - set(found))
    assert not gone, "In tests/layers_rest.json unter core, aber nicht mehr im Code: " + ", ".join(gone)
    problems = []
    for name in sorted(core - free(found)):
        inside, outside, _routes = found[name]
        reasons = sorted({o for o in outside if any(o == p or o.startswith(p + ".") for p in OUTSIDE)}
                         | (inside & set(INSIDE)))
        problems.append(f"{name} importiert {', '.join(reasons)}")
    assert not problems, ("Der Rechenkern bleibt ohne Flask, SQLAlchemy, app.models und app.extensions "
                          "(tests/platform/test_layers.py): " + "; ".join(problems))


def test_no_new_import_from_logic_to_pages():
    found, known = graph()
    allowed = rest()["upward"]
    new = [f"{name} -> {target}" for name, targets in sorted(upward_now(found, known).items())
           for target in targets if target not in allowed.get(name, ())]
    assert not new, ("Ein Modul ohne Routen importiert ein Modul mit Routen; der Helfer gehört in ein Modul ohne "
                     "Routen (tests/platform/test_layers.py): " + "; ".join(new))


def test_the_rest_list_only_shrinks():
    found, known = graph()
    now = upward_now(found, known)
    stale = [f"{name} -> {target}" for name, targets in sorted(rest()["upward"].items())
             for target in targets if target not in now.get(name, ())]
    assert not stale, ("Weniger Importe von unten nach oben als in tests/layers_rest.json notiert, bitte die Liste "
                       "senken: python tests/platform/test_layers.py --update (" + "; ".join(stale[:5]) + ")")


def test_the_rules_see_what_they_should(tmp_path):
    """The reading itself: routes, imports inside functions, relative imports."""
    known = {"app": "", "app.extensions": "", "app.pages": "", "app.logic": "", "app.pack": "", "app.pack.base": ""}
    source = tmp_path / "logic.py"
    source.write_text("import numpy as np\nfrom app.extensions import db\n\n\ndef f():\n    from app import pages\n"
                      "    from flask import request\n", encoding="utf-8")
    assert read("app.logic", str(source), known) == ({"app.extensions", "app.pages"}, {"numpy", "flask"}, False)
    source.write_text("from .base import bp\nfrom . import base\nfrom .. import logic\n\n\n@bp.route('/')\n"
                      "def index():\n    return ''\n", encoding="utf-8")
    assert read("app.pack.pages", str(source), known) == ({"app.pack.base", "app.logic"}, set(), True)
    source.write_text("import functools\n\n\n@functools.lru_cache(maxsize=None)\ndef f():\n    return cache.get(1)\n",
                      encoding="utf-8")
    assert read("app.logic", str(source), known)[2] is False
    found = {"a": (set(), {"numpy"}, False), "b": ({"a"}, set(), False), "c": ({"d"}, set(), False),
             "d": (set(), {"flask.globals"}, False), "e": ({"app.models"}, set(), False)}
    assert free(found) == {"a", "b", "c"}
    found.update({"p": (set(), set(), False), "p.x": (set(), {"sqlalchemy.orm"}, False), "q": (set(), set(), False),
                  "q.x": (set(), set(), False)})
    assert free(found) == {"a", "b", "c", "q", "q.x"}


def update():
    found, known = graph()
    try:
        kept = set(rest()["core"]) & set(found)  # a module on the list stays on it (the test says why it fails)
    except FileNotFoundError:
        kept = set()
    data = {"core": sorted(kept | free(found)), "upward": dict(sorted(upward_now(found, known).items()))}
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    count = sum(len(targets) for targets in data["upward"].values())
    print(f"{len(data['core'])} Module im Rechenkern, {count} Importe von unten nach oben in "
          f"{len(data['upward'])} Modulen")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
