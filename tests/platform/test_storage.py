"""The storage layer over the folder instance (architecture review 2026-11-29, E13): app/storage.py is the one place
that knows where each part of that folder lies. Every other module asks there instead of reading UPLOAD_FOLDER from
the configuration, so that a second server or another kind of storage changes one module."""
import ast
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:  # run as a script (--update)
    sys.path.insert(0, str(ROOT))

from app import storage  # noqa: E402

APP = ROOT / "app"
REST = ROOT / "tests" / "storage_rest.json"


def _modules():
    for path in sorted(APP.rglob("*.py")):
        if "__pycache__" not in path.parts:
            yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _reads_upload_folder(node):
    """config["UPLOAD_FOLDER"] or config.get("UPLOAD_FOLDER", ...): a read of the setting (a dict built with that key,
    as the estimation process does for its stand-in app, is no read)."""
    if isinstance(node, ast.Subscript):
        key = node.slice
        return isinstance(key, ast.Constant) and key.value == "UPLOAD_FOLDER"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "setdefault"):
        return bool(node.args) and isinstance(node.args[0], ast.Constant) and node.args[0].value == "UPLOAD_FOLDER"
    return False


# modules that may read it themselves, with the reason
OWN_READ = {
    "app/storage_guard.py": "the backup's proof runs it on its own, without the package app",
}


def test_only_the_storage_layer_reads_where_the_files_lie():
    found = []
    for path, tree in _modules():
        if path == APP / "storage.py" or path.relative_to(ROOT).as_posix() in OWN_READ:
            continue
        for node in ast.walk(tree):
            if _reads_upload_folder(node):
                found.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    assert not found, ("These places read UPLOAD_FOLDER themselves; ask app/storage.py (uploads, media, results, "
                       "area, root) instead:\n" + "\n".join(found))


def test_every_area_asked_for_is_named_in_the_layer():
    unknown = []
    for path, tree in _modules():
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "area"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "storage"):
                first = node.args[0] if node.args else None
                if not (isinstance(first, ast.Constant) and first.value in storage.AREAS):
                    unknown.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    assert not unknown, "storage.area with a name not in storage.AREAS:\n" + "\n".join(unknown)


class _App:
    def __init__(self, folder):
        self.config = {"UPLOAD_FOLDER": folder}


def test_the_paths_of_the_layer(tmp_path):
    app = _App(str(tmp_path / "instance" / "uploads"))
    up = str(tmp_path / "instance" / "uploads")
    assert storage.uploads(app=app) == up
    assert storage.uploads("progress", "x.json", app=app) == os.path.join(up, "progress", "x.json")
    assert storage.media("abc", "a.png", app=app) == os.path.join(up, "abc", "a.png")
    assert storage.results("abc", "item_1.json", app=app) == os.path.join(up, "hb", "abc", "item_1.json")
    assert storage.results(app=app) == os.path.join(up, "hb")
    assert storage.root(app=app) == str(tmp_path / "instance")
    assert storage.area("voice", "abc", app=app) == os.path.join(str(tmp_path / "instance"), "voice", "abc")
    assert storage.configured(app=app) and not storage.configured(app=_App(""))
    try:
        storage.area("elsewhere", app=app)
    except KeyError:
        pass
    else:
        raise AssertionError("an unknown area is refused")


def test_the_current_app_is_meant_without_one(app):
    with app.app_context():
        assert storage.uploads() == app.config["UPLOAD_FOLDER"]
        assert storage.root() == os.path.dirname(app.config["UPLOAD_FOLDER"])


def test_the_folders_of_a_survey(tmp_path):
    app = _App(str(tmp_path / "instance" / "uploads"))
    up, inst = str(tmp_path / "instance" / "uploads"), str(tmp_path / "instance")
    j = os.path.join
    assert storage.survey_folders("abc", app=app) == [
        j(up, "abc"), j(up, "snapshots", "abc"), j(up, "hb", "abc"), j(inst, "interview-audio", "abc"),
        j(inst, "paper-scans", "abc"), j(inst, "voice", "abc"), j(inst, "comment-shots", "abc"),
        j(inst, "participant-files", "abc")]
    # counted against the storage a survey may take: what researchers upload or record
    assert storage.survey_folders("abc", app=app, counted=True) == [
        j(up, "abc"), j(inst, "interview-audio", "abc"), j(inst, "paper-scans", "abc"),
        j(inst, "participant-files", "abc")]
    assert set(storage.SURVEY_AREAS) <= set(storage.AREAS)


# ---- reading, writing, listing and deleting through the layer (E13, step 3) --------------------------------------
# A direct call of os, os.path, shutil, open() or a pathlib method on a file is one the kind of storage does not see.
# Each stands with ``# storage: local`` on its line when it means this computer on purpose (a temporary file, a file
# of the code, /proc); the others still waiting count per module in tests/storage_rest.json, which only shrinks:
#     python tests/platform/test_storage.py --update
DIRECT_OS = {"remove", "unlink", "listdir", "scandir", "makedirs", "replace", "rename", "rmdir", "walk", "stat", "utime",
             "open", "fdopen"}
