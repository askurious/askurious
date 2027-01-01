"""Ctrl+Enter (Cmd+Enter on a Mac) sends what is written in a multi-line field: in every dialog and in the forms
marked data-submit-keys (app/static/app.js), in the comments of a test run (comments.js) and in memos."""
from pathlib import Path

ROOT = Path(__file__).parents[2] / "app"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_the_scripts_listen_and_only_once():
    assert 'area.closest("dialog, [data-submit-keys]")' in read("static/app.js")
    for script in ("static/comments.js", "static/transcript_coding_memos.js"):
        assert "e.ctrlKey || e.metaKey" in read(script), script
    assert "data-submit-keys" not in read("static/ainstein.js")  # a second listener would send twice


def test_the_forms_to_write_and_send_are_marked():
    for template in ("feedback/_form.html", "feedback/index.html", "feedback/scale.html", "ainstein/index.html",
                     "ainstein/finish.html", "constructs/linked.html", "org/people.html"):
        assert "<textarea data-submit-keys" in read("templates/" + template) or \
               " data-submit-keys " in read("templates/" + template), template
