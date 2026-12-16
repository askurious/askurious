"""The translated templates of the image (app/template_cache.py): written at the build, only read by the app."""
import os
import re

from app import template_cache

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_jinja_keeps_more_templates_than_there_are(app):
    count = sum(len(files) for _, _, files in os.walk(os.path.join(ROOT, "app", "templates")))
    assert app.jinja_env.cache.capacity == template_cache.CACHE_SIZE
    assert count * 1.3 < template_cache.CACHE_SIZE, "raise CACHE_SIZE: Jinja drops templates and translates them again"


def test_without_a_folder_nothing_is_read(app):
    assert template_cache.folder(app) is None or os.path.isdir(app.config["TEMPLATE_CACHE"])


def test_a_translated_template_is_read_and_not_translated_again(app, tmp_path, monkeypatch):
    """What the build wrote, a process takes: no translation at the first use, and the same page."""
    env = app.jinja_env
    tmp_path = tmp_path / "translated"
    tmp_path.mkdir()
    names = ["base.html"]
    writing = template_cache._WritingCache(str(tmp_path))
    monkeypatch.setattr(env, "bytecode_cache", writing)
    env.cache.clear()
    for name in names:
        env.get_template(name)
    written = sorted(os.listdir(tmp_path))
    assert written
    monkeypatch.setattr(env, "bytecode_cache", template_cache.ReadOnlyCache(str(tmp_path)))
    env.cache.clear()

    def _no(*a, **k):
        raise AssertionError("translated again although the folder has it")

    monkeypatch.setattr(env, "_generate", _no)
    for name in names:
        env.get_template(name)


def test_the_app_never_writes_into_the_folder(app, tmp_path, monkeypatch):
    env = app.jinja_env
    tmp_path = tmp_path / "translated"
    tmp_path.mkdir()
    monkeypatch.setattr(env, "bytecode_cache", template_cache.ReadOnlyCache(str(tmp_path)))
    env.cache.clear()
    env.get_template(env.list_templates()[0])
    env.bytecode_cache.clear()
    assert os.listdir(tmp_path) == []


def test_create_app_reads_the_folder_of_its_setting(app, tmp_path):
    from app import create_app

    fresh = type("C", (), {k: v for k, v in dict(app.config).items() if k.isupper()})
    fresh.TEMPLATE_CACHE = str(tmp_path)
    other = create_app(fresh)
    assert isinstance(other.jinja_env.bytecode_cache, template_cache.ReadOnlyCache)
    assert other.jinja_env.bytecode_cache.directory == str(tmp_path)


def test_the_image_translates_before_it_changes_to_the_apps_user():
    """The files are Python code: root writes them at the build, the app's user (USER askurious) can only read."""
    with open(os.path.join(ROOT, "deploy", "docker", "Dockerfile"), encoding="utf-8") as f:
        text = f.read()
    build = text.index("translate_templates.py /app/template_cache")
    assert build < text.index("USER askurious")
    assert build > text.index("COPY instance_overlay"), "after the installation's own templates are in the image"
    assert not re.search(r"chown[^\n]*template_cache", text)
