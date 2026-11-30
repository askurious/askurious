"""The storage layer over the folder instance (architecture review 2026-11-29, E13): app/storage.py is the one place
that knows where each part of that folder lies. Every other module asks there instead of reading UPLOAD_FOLDER from
the configuration, so that a second server or another kind of storage changes one module."""
import ast
import os
from pathlib import Path

from app import storage

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"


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
        j(inst, "paper-scans", "abc"), j(inst, "voice", "abc"), j(inst, "comment-shots", "abc")]
    # counted against the storage a survey may take: what researchers upload or record
    assert storage.survey_folders("abc", app=app, counted=True) == [
        j(up, "abc"), j(inst, "interview-audio", "abc"), j(inst, "paper-scans", "abc")]
    assert set(storage.SURVEY_AREAS) <= set(storage.AREAS)
