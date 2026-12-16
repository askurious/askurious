"""Pages go out without the indentation of their templates (app/template_indent.py)."""
import re

from app.template_indent import strip


def test_blanks_around_line_breaks_go_and_the_lines_stay():
    source = "<div>\n    <p>a  b</p>   \n\t<span>c</span>\n</div>\n"
    assert strip(source) == "<div>\n<p>a  b</p>\n<span>c</span>\n</div>\n"
    assert strip(source).count("\n") == source.count("\n")


def test_what_is_kept_as_written():
    for tag in ("pre", "textarea", "script", "style"):
        kept = f"<{tag} class='x'>\n    one\n      two  \n</{tag}>"
        assert strip(f"<div>\n   {kept}\n   </div>") == f"<div>\n{kept}\n</div>"


def test_only_html_templates(app):
    from app.template_indent import WithoutIndentation

    ext = WithoutIndentation(app.jinja_env)
    assert ext.preprocess("a\n   b", "x/y.md") == "a\n   b"
    assert ext.preprocess("a\n   b", "x/y.html") == "a\nb"


def test_a_page_carries_no_indentation_and_filled_in_text_keeps_its_blanks(app, client, survey):
    with app.test_request_context():
        from flask import render_template_string

        shown = render_template_string("<p class='x'>\n    {{ text }}\n</p>", text="one\n    two")
    assert "one\n    two" in shown  # a template from a string is not an .html file: as written
    page = client.get("/").get_data(as_text=True)
    assert not re.search(r"\n[ \t]+<(?!/?(pre|textarea|script|style))", page[: page.index("</head>")])
    body = client.get("/surveys/1/editor/").get_data(as_text=True)
    indented = len(re.findall(r"\n[ \t]+<", body))
    assert indented < 20, f"{indented} indented lines: is the step of app/template_indent.py still in place?"