DIRECT_PATH = {"exists", "isfile", "isdir", "getsize", "getmtime", "lexists"}
DIRECT_SHUTIL = {"rmtree", "copy", "copy2", "copyfile", "move", "copytree", "disk_usage"}
# methods of a pathlib.Path (is_file and is_dir also belong to the entries storage.scandir gives: not counted)
DIRECT_PATHLIB = {"read_text", "write_text", "read_bytes", "write_bytes", "iterdir", "unlink", "rglob", "mkdir", "touch",
                  "rmdir"}
OWN_FILES = {"app/storage.py", "app/storage_guard.py"}  # the layer itself; the guard runs on its own (OWN_READ)


def direct_calls(tree, lines):
    """Line numbers of the direct file operations of a module that are not marked ``storage: local``."""
    modules = {a.asname or a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
               for a in n.names}
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f, hit = node.func, False
        if isinstance(f, ast.Name) and f.id == "open":
            hit = True
        elif isinstance(f, ast.Attribute):
            v = f.value
            if isinstance(v, ast.Name) and v.id == "os":
                hit = f.attr in DIRECT_OS
            elif isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and (v.value.id, v.attr) == ("os", "path"):
                hit = f.attr in DIRECT_PATH
            elif isinstance(v, ast.Name) and v.id == "shutil":
                hit = f.attr in DIRECT_SHUTIL
            else:  # a method of a path, not a function of an imported module (linked.unlink)
                hit = f.attr in DIRECT_PATHLIB and not (isinstance(v, ast.Name) and v.id in modules)
        if hit and "storage: local" not in lines[node.lineno - 1]:
            found.append(node.lineno)
    return sorted(found)


def now():
    counts = {}
    for path, tree in _modules():
        name = path.relative_to(ROOT).as_posix()
        if name in OWN_FILES:
            continue
        found = direct_calls(tree, path.read_text(encoding="utf-8").split("\n"))
        if found:
            counts[name] = len(found)
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_files_are_read_and_written_through_the_layer():
    allowed = rest()
    more = [f"{name}: {count} statt {allowed.get(name, 0)}" for name, count in sorted(now().items())
            if count > allowed.get(name, 0)]
    assert not more, ("Dateien in instance über app/storage.py lesen, schreiben, auflisten und löschen "
                      "(storage.open, storage.listdir, storage.remove ...), oder die Zeile mit '# storage: local' "
                      "kennzeichnen, wenn sie diesen Rechner meint: " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    counts = now()
    fewer = [f"{name}: {counts.get(name, 0)} statt {count}" for name, count in sorted(rest().items())
             if counts.get(name, 0) < count]
    assert not fewer, ("Weniger direkte Dateizugriffe als in tests/storage_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_storage.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_rule_sees_what_it_should():
    source = (
        "import os, shutil\n"
        "from pathlib import Path\n"
        "from app import linked, storage\n"
        "open(p)\n"                                  # 4
        "os.listdir(p)\n"                            # 5
        "os.path.isfile(p)\n"                        # 6
        "shutil.rmtree(p)\n"                         # 7
        "Path(p).write_text('x')\n"                  # 8
        "open(p)  # storage: local (the code)\n"
        "storage.open(p)\n"
        "linked.unlink(item)\n"
        "entry.is_file()\n"
    )
    assert direct_calls(ast.parse(source), source.split("\n")) == [4, 5, 6, 7, 8]


def test_the_local_kind_does_what_os_does(tmp_path):
    folder = str(tmp_path / "a" / "b")
    storage.makedirs(folder, exist_ok=True)
    with storage.open(os.path.join(folder, "x.txt"), "w", encoding="utf-8") as f:
        f.write("eins")
    assert storage.listdir(folder) == ["x.txt"] and storage.getsize(os.path.join(folder, "x.txt")) == 4
    storage.replace(os.path.join(folder, "x.txt"), os.path.join(folder, "y.txt"))
    with storage.open_private(os.path.join(folder, "z.txt"), "x") as f:
        f.write("zwei")
    try:
        storage.open_private(os.path.join(folder, "z.txt"), "x")
    except FileExistsError:
        pass
    else:
        raise AssertionError("x creates only a new file")
    if os.name != "nt":
        assert os.stat(os.path.join(folder, "z.txt")).st_mode & 0o777 == 0o600
    storage.sync_folder(folder)
    assert sorted(storage.listdir(folder)) == ["y.txt", "z.txt"] and storage.isdir(folder)
    storage.rmtree(str(tmp_path / "a"))
    assert not storage.exists(str(tmp_path / "a")) and storage.backend().name == "local"


def test_an_unknown_kind_of_storage_stops_the_start(tmp_path):
    import pytest

    from app.factory import checks

    app = _App(str(tmp_path / "instance" / "uploads"))
    checks._storage_backend(app)  # unset: the local kind
    app.config["STORAGE_BACKEND"] = "local"
    checks._storage_backend(app)
    app.config["STORAGE_BACKEND"] = "s3-but-not-written"
    with pytest.raises(RuntimeError, match="STORAGE_BACKEND"):
        checks._storage_backend(app)


def update():
    counts = dict(sorted(now().items()))
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(counts, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(counts.values())} direkte Dateizugriffe in {len(counts)} Modulen")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
