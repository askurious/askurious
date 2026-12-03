"""ESLint over the browser scripts app/static/*.js, kept by a ratchet (code quality review 2026-12-02, E9).

ESLint reads every script of app/static with tools/eslint/eslint.config.mjs: the recommended rules (names defined
nowhere, unused variables, empty blocks, a variable declared twice ...) and === instead of == (== null stays allowed:
null or undefined). The scripts share the page's global scope; the helpers of app.js and participant.js and the few
scripts that publish an object are named in the config, so a new helper used in another script is named there too.

What does not keep to the rules today stands in tests/eslint_rest.json, as a count per file and rule. The list only
shrinks: one more finding of a rule in a file fails here, and after removing some

    python tests/ui/test_eslint.py --update

lowers the counts. Never raise a count or add a file by hand. A line that breaks a rule on purpose carries
`// eslint-disable-line <rule> -- <reason>` (or -next-line), an empty catch block a comment saying why nothing happens.

ESLint and its two packages are pinned in tools/eslint/package.json and package-lock.json; the first run installs them
with `npm ci` into tools/eslint/node_modules (not in git). Without Node (the WSL part of the suite) the test is skipped.
"""
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.helpers.bounded_run import run  # noqa: E402

NODE = shutil.which("node")
TOOL = os.path.join(ROOT, "tools", "eslint")
ESLINT = os.path.join(TOOL, "node_modules", "eslint", "bin", "eslint.js")
REST = os.path.join(ROOT, "tests", "eslint_rest.json")
TIMEOUT = 300


def _pinned():
    with open(os.path.join(TOOL, "package.json"), encoding="utf-8") as f:
        return json.load(f)["devDependencies"]["eslint"]


def _installed():
    try:
        with open(os.path.join(TOOL, "node_modules", "eslint", "package.json"), encoding="utf-8") as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError):
        return None


def ready():
    """None when ESLint of the pinned version can run, else why not (no Node, npm ci failed)."""
    if not NODE:
        return "Node fehlt (der WSL-Teil der Suite hat keins)"
    if _installed() == _pinned():
        return None
    npm = (os.name == "nt" and shutil.which("npm.cmd")) or shutil.which("npm")  # Windows: the .cmd, not the sh script
    if not npm:
        return "npm fehlt: ESLint lässt sich nicht installieren (npm ci --prefix tools/eslint)"
    done = run([npm, "ci", "--no-fund", "--no-audit"], timeout=TIMEOUT, cwd=TOOL)
    if done.returncode != 0 or _installed() != _pinned():
        return "npm ci in tools/eslint ging nicht: " + done.stderr.decode("utf-8", "replace")[-500:]
    return None


def findings():
    """[(file relative to the root with /, rule)] of ESLint with the config over app/static/*.js."""
    scripts = sorted("app/static/" + name for name in os.listdir(os.path.join(ROOT, "app", "static"))
                     if name.endswith(".js"))
    done = run([NODE, ESLINT, "-c", "tools/eslint/eslint.config.mjs", "-f", "json", *scripts],
               timeout=TIMEOUT, cwd=ROOT)
    assert done.returncode in (0, 1), done.stderr.decode("utf-8", "replace")  # 1: findings
    out = []
    for result in json.loads(done.stdout.decode("utf-8")):
        path = os.path.relpath(result["filePath"], ROOT).replace(os.sep, "/")
        out.extend((path, message.get("ruleId") or "fatal") for message in result["messages"])
    return out


def counts(found=None):
    """{file: {rule: count}}, sorted."""
    out = {}
    for path, rule in found if found is not None else findings():
        out.setdefault(path, {})
        out[path][rule] = out[path].get(rule, 0) + 1
    return {path: dict(sorted(rules.items())) for path, rules in sorted(out.items())}


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def compare(now, allowed):
    """(more, fewer): lines for every file and rule above, and below, the list."""
    more, fewer = [], []
    for path in sorted(set(now) | set(allowed)):
        have, may = now.get(path, {}), allowed.get(path, {})
        for rule in sorted(set(have) | set(may)):
            n, m = have.get(rule, 0), may.get(rule, 0)
            if n > m:
                more.append(f"{path} {rule}: {n} statt {m}")
            elif n < m:
                fewer.append(f"{path} {rule}: {n} statt {m}")
    return more, fewer


def test_eslint_finds_nothing_beyond_the_rest_list():
    # one test, not two: the first run installs ESLint, which two workers must not do at the same time
    why = ready()
    if why:
        pytest.skip(why)
    more, fewer = compare(counts(), rest())
    assert not more, ("Neue Befunde von ESLint (tools/eslint/eslint.config.mjs; `node tools/eslint/node_modules/"
                      "eslint/bin/eslint.js -c tools/eslint/eslint.config.mjs <Datei>` zeigt sie): "
                      + "; ".join(more[:20]))
    assert not fewer, ("Weniger Befunde von ESLint als in tests/eslint_rest.json notiert, bitte die Liste senken: "
                       "python tests/ui/test_eslint.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_comparison_sees_more_and_fewer():
    found = counts([("app/static/a.js", "no-empty"), ("app/static/a.js", "no-empty"),
                    ("app/static/b.js", "eqeqeq")])
    assert found == {"app/static/a.js": {"no-empty": 2}, "app/static/b.js": {"eqeqeq": 1}}
    more, fewer = compare(found, {"app/static/a.js": {"no-empty": 1}, "app/static/c.js": {"no-undef": 1}})
    assert more == ["app/static/a.js no-empty: 2 statt 1", "app/static/b.js eqeqeq: 1 statt 0"]
    assert fewer == ["app/static/c.js no-undef: 0 statt 1"]


def test_the_pinned_version_is_the_one_of_the_lock():
    with open(os.path.join(TOOL, "package-lock.json"), encoding="utf-8") as f:
        lock = json.load(f)
    assert lock["packages"]["node_modules/eslint"]["version"] == _pinned()


def update():
    why = ready()
    if why:
        print(why)
        sys.exit(1)
    found = counts()
    more, _ = compare(found, rest()) if os.path.exists(REST) else ([], [])
    if more:  # the list only shrinks: new findings are fixed, not written down
        print("Neue Befunde, die Liste wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(found, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(sum(r.values()) for r in found.values())} Befunde von ESLint in {len(found)} Dateien")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
