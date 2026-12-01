"""What a route does, kept by a ratchet: the content, not the length.

A route reads the request, asks the logic and answers. tests/platform/test_route_length.py only sees how long it is;
a route can be short and still do the work of the logic itself, and a long function moved out of a route is no
better for it (Ralf, 2026-12-01). So three rules read what routes and their parts do (a part: a private function a
route returns the answer of, tests/platform/test_transactions.py):

- "queries": a route makes no query. `db.select`, `db.delete`, `db.update`, `db.insert` and `db.session.execute`,
  `.scalar`, `.scalars` belong to the logic, which a job or a test can call without a request. Loading the one row
  the address names (`db.session.get(Model, id)`) is the route's own.
- "actions": a function handles one action. A chain over what a form's button sent (`action = request.form.get(
  "action")`, then `if action == "rename": ... elif action == "delete": ...`) with more than LIMIT branches that do
  their work themselves is several routes in one; a branch that only hands on (`return _rename(org)`) does not count.
- "writes": a route changes no row itself. `row.name = ...`, `db.session.add(...)` and `db.session.delete(...)` are
  the rules of the field and stand in the logic (`orgs.rename(org, name)`), where they hold for every caller.

What does not keep to them today stands in tests/route_content_rest.json, per rule and function with its count. The
counts only become fewer: one more fails here, and after moving something into the logic

    python tests/platform/test_route_content.py --update

lowers the count or takes the function off. Never raise a count or add a function by hand.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import _is_route, modules  # noqa: E402
from tests.platform.test_transactions import _named_elsewhere, route_parts  # noqa: E402

REST = os.path.join(ROOT, "tests", "route_content_rest.json")
RULES = ("queries", "actions", "writes")
LIMIT = 3  # branches of one chain over a button that do their work themselves
SAID = {
    "queries": "Eine Route stellt keine Abfragen; sie fragt die Logik",
    "actions": f"Eine Funktion behandelt eine Aktion; mehr als {LIMIT} Zweige über einen Knopf sind mehrere Routen",
    "writes": "Eine Route ändert keine Zeilen selbst; das tut die Logik",
}


def _db_session(node):
    return (isinstance(node, ast.Attribute) and node.attr == "session" and isinstance(node.value, ast.Name)
            and node.value.id == "db")


def queries(fn):
    """How many queries the function makes itself."""
    found = 0
    for node in ast.walk(fn):
        func = node.func if isinstance(node, ast.Call) else None
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr in ("select", "delete", "update", "insert") and isinstance(func.value, ast.Name) and func.value.id == "db":
            found += 1
        elif func.attr in ("execute", "scalar", "scalars", "query") and _db_session(func.value):
            found += 1
    return found


def _from_request(fn):
    """The names the function reads from the form, the address or the JSON of the request."""
    names = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and any(
                isinstance(x, ast.Attribute) and x.attr in ("form", "args", "values", "json") and isinstance(x.value, ast.Name)
                and x.value.id == "request" for x in ast.walk(node.value)):
            names |= {t.id for target in node.targets for t in ast.walk(target) if isinstance(t, ast.Name)}
    return names


def _hands_on(body):
    """Whether a branch only hands on: one statement that returns or calls something."""
    return len(body) == 1 and isinstance(body[0], (ast.Return, ast.Expr, ast.Raise))


def actions(fn):
    """The branches over one name of the request that do their work themselves, counted by the values they ask for;
    0 while they are at most LIMIT."""
    names = _from_request(fn)
    values = {}
    for node in ast.walk(fn):
        if not isinstance(node, ast.If) or _hands_on(node.body):
            continue
        for test in ast.walk(node.test):
            if isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id in names:
                for const in (c for comparator in test.comparators for c in ast.walk(comparator)):
                    if isinstance(const, ast.Constant) and isinstance(const.value, str):
                        values.setdefault(test.left.id, set()).add(const.value)
    most = max((len(found) for found in values.values()), default=0)
    return most if most > LIMIT else 0


def writes(fn):
    """How many rows the function changes itself: an attribute set on an object, and add or delete of the session."""
    found = 0
    for node in ast.walk(fn):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for one in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]):
                    if (isinstance(one, ast.Attribute) and isinstance(one.value, ast.Name)
                            and one.value.id not in ("g", "session", "request", "self", "response_", "resp")):
                        found += 1
        func = node.func if isinstance(node, ast.Call) else None
        if isinstance(func, ast.Attribute) and func.attr in ("add", "add_all", "delete") and _db_session(func.value):
            found += 1
    return found


COUNT = {"queries": queries, "actions": actions, "writes": writes}


def read(source, path="<source>", elsewhere=frozenset()):
    """{rule: {function: count}} of the routes and their parts in one module."""
    tree = ast.parse(source, path)
    parts = route_parts(tree, elsewhere)
    found = {rule: {} for rule in RULES}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(_is_route(d) for d in node.decorator_list) and node.name not in parts:
            continue
        for rule in RULES:
            count = COUNT[rule](node)
            if count:
                found[rule][node.name] = max(count, found[rule].get(node.name, 0))
    return found


def now():
    """{rule: {"module.function": count}} of everything that does not keep to a rule."""
    sources = {}
    for name, path in modules().items():
        with open(path, encoding="utf-8") as f:
            sources[name] = f.read()
    named = _named_elsewhere(sources)
    counts = {rule: {} for rule in RULES}
    for name, path in modules().items():
        found = read(sources[name], path, named.get(name, set()) | named.get("*", set()))
        for rule in RULES:
            for function, count in found[rule].items():
                counts[rule][f"{name}.{function}"] = count
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_route_takes_on_more_of_the_logic():
    allowed, counts = rest(), now()
    for rule in RULES:
        more = [f"{name}: {count} statt {allowed[rule].get(name, 0)}" for name, count in sorted(counts[rule].items())
                if count > allowed[rule].get(name, 0)]
        assert not more, f"{SAID[rule]} (tests/platform/test_route_content.py, „{rule}“): " + "; ".join(more[:8])


def test_the_rest_list_only_shrinks():
    allowed, counts = rest(), now()
    fewer = [f"{rule} {name}: {counts[rule].get(name, 0)} statt {count}" for rule in RULES
             for name, count in sorted(allowed[rule].items()) if counts[rule].get(name, 0) < count]
    assert not fewer, ("Routen tun weniger selbst als in tests/route_content_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_route_content.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_rules_see_what_they_should():
    source = (
        "@bp.route('/a', methods=['POST'])\n"
        "def page(org_id):\n"
        "    org = db.session.get(Org, org_id)\n"                        # the row the address names: no query
        "    action = request.form.get('action')\n"
        "    if action == 'rename':\n"
        "        org.name = request.form['name']\n"                      # write 1
        "        db.session.commit()\n"
        "    elif action == 'add':\n"
        "        rows = db.session.scalars(db.select(Row)).all()\n"      # queries 1 and 2
        "        db.session.add(Row(n=len(rows)))\n"                     # write 2
        "    elif action in ('hide', 'show'):\n"
        "        g.shown = action == 'show'\n"
        "        flash('x')\n"
        "    elif action == 'delete':\n"
        "        return _delete(org)\n"                                  # hands on: no branch of its own
        "    return _answer(org)\n"
        "\n\n"
        "def _delete(org):\n"                                            # a part of the route
        "    db.session.delete(org)\n"                                   # its write
        "    return redirect('/')\n"
        "\n\n"
        "def _answer(org):\n"
        "    return render_template('a.html', org=orgs.view(org))\n"
        "\n\n"
        "def helper(org):\n"                                             # no route and no part: not read
        "    org.name = db.session.scalar(db.select(Org.name))\n"
    )
    assert read(source) == {"queries": {"page": 2}, "actions": {"page": 4}, "writes": {"page": 2, "_delete": 1}}
    three = source.replace("    elif action in ('hide', 'show'):\n        g.shown = action == 'show'\n        flash('x')\n", "")
    assert read(three)["actions"] == {}  # two branches of their own: within the limit


if __name__ == "__main__":
    if "--update" in sys.argv:
        before, found = (rest() if os.path.exists(REST) else None), now()
        if before is not None:  # only downwards: a function that grew or is new stays for the test to refuse
            found = {rule: {name: min(count, before[rule][name]) for name, count in found[rule].items()
                            if name in before[rule]} for rule in RULES}
        with open(REST, "w", encoding="utf-8", newline="\n") as f:
            json.dump({rule: dict(sorted(found[rule].items())) for rule in RULES}, f, indent=2, ensure_ascii=False)
            f.write("\n")
    counts = now()
    print("; ".join(f"{rule}: {sum(counts[rule].values())} in {len(counts[rule])} Funktionen" for rule in RULES))
