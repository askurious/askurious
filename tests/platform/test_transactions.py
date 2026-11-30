"""Where a transaction ends, kept by a ratchet (architecture review 2026-11-29, E6).

The rule: `db.session.commit()` stands in a route or in a job, not in a helper. A helper that commits ends the
transaction of whoever calls it: the caller can no longer take two steps back together, and a second caller gets a
half-written state when its own next step fails. So a helper changes the session (`add`, `flush`) and leaves the
commit to the request or the job that called it.

Read from the syntax tree of every module under app/. A commit counts as fine when it stands

- inside a function with a route (`@bp.route`, `@bp.post` and so on, as tests/platform/test_layers.py reads them),
  also inside a function defined in it, or
- inside a part of a route: a function of the module whose name starts with "_", which only routes (or other
  parts) of its module call, each time as `return _part(...)`, and no other module names. It answers the request in
  the route's stead, so its commit ends the request's transaction just as the route's own would, or
- on a line marked `# commit: job`: the entry point of a background job, a data step at the start or a thread of
  its own, which has no request and so has to end its own transaction. The mark is for such an entry point only,
  not for a helper a route calls.

The commits that break this today stand in tests/commits_rest.json, as a count per module. The list only shrinks:
one more in a module fails here, and after moving a commit to its route or job

    python tests/platform/test_transactions.py --update

lowers the count. Never raise a count or add a module by hand.

Counted is the session of the app (`db.session.commit()`), not a connection of its own (app/migrations.py).
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import _is_route, modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "commits_rest.json")
MARK = "# commit: job"


def _is_commit(node):
    """db.session.commit()"""
    func = node.func if isinstance(node, ast.Call) else None
    return (isinstance(func, ast.Attribute) and func.attr == "commit"
            and isinstance(func.value, ast.Attribute) and func.value.attr == "session"
            and isinstance(func.value.value, ast.Name) and func.value.value.id == "db")


def route_parts(tree, elsewhere=frozenset()):
    """The names of the top-level functions that are parts of a route (see above). elsewhere: names other modules use."""
    top = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    routes = {name for name, n in top.items() if any(_is_route(d) for d in n.decorator_list)}
    uses = {}  # name of a private function: [(the top-level function it is named in, as `return name(...)`)]
    for name, fn in top.items():
        returned = {id(r.value.func) for r in ast.walk(fn) if isinstance(r, ast.Return)
                    and isinstance(r.value, ast.Call) and isinstance(r.value.func, ast.Name)}
        for node in ast.walk(fn):
            if isinstance(node, ast.Name) and node.id in top and node.id.startswith("_") and node.id != name:
                uses.setdefault(node.id, []).append((name, id(node) in returned))
    for node in tree.body:  # named outside any function: no part
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id in uses:
                    uses[sub.id].append(("", False))
    parts, grew = set(), True
    while grew:
        grew = False
        for name, where in uses.items():
            if (name not in parts and name not in routes and name not in elsewhere
                    and all(returned and (by in routes or by in parts) for by, returned in where)):
                parts.add(name)
                grew = True
    return parts


def outside(source, path="<source>", elsewhere=frozenset()):
    """The lines of the commits that stand neither in a route (or a part of one) nor on a marked line."""
    lines = source.splitlines()
    found = []
    tree = ast.parse(source, path)
    parts = route_parts(tree, elsewhere)

    def walk(node, in_route):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            in_route = (in_route or any(_is_route(d) for d in node.decorator_list)
                        or (node in tree.body and node.name in parts))
        elif _is_commit(node) and not in_route and MARK not in lines[node.lineno - 1]:
            found.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            walk(child, in_route)

    walk(tree, False)
    return found


def _named_elsewhere(sources):
    """{module: names starting with "_" that another module reads from it (module._name, from module import _name)}"""
    out = {}
    for name, source in sources.items():
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    if alias.name.startswith("_"):
                        out.setdefault(node.module, set()).add(alias.name)
            elif isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__"):
                out.setdefault("*", set()).add(node.attr)  # x._name: which module x is stays open, so any
    return out


def now():
    """{module: number of commits outside a route or job}, only modules that have one."""
    sources = {}
    for name, path in modules().items():
        with open(path, encoding="utf-8") as f:
            sources[name] = f.read()
    named = _named_elsewhere(sources)
    counts = {}
    for name, path in modules().items():
        count = len(outside(sources[name], path, named.get(name, set()) | named.get("*", set())))
        if count:
            counts[name] = count
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_new_commit_outside_route_or_job():
    allowed = rest()
    more = [f"{name}: {count} statt {allowed.get(name, 0)}" for name, count in sorted(now().items())
            if count > allowed.get(name, 0)]
    assert not more, ("db.session.commit() steht in einer Route oder in einem Job, nicht in einem Helfer "
                      "(tests/platform/test_transactions.py): " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    counts = now()
    fewer = [f"{name}: {counts.get(name, 0)} statt {count}" for name, count in sorted(rest().items())
             if counts.get(name, 0) < count]
    assert not fewer, ("Weniger commits außerhalb von Routen als in tests/commits_rest.json notiert, bitte die Liste "
                       "senken: python tests/platform/test_transactions.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_rule_sees_what_it_should():
    """The reading itself: routes, functions inside a route, the mark, other commits."""
    source = (
        "@bp.route('/a')\n"
        "def page():\n"
        "    db.session.commit()\n"                 # in a route
        "    def later():\n"
        "        db.session.commit()\n"             # in a function of a route
        "    with_lock(lambda: db.session.commit())\n"
        "\n\n"
        "@cron_bp.post('/run')\n"
        "@login_required\n"
        "def run():\n"
        "    db.session.commit()\n"
        "\n\n"
        "def helper():\n"
        "    db.session.commit()\n"                 # line 16: a helper
        "    connection.commit()\n"                 # not the session of the app
        "    db.session.flush()\n"
        "\n\n"
        "def job():\n"
        "    db.session.commit()  # commit: job\n"
        "\n\n"
        "class Store:\n"
        "    def save(self):\n"
        "        if True:\n"
        "            db.session.commit()\n"         # line 28: a method
        "\n\n"
        "@cache.memoize(60)\n"
        "def cached():\n"
        "    db.session.commit()\n"                 # line 33: a decorator that is no route
    )
    assert outside(source) == [16, 28, 33]


def test_a_part_of_a_route_is_read_as_the_route():
    """A private function that only routes return the answer of is part of them; one that a route calls for a
    value, that something else calls too, or that another module names stays a helper."""
    source = (
        "@bp.post('/a')\n"
        "def page():\n"
        "    if x:\n"
        "        return _save(1)\n"
        "    return _other(2)\n"
        "\n\n"
        "def _save(n):\n"
        "    db.session.commit()\n"                 # part of the route
        "    return _next(n)\n"
        "\n\n"
        "def _next(n):\n"
        "    db.session.commit()\n"                 # part of a part
        "\n\n"
        "def _other(n):\n"
        "    db.session.commit()\n"                 # line 18: also called for a value below
        "\n\n"
        "@bp.get('/b')\n"
        "def other_page():\n"
        "    value = _other(3)\n"
        "    return value\n"
        "\n\n"
        "def _shared():\n"
        "    db.session.commit()\n"                 # line 28: another module names it
        "\n\n"
        "@bp.get('/c')\n"
        "def third():\n"
        "    return _shared()\n"
    )
    assert outside(source, elsewhere={"_shared"}) == [18, 28]


def update():
    counts = dict(sorted(now().items()))
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(counts, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(counts.values())} commits außerhalb von Routen in {len(counts)} Modulen")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
