"""How long a route may be, kept by a ratchet.

A route reads the request, asks the logic and answers: with a page, a redirect or JSON. One that does much more
itself is hard to read and cannot be tested without a request. So no route is longer than LIMIT lines, from its
`def` to its last line; what it needs beyond that stands in functions it calls: logic in a module without routes,
the answer to one kind of request in a part of the route (`return _part(...)`, tests/platform/test_transactions.py).

The routes longer than that today stand in tests/routes_rest.json with their length. The list only shrinks: a route
on it does not grow, a new one does not come onto it, and after shortening one

    python tests/platform/test_route_length.py --update

lowers its number or takes it off. Never raise a number or add a route by hand.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import _is_route, modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "routes_rest.json")
LIMIT = 100


def lengths(source, path="<source>"):
    """{name of a route: its lines}, read from the syntax tree; routes defined inside a function count too."""
    found = {}
    for node in ast.walk(ast.parse(source, path)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(_is_route(d) for d in node.decorator_list):
            found[node.name] = max(found.get(node.name, 0), node.end_lineno - node.lineno + 1)
    return found


def now():
    """{"module.route": lines} of every route longer than LIMIT."""
    long = {}
    for name, path in modules().items():
        with open(path, encoding="utf-8") as f:
            for route, lines in lengths(f.read(), path).items():
                if lines > LIMIT:
                    long[f"{name}.{route}"] = lines
    return long


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_route_grows_beyond_the_limit():
    allowed = rest()
    more = [f"{name}: {lines} Zeilen" + (f" statt {allowed[name]}" if name in allowed else "")
            for name, lines in sorted(now().items()) if lines > allowed.get(name, LIMIT)]
    assert not more, (f"Eine Route hat höchstens {LIMIT} Zeilen; was sie darüber hinaus braucht, steht in Funktionen, "
                      "die sie aufruft (tests/platform/test_route_length.py): " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    lines = now()
    shorter = [f"{name}: {lines.get(name, 0) or 'höchstens ' + str(LIMIT)} statt {noted}"
               for name, noted in sorted(rest().items()) if lines.get(name, 0) < noted]
    assert not shorter, ("Routen sind kürzer als in tests/routes_rest.json notiert, bitte die Liste senken: "
                         "python tests/platform/test_route_length.py --update (" + "; ".join(shorter[:5]) + ")")


def test_the_rule_sees_what_it_should():
    """The reading itself: the length runs from `def` to the last line, without the decorators; other functions
    and the parts a route calls do not count."""
    source = (
        "@bp.route('/a')\n"
        "@login_required\n"
        "def page():\n"                      # line 3
        "    x = 1\n"
        "    return _part(x)\n"              # line 5
        "\n\n"
        "def _part(x):\n"
        "    return x\n"
        "\n\n"
        "@cron_bp.post('/run')\n"
        "def run():\n"                       # line 13
        "    return (\n"
        "        'ok'\n"
        "    )\n"                            # line 16
        "\n\n"
        "@cache.memoize(60)\n"
        "def cached():\n"
        "    return 1\n"
    )
    assert lengths(source) == {"page": 3, "run": 4}


if __name__ == "__main__":
    if "--update" in sys.argv:
        before, found = (rest() if os.path.exists(REST) else None), now()
        if before is not None:  # only downwards: a route that grew or is new stays for the test to refuse
            found = {name: min(lines, before[name]) for name, lines in found.items() if name in before}
        with open(REST, "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(sorted(found.items())), f, indent=2, ensure_ascii=False)
            f.write("\n")
    long = now()
    print(f"{len(long)} Routen über {LIMIT} Zeilen")
