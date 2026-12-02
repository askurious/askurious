"""How branched a function of app/ may be, kept by a ratchet (code quality review 2026-12-02, E1).

The measure is the cyclomatic complexity of McCabe, as ruff counts it (rule C901, `lint.mccabe.max-complexity`): one
plus every branch (if, elif, for, while, except, with, a boolean operator in a condition, a case of match). A function
above LIMIT is hard to read, to test and to change; new code keeps every function at LIMIT or below and splits a long
one into named steps (a function per step, a table of handlers instead of a chain of elif) rather than adding branches.

The functions above LIMIT today stand in tests/complexity_rest.json as "module:qualified.name" -> complexity. The list
only shrinks: a function above LIMIT that is not in it fails here, and so does a listed one whose complexity rose.
After splitting one

    python tests/platform/test_complexity.py --update

lowers its value or drops it; a function renamed or split into others simply drops out. Never raise a value or add a
function by hand.

C901 is not in the `select` of ruff.toml: tests/platform/test_ruff.py keeps the other rules, this test the complexity.
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.helpers.bounded_run import run  # noqa: E402

REST = os.path.join(ROOT, "tests", "complexity_rest.json")
LIMIT = 20
TIMEOUT = 300
_MESSAGE = re.compile(r"`(?P<name>[^`]+)` is too complex \((?P<cc>\d+) > \d+\)")


def qualified_names(source):
    """{(line, name) of a def: its qualified name (Class.method, outer.inner)}"""
    out = {}

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    out[(child.lineno, child.name)] = name
                walk(child, name + ".")
            else:
                walk(child, prefix)

    walk(ast.parse(source), "")
    return out


def _module(path):
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    return rel[:-3].replace("/", ".").removesuffix(".__init__")


def measure():
    """{"module:qualified.name": complexity} for every function of app/ above LIMIT."""
    try:
        import ruff  # noqa: F401 - only whether it is installed
    except ImportError:
        raise AssertionError(f"ruff fehlt in {sys.executable}: pip install -r requirements-dev.txt "
                             "(oder python tools/test_venv.py <Ordner>)") from None
    done = run([sys.executable, "-m", "ruff", "check", "--no-cache", "--select", "C901", "--config",
                f"lint.mccabe.max-complexity={LIMIT}", "--output-format", "json", "--exit-zero", "app"],
               timeout=TIMEOUT, cwd=ROOT)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    names, out = {}, {}
    for item in json.loads(done.stdout.decode("utf-8")):
        path = item["filename"]
        if path not in names:
            with open(path, encoding="utf-8") as f:
                names[path] = qualified_names(f.read())
        found = _MESSAGE.search(item["message"])
        assert found, item["message"]
        place = (item["location"]["row"], found.group("name"))  # ruff points at the name of the def
        name = names[path].get(place, found.group("name"))
        key = f"{_module(path)}:{name}"
        out[key] = max(out.get(key, 0), int(found.group("cc")))
    return dict(sorted(out.items()))


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def compare(now, allowed):
    """(more, fewer): lines for every function above the list (or not in it), and below it (or gone)."""
    more, fewer = [], []
    for name in sorted(set(now) | set(allowed)):
        n, m = now.get(name, 0), allowed.get(name, LIMIT)
        if name in now and n > m:
            more.append(f"{name}: {n} statt {m if name in allowed else f'höchstens {LIMIT}'}")
        elif name in allowed and n < m:
            fewer.append(f"{name}: {n or f'höchstens {LIMIT}'} statt {m}")
    return more, fewer


def test_no_function_more_complex_than_allowed():
    more, _ = compare(measure(), rest())
    assert not more, (f"Funktionen über der Komplexität {LIMIT} oder über ihrem Wert in tests/complexity_rest.json; "
                      "bitte in benannte Schritte teilen (tests/platform/test_complexity.py): " + "; ".join(more[:20]))


def test_the_rest_list_only_shrinks():
    _, fewer = compare(measure(), rest())
    assert not fewer, ("Weniger komplexe Funktionen als in tests/complexity_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_complexity.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_comparison_and_the_names():
    more, fewer = compare({"app.a:f": 25, "app.a:g": 30, "app.b:h": 21},
                          {"app.a:f": 25, "app.a:g": 28, "app.c:gone": 40, "app.b:k": 22})
    assert more == ["app.a:g: 30 statt 28", "app.b:h: 21 statt höchstens 20"]
    assert fewer == ["app.b:k: höchstens 20 statt 22", "app.c:gone: höchstens 20 statt 40"]
    source = "def a():\n    def b():\n        pass\n\nclass C:\n    async def d(self):\n        pass\n"
    assert qualified_names(source) == {(1, "a"): "a", (2, "b"): "a.b", (6, "d"): "C.d"}
    assert _module(os.path.join(ROOT, "app", "surveys", "__init__.py")) == "app.surveys"


def update():
    now = measure()
    more, _ = compare(now, rest()) if os.path.exists(REST) else ([], [])
    if more:  # the list only shrinks: a function above it is split, not written down
        print("Zu komplexe Funktionen, die Liste wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(now, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{len(now)} Funktionen über {LIMIT}, zusammen {sum(now.values())}")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
