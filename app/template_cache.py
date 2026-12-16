"""The translated templates of the image: Jinja translates a template into Python the first time a process needs it,
and a page of the researchers takes about a second for that instead of a tenth (602 templates, 16 s of CPU for all
of them; measured 2026-12-16). A web process is renewed after about a thousand requests and with every deploy, so
its first visitor of each page waited. The image therefore carries the translation of every template, written once
at its build (tools/translate_templates.py, deploy/docker/Dockerfile), and a process only reads it.

Only read: the files are Python code (marshal), so the app never writes them and takes them only from a folder the
build made, which the user of the app cannot write to. Jinja checks each file against the checksum of the template's
source and the version of Python and Jinja; a template without a fitting file (changed, of a module, of another
installation) is translated as before."""
import os

from jinja2 import FileSystemBytecodeCache

from app.template_indent import WithoutIndentation

# more than the templates there are (602, 2026-12-16): Jinja's own 400 dropped and translated some again and again
CACHE_SIZE = 1000


class ReadOnlyCache(FileSystemBytecodeCache):
    """The translations of a folder, read and never written."""

    def dump_bytecode(self, bucket):
        return None

    def clear(self):
        return None


class _WritingCache(FileSystemBytecodeCache):
    """For the build: the same files, written."""


def folder(app):
    """The folder with the translations of this installation, or None without one (development, tests)."""
    path = app.config.get("TEMPLATE_CACHE") or ""
    return path if path and os.path.isdir(path) else None  # storage: local (files of the image, beside the code)


def setup(app):
    """Before the first template is asked for: Jinja keeps more templates per process, and reads the translations
    of the image where it has them."""
    options = dict(app.jinja_options)
    options["extensions"] = [*options.get("extensions", ()), WithoutIndentation]  # pages without their indentation
    app.jinja_options = {**options, "cache_size": CACHE_SIZE}
    path = folder(app)
    if path:
        app.jinja_options["bytecode_cache"] = ReadOnlyCache(path)


def compile_all(app, path):
    """Translate every template the app can load into `path`; returns how many. A template that does not translate
    (none today) is left out and named: it fails at its page as before."""
    os.makedirs(path, exist_ok=True)  # storage: local (files of the image, beside the code)
    env = app.jinja_env
    before = env.bytecode_cache
    env.bytecode_cache = _WritingCache(path)
    done, failed = 0, []
    try:
        for name in env.list_templates():
            try:
                env.get_template(name)
                done += 1
            except Exception as e:  # noqa: BLE001 - any template that does not translate is only left out
                failed.append(f"{name}: {type(e).__name__}")
    finally:
        env.bytecode_cache = before
    return done, failed
