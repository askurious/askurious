"""ruff as a fixed gate, kept by a ratchet (code quality review 2026-12-02, E3).

ruff reads every Python file of the repository with the rules of ruff.toml: the errors of pyflakes (F: unused
imports and names, names that are not defined), the bugbear rules (B: a loop variable a function keeps, zip without
strict=), blind `except Exception` (BLE), the simplifications (SIM) and sorted imports (I). Migrations under
migrations/versions are left out: they are history and stay as they were written.

What does not keep to the rules today stands in tests/ruff_rest.json, as a count per file and rule. The list only
shrinks: one more finding of a rule in a file fails here, and after removing some

    python tests/platform/test_ruff.py --update

lowers the counts. Never raise a count or add a file by hand. New code keeps to every rule from the start; imports are
sorted with `python -m ruff check --select I --fix <file>`. A file whose imports must keep their order (a package
that loads its parts in turn) carries `# isort: skip_file` with its reason, an import block `# isort: off` / `# isort:
on`, and an import that only re-exports or is a fixture its `# noqa: F401` with the reason.

ruff is pinned in requirements-dev.txt; without it this test fails, as a run without a package of the lock stops
(tests/helpers/requirements_check.py).
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.helpers.bounded_run import run  # noqa: E402

REST = os.path.join(ROOT, "tests", "ruff_rest.json")
TIMEOUT = 300


def findings():
    """[(file relative to the root with /, rule)] of `ruff check` with ruff.toml over the whole repository."""
    try:
        import ruff  # noqa: F401 - only whether it is installed
    except ImportError:
        raise AssertionError(f"ruff fehlt in {sys.executable}: pip install -r requirements-dev.txt "
                             "(oder python tools/test_venv.py <Ordner>)") from None
    done = run([sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "json", "--exit-zero", "."],
               timeout=TIMEOUT, cwd=ROOT)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    out = []
    for item in json.loads(done.stdout.decode("utf-8")):
        path = os.path.relpath(item["filename"], ROOT).replace(os.sep, "/")
        out.append((path, item["code"] or "syntax"))
    return out


def counts(found=None):
    """{file: {rule: count}}, sorted."""
    out = {}
    for path, code in found if found is not None else findings():
        out.setdefault(path, {})
        out[path][code] = out[path].get(code, 0) + 1
    return {path: dict(sorted(rules.items())) for path, rules in sorted(out.items())}


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def compare(now, allowed):
    """(more, fewer): lines for every file and rule above, and below, the list."""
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


def test_no_new_ruff_finding():
    more, _ = compare(counts(), rest())
    assert not more, ("Neue Befunde von ruff (ruff.toml; `python -m ruff check <Datei>` zeigt sie, Importe sortiert "
                      "`python -m ruff check --select I --fix <Datei>`): " + "; ".join(more[:20]))


def test_the_rest_list_only_shrinks():
    _, fewer = compare(counts(), rest())
    assert not fewer, ("Weniger Befunde von ruff als in tests/ruff_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_ruff.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_comparison_sees_more_and_fewer():
    now = counts([("app/a.py", "F401"), ("app/a.py", "F401"), ("app/b.py", "B905")])
    assert now == {"app/a.py": {"F401": 2}, "app/b.py": {"B905": 1}}
    more, fewer = compare(now, {"app/a.py": {"F401": 1}, "app/c.py": {"SIM105": 1}})
    assert more == ["app/a.py F401: 2 statt 1", "app/b.py B905: 1 statt 0"]
    assert fewer == ["app/c.py SIM105: 0 statt 1"]


def update():
    now = counts()
    more, _ = compare(now, rest()) if os.path.exists(REST) else ([], [])
    if more:  # the list only shrinks: new findings are fixed, not written down
        print("Neue Befunde, die Liste wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(now, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(sum(r.values()) for r in now.values())} Befunde von ruff in {len(now)} Dateien")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
