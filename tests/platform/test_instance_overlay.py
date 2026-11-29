"""The files of one installation over the public code (instance_overlay/README.md): templates in
INSTANCE_OVERLAY/templates take the place of the code's own, everything else stays the code's."""
import os
import re
import subprocess

from flask import Flask

from app import _overlay_templates

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


def _read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def _app(folder):
    app = Flask("app")
    app.config["INSTANCE_OVERLAY"] = folder
    _overlay_templates(app)
    return app


def _source(app, name):
    return app.jinja_loader.get_source(app.jinja_env, name)[0]


def test_overlay_template_takes_the_place_of_the_codes(tmp_path):
    (tmp_path / "templates" / "public").mkdir(parents=True)
    (tmp_path / "templates" / "public" / "_owner.html").write_text("Betreiber der Instanz", encoding="utf-8")
    app = _app(str(tmp_path))
    assert _source(app, "public/_owner.html") == "Betreiber der Instanz"
    # a template the installation does not bring stays the code's
    assert _source(app, "public/privacy.html") == _read("app/templates/public/privacy.html")
    with app.test_request_context():
        assert app.jinja_env.get_template("public/_owner.html").render() == "Betreiber der Instanz"


def test_no_overlay_or_empty_folder_keeps_the_code(tmp_path):
    own = _read("app/templates/public/_owner.html")
    for folder in ("", str(tmp_path), str(tmp_path / "missing")):
        assert _source(_app(folder), "public/_owner.html") == own


def test_tests_never_take_an_installations_templates(app):
    assert app.config["INSTANCE_OVERLAY"] == ""


def test_overlay_goes_up_with_every_deploy():
    """The Docker image copies the folder, the deploy sends it, compose passes the setting on."""
    assert "COPY instance_overlay ./instance_overlay" in _read("deploy/docker/Dockerfile")
    docker = _read("deploy/docker/deploy-docker.sh")
    assert "storage_guard_probe.py instance_overlay " in docker and "INSTANCE_OVERLAY_SRC" in docker
    assert "\n  INSTANCE_OVERLAY:\n" in _read("deploy/docker/compose.yaml")


def test_only_the_readme_of_the_overlay_is_code():
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "instance_overlay"], capture_output=True, text=True).stdout
    assert tracked.split() in ([], ["instance_overlay/README.md"])  # [] before the commit
    ignore = _read(".gitignore")
    assert "instance_overlay/*\n!instance_overlay/README.md" in ignore


def _named_templates():
    """The template names the README promises an installation (its bullet on `templates/`)."""
    bullet = _read("instance_overlay/README.md").split("- `templates/`:", 1)[1].split("\n- `", 1)[0]
    names = [name for name in re.findall(r"`([^`\s]+)`", bullet)
             if "/" in name and name.rsplit(".", 1)[-1] in ("html", "md")]
    for match in re.finditer(r"`([^`\s]+)\.html` \(and `(_\w+)`\)", bullet):  # `x.html` (and `_en`)
        names.append(match.group(1) + match.group(2) + ".html")
    return names


def _code_texts():
    """{path: text} of every template and module of the app."""
    texts = {}
    for folder, dirs, files in os.walk(os.path.join(ROOT, "app")):
        dirs[:] = [d for d in dirs if d not in ("static", "data", "__pycache__")]
        for name in files:
            if name.endswith((".html", ".py")):
                path = os.path.relpath(os.path.join(folder, name), ROOT).replace(os.sep, "/")
                texts[path] = _read(path)
    return texts


def test_every_template_the_readme_names_is_one_the_code_uses():
    """A renamed or removed template would leave the installation's file without effect, and the page would show
    the neutral text of the code instead of the operator's, without any error (architecture review 2026-11-29, E12).
    So every name in instance_overlay/README.md is a template of the code that another template or a module
    includes by exactly this name."""
    names = _named_templates()
    assert len(names) >= 15 and "public/_operator_imprint_en.html" in names, names  # the README is still read right
    texts = _code_texts()
    problems = []
    for name in names:
        if name.endswith(".md"):
            # no template: app/terms.py reads it from the overlay for the marked sentence of licence.md
            folder, file = name.split("/")
            if f'"{folder}", "{file}"' not in texts["app/terms.py"] or "<!-- operator -->" not in _read("licence.md"):
                problems.append(f"{name} wird von app/terms.py nicht mehr gelesen")
            continue
        own = "app/templates/" + name
        if own not in texts:
            problems.append(f"{name} gibt es unter app/templates nicht (mehr)")
        elif not any(f'"{name}"' in text or f"'{name}'" in text for path, text in texts.items() if path != own):
            problems.append(f"{name} wird nirgends eingebunden")
    assert not problems, ("instance_overlay/README.md nennt Vorlagen, die eine Installation ersetzt; Name und "
                          "Einbindung müssen im Code bestehen bleiben: " + "; ".join(problems))


def test_every_operator_template_is_named_in_the_readme():
    """The other way round: a new paragraph of the operator is promised to installations by its name."""
    names = set(_named_templates())
    base = os.path.join(ROOT, "app", "templates")
    own = {os.path.relpath(os.path.join(folder, name), base).replace(os.sep, "/")
           for folder, _dirs, files in os.walk(base) for name in files if name.startswith("_operator")}
    assert own and not own - names, ("Vorlagen des Betreibers, die instance_overlay/README.md nicht nennt: "
                                     + ", ".join(sorted(own - names)))
