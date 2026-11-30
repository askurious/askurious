"""The interface for add-on modules (app/plugins.py) and its version (architecture review 2026-11-29, E11).

VERSIONS holds what a module may call in each version: the names of app/plugins.PUBLIC with their parameters, the
entry point group and the names the templates get. Changing the interface means a new line here and a new
plugins.API: a minor version adds a name or a parameter with a default and keeps everything of the one before; a
major version is for anything else. A line once written is not changed (a module written for it relies on it)."""
import inspect
import logging
import types

import pytest

from app import plugins

VERSIONS = {
    (1, 0): {
        "group": "askurious.plugins",
        "calls": {
            "add_feature": "(key, label_de, text_de, label_en, text_en)",
            "add_button": "(feature, endpoint, de, en, title_de='', title_en='')",
            "add_tool": "(feature, endpoint, de, en, icon='grid')",
            "hide_surveys": "(predicate)",
            "add_view": "(predicate, tabs, back, back_de, back_en, badge_de='', badge_en='')",
            "exclude_from_statistics": "(condition)",
        },
        "templates": ("plugin_buttons", "plugin_view", "plugin_tools"),
    },
}


def _now():
    return {name: str(inspect.signature(getattr(plugins, name))) for name in plugins.PUBLIC}


def test_the_interface_is_the_one_of_its_version():
    assert plugins.API in VERSIONS, f"plugins.API {plugins.API} has no line in VERSIONS"
    assert plugins.API == max(VERSIONS), "plugins.API is not the newest version in VERSIONS"
    frozen = VERSIONS[plugins.API]
    assert plugins.GROUP == frozen["group"]
    assert _now() == frozen["calls"], "the interface changed: add a version to VERSIONS and raise plugins.API"


def test_a_minor_version_keeps_what_the_one_before_had():
    for (major, minor), spec in VERSIONS.items():
        before = VERSIONS.get((major, minor - 1))
        if not before:
            continue
        assert spec["group"] == before["group"] and set(before["templates"]) <= set(spec["templates"])
        for name, signature in before["calls"].items():
            now = spec["calls"].get(name)
            assert now, f"{major}.{minor} drops {name}: that needs a new major version"
            old = inspect.signature(eval("lambda " + signature[1:-1] + ": None"))  # noqa: S307 (our own table)
            new = inspect.signature(eval("lambda " + now[1:-1] + ": None"))  # noqa: S307
            kept = list(new.parameters.values())[:len(old.parameters)]
            assert [p.name for p in kept] == list(old.parameters), f"{major}.{minor} changes the parameters of {name}"
            added = list(new.parameters.values())[len(old.parameters):]
            assert all(p.default is not inspect.Parameter.empty for p in added), f"{major}.{minor}: a new parameter of {name} needs a default"


def test_the_templates_get_the_names_of_the_interface(app):
    for name in VERSIONS[plugins.API]["templates"]:
        assert callable(app.jinja_env.globals[name]), name


@pytest.mark.parametrize("stated, loads", [
    (None, True), (1, True), ("1", True), ("1.0", True), (f"{plugins.API[0]}.{plugins.API[1]}", True),
    (2, False), (0, False), (f"1.{plugins.API[1] + 1}", False), ("eins", False), (True, False), ("1.0.1", False),
])
def test_a_module_loads_only_with_a_version_that_fits(app, monkeypatch, caplog, stated, loads):
    monkeypatch.setattr(plugins, "LOADED", [])
    started = []
    module = types.SimpleNamespace(init_app=lambda a: started.append(a))
    if stated is not None:
        module.ASKURIOUS_API = stated
    ep = types.SimpleNamespace(name="demo", load=lambda: module)
    monkeypatch.setattr(plugins, "entry_points", lambda group: [ep] if group == plugins.GROUP else [])
    with caplog.at_level(logging.WARNING, logger=app.logger.name):
        plugins.load(app)
    assert (plugins.LOADED == ["demo"]) is loads and bool(started) is loads
    if stated is None:
        assert "names no interface version" in caplog.text  # as before, but said
    elif not loads:
        assert "not loaded" in caplog.text
