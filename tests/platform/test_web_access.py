"""Where the request is read, kept by a ratchet.

Logic does not know the request: it gets what it needs as arguments and gives back what it found, so it can be
called from a page, a job or a test alike. The request (`request`, `session`) and the answers that belong to a page
(`flash`, `redirect`, `abort`) are for the web layer:

- modules with routes (`<name>_page.py`, `pages.py`, the parts of the packages with one module per tab),
- `<name>_web.py`: what a field needs of the request without being a page: guards, the session, the way back
  (`accounts_web.need_fresh`, `twofactor_web.gate`), next to the logic in `<name>.py`,
- the steps of `app/factory/`, which build the app around the request,
- a module that makes a blueprint (`base.py` of a package with one module per tab): its helpers are those of the
  pages themselves (load the survey or answer 404, the way back),
- the few modules that stand around every page and have no logic to call from elsewhere (AROUND, each with its reason).

Every other module is counted: how often it names one of the five, taken from flask (a parameter or variable of the
same name does not count). The counts of today stand in tests/web_rest.json and only become fewer: one more in a
module fails here, and after moving a use into the web layer

    python tests/platform/test_web_access.py --update

lowers the count. Never raise a count or add a module by hand.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import _is_route, modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "web_rest.json")
NAMES = {"request", "session", "flash", "redirect", "abort"}
# what stands around every page: it is the request's side by its task, a job or a test has nothing to call there
AROUND = {
    "app.hosts": "which address a request came to (researchers, participants, interviewers) and the way across",
    "app.url_names": "an address of before leads to its English one",
    "app.errors": "the error pages 403, 404 and 500",
    "app.cookies": "the session cookie under its name",
    "app.sessions": "the sign-in sessions kept on the server, bound to the browser's session",
    "app.autosave": "forms that save by themselves: what the page's script sent with the form",
    "app.ai_fetch": "AI calls sent by the page's own script: their messages go back with the answer",
}


def web_layer(name, tree):
    """Whether the module belongs to the web layer: by its name, or because it has a route."""
    last = name.rpartition(".")[2]
    if last.endswith(("_web", "_page")) or last == "pages" or name.startswith("app.factory.") or name in AROUND:
        return True
    if any(isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "Blueprint"
           for n in ast.walk(tree)):
        return True
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(_is_route(d) for d in n.decorator_list)
               for n in ast.walk(tree))


def uses(source, path="<source>"):
    """How often the module names request, session, flash, redirect or abort of flask."""
    tree = ast.parse(source, path)
    taken = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "flask"
             for a in n.names if a.name in NAMES}
    if not taken:
        return 0

    def count(node, hidden):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            own = {a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg)}
            if not isinstance(node, ast.Lambda):
                own |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            hidden = hidden | own
        found = int(isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
                    and node.id in taken and node.id not in hidden)
        return found + sum(count(child, hidden) for child in ast.iter_child_nodes(node))

    return count(tree, frozenset())


def now():
    """{module: uses}, only modules outside the web layer that have one."""
    counts = {}
    for name, path in modules().items():
        with open(path, encoding="utf-8") as f:
            source = f.read()
        if web_layer(name, ast.parse(source, path)):
            continue
        found = uses(source, path)
        if found:
            counts[name] = found
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_new_use_of_the_request_outside_the_web_layer():
    allowed = rest()
    more = [f"{name}: {count} statt {allowed.get(name, 0)}" for name, count in sorted(now().items())
            if count > allowed.get(name, 0)]
    assert not more, ("request, session, flash, redirect und abort stehen in Seiten oder in <name>_web.py, nicht in "
                      "der Logik (tests/platform/test_web_access.py): " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    counts = now()
    fewer = [f"{name}: {counts.get(name, 0)} statt {count}" for name, count in sorted(rest().items())
             if counts.get(name, 0) < count]
    assert not fewer, ("Weniger Zugriffe auf die Anfrage als in tests/web_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_web_access.py --update (" + "; ".join(fewer[:5]) + ")")


def test_a_web_module_keeps_to_its_field():
    """<name>_web.py stands beside <name>.py: it is the request's side of that field, no place for anything."""
    known = modules()
    alone = sorted(name for name in known if name.endswith("_web") and name[:-len("_web")] not in known)
    assert not alone, "ohne das Modul, zu dem es gehört: " + ", ".join(alone)


def test_the_rule_sees_what_it_should():
    source = (
        "from flask import abort, request, session as web_session, url_for\n"
        "\n\n"
        "def guard(survey):\n"
        "    if request.method == 'POST' and not web_session.get('x'):\n"      # 2
        "        abort(403)\n"                                                 # 3
        "    return url_for('a')\n"                                            # not one of the five
        "\n\n"
        "def send(request):\n"                                                 # a parameter of the same name
        "    return request.url\n"
        "\n\n"
        "def later():\n"
        "    from flask import flash\n"
        "    flash('x')\n"                                                     # 4
        "    return lambda session: session.get('y')\n"
    )
    assert uses(source) == 4
    assert uses("def f(request):\n    return request.args\n") == 0
    assert web_layer("app.accounts_web", ast.parse("")) and web_layer("app.diary.pages", ast.parse(""))
    assert web_layer("app.x", ast.parse("@bp.route('/a')\ndef a():\n    pass\n")) and not web_layer("app.x", ast.parse(""))
    assert web_layer("app.x.base", ast.parse("bp = Blueprint('x', __name__)\n")) and web_layer("app.hosts", ast.parse(""))


def test_what_stands_around_every_page_is_there():
    known = modules()
    gone = sorted(name for name in AROUND if name not in known)
    assert not gone, "in AROUND, aber kein Modul mehr: " + ", ".join(gone)


if __name__ == "__main__":
    if "--update" in sys.argv:
        before, found = (rest() if os.path.exists(REST) else None), now()
        if before is not None:  # only downwards
            found = {name: min(count, before[name]) for name, count in found.items() if name in before}
        with open(REST, "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(sorted(found.items())), f, indent=2, ensure_ascii=False)
            f.write("\n")
    counts = now()
    print(f"{sum(counts.values())} Zugriffe auf die Anfrage außerhalb der Web-Schicht in {len(counts)} Modulen")
