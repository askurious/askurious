"""Types in the computing core, kept by a ratchet (code quality review 2026-12-02, E6).

mypy (pinned in requirements-dev.txt, configured in tools/mypy.ini) checks the modules of the computing core: the list
"checked" of tests/types_rest.json, which are the modules under "core" of tests/layers_rest.json (no web, no database).
Two rules:

- What mypy reports in them is counted per file and error code under "messages", and the counts only fall: one more
  message of a code in a file fails here, and after fixing some

      python tests/platform/test_types.py --update

  lowers them. Never raise a count by hand. A module that joins the core later (test_layers --update) joins "checked"
  with the next --update, with what mypy reports in it then; from there its counts only fall too.
- A module under "typed" has an annotation for every parameter and the return of every function (self and cls
  excepted), so mypy checks all of it: a new function without annotations fails here. --update adds every module of
  the core that is fully annotated by then; a module never leaves the list.

numpy arrays are annotated with numpy.typing (`npt.NDArray[np.float64]`). A real error mypy finds is reported to the
owner of the code before it is fixed, not fixed in passing (it may change a result).
"""
import ast
import hashlib
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.helpers.bounded_run import run  # noqa: E402

REST = os.path.join(ROOT, "tests", "types_rest.json")
LAYERS = os.path.join(ROOT, "tests", "layers_rest.json")
CONFIG = os.path.join(ROOT, "tools", "mypy.ini")
TIMEOUT = 600
LINE = re.compile(r"^(?P<path>[^:\n]+\.py):\d+(?::\d+)?: error: .*\[(?P<code>[a-z0-9-]+)\]$")


def rest():
    with open(REST, encoding="utf-8") as f:  # storage: local
        return json.load(f)


def core():
    with open(LAYERS, encoding="utf-8") as f:  # storage: local
        return json.load(f)["core"]


def path_of(module):
    """app/x/y.py or app/x/y/__init__.py of a dotted module name, relative to the root with /."""
    base = module.replace(".", "/")
    return base + ".py" if os.path.exists(os.path.join(ROOT, base + ".py")) else base + "/__init__.py"


def messages(modules):
    """{file: {code: count}} of mypy over the modules, sorted."""
    try:
        import mypy  # noqa: F401 - only whether it is installed
    except ImportError:
        raise AssertionError(f"mypy fehlt in {sys.executable}: pip install -r requirements-dev.txt "
                             "(oder python tools/test_venv.py <Ordner>)") from None
    # the cache of this checkout outside it: the second run takes seconds
    cache = os.path.join(tempfile.gettempdir(), "askurious-mypy", hashlib.sha1(ROOT.encode()).hexdigest()[:10])
    args = [sys.executable, "-m", "mypy", "--config-file", CONFIG, "--cache-dir", cache]
    for module in modules:
        args += ["-m", module]
    done = run(args, timeout=TIMEOUT, cwd=ROOT)
    text = done.stdout.decode("utf-8", "replace")
    assert done.returncode in (0, 1), text + done.stderr.decode("utf-8", "replace")  # 1: messages
    out = {}
    for line in text.splitlines():
        hit = LINE.match(line.strip())
        if hit:
            path = hit["path"].replace("\\", "/")
            out.setdefault(path, {})
            out[path][hit["code"]] = out[path].get(hit["code"], 0) + 1
    return {path: dict(sorted(codes.items())) for path, codes in sorted(out.items())}


def compare(now, allowed):
    """(more, fewer): lines for every file and code above, and below, the list."""
    more, fewer = [], []
    for path in sorted(set(now) | set(allowed)):
        have, may = now.get(path, {}), allowed.get(path, {})
        for code in sorted(set(have) | set(may)):
            n, m = have.get(code, 0), may.get(code, 0)
            if n > m:
                more.append(f"{path} {code}: {n} statt {m}")
            elif n < m:
                fewer.append(f"{path} {code}: {n} statt {m}")
    return more, fewer


def unannotated(module):
    """['name:line'] of the functions of a module without an annotation of a parameter or the return."""
    with open(os.path.join(ROOT, path_of(module)), encoding="utf-8") as f:  # storage: local
        tree = ast.parse(f.read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            params = args.posonlyargs + args.args + args.kwonlyargs
            if params and params[0].arg in ("self", "cls"):
                params = params[1:]
            params += [a for a in (args.vararg, args.kwarg) if a]
            if node.returns is None or any(a.annotation is None for a in params):
                out.append(f"{node.name}:{node.lineno}")
    return out


def test_mypy_reports_nothing_beyond_the_rest_list():
    data = rest()
    more, fewer = compare(messages(data["checked"]), data["messages"])
    assert not more, ("Neue Meldungen von mypy im Rechenkern (`python -m mypy --config-file tools/mypy.ini -m "
                      "<modul>` zeigt sie): " + "; ".join(more[:20]))
    assert not fewer, ("Weniger Meldungen von mypy als in tests/types_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_types.py --update (" + "; ".join(fewer[:5]) + ")")


def test_checked_modules_are_still_the_core():
    gone = sorted(set(rest()["checked"]) - set(core()))
    assert not gone, "In tests/types_rest.json geprüft, aber nicht mehr im Rechenkern: " + ", ".join(gone)


def test_typed_modules_annotate_every_function():
    missing = {m: unannotated(m) for m in rest()["typed"]}
    missing = {m: names for m, names in missing.items() if names}
    assert not missing, ("Module unter typed in tests/types_rest.json brauchen Annotationen an jeder Funktion: "
                         + "; ".join(f"{m}: {', '.join(n[:5])}" for m, n in sorted(missing.items())))


def test_the_helpers_read_mypy_and_the_syntax_tree(tmp_path, monkeypatch):
    assert LINE.match("app\\a.py:3: error: Need type annotation for \"x\"  [var-annotated]")["code"] == "var-annotated"
    assert LINE.match("app/a.py:3:7: error: x  [assignment]")["path"] == "app/a.py"
    assert not LINE.match("app/a.py:3: note: See https://mypy.readthedocs.io")
    assert compare({"a.py": {"x": 2}}, {"a.py": {"x": 1}, "b.py": {"y": 1}}) == (["a.py x: 2 statt 1"],
                                                                                 ["b.py y: 0 statt 1"])
    (tmp_path / "m.py").write_text("def a(x: int) -> int:\n    return x\n\n\nclass C:\n    def b(self, y):\n"
                                   "        return y\n\n    def c(self) -> None:\n        pass\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", str(tmp_path))
    assert unannotated("m") == ["b:6"]


def update():
    data = rest() if os.path.exists(REST) else {"checked": [], "messages": {}, "typed": []}
    modules = core()
    now = messages(modules)
    old = {path_of(m) for m in data["checked"]}
    # files checked before only fall; a module new to the core comes in with what mypy reports in it today
    more, _ = compare({p: c for p, c in now.items() if p in old}, data["messages"])
    if more:
        print("Neue Meldungen, die Liste wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    typed = sorted(set(data["typed"]) | {m for m in modules if not unannotated(m)})
    out = {"checked": sorted(modules), "messages": now, "typed": typed}
    with open(REST, "w", encoding="utf-8", newline="\n") as f:  # storage: local
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(sum(c.values()) for c in now.values())} Meldungen von mypy in {len(now)} Dateien, "
          f"{len(modules)} Module geprüft, {len(typed)} ganz annotiert")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
