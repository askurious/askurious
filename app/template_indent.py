"""Pages without the indentation of their templates: the templates are indented for their readers, and every page
carried those blanks to the browser (about an eighth of a page, 30 KB of the questionnaire's; measured 2026-12-16).
Pages go out unpacked on purpose (deploy/docker/nginx/askurious.conf.template: a packed page with a secret and
something the visitor typed opens the door to BREACH), so the blanks are left out where they come from: in the
source of a template, before Jinja translates it.

Only the blanks at the start and the end of a line of the template itself; the line breaks stay, so a browser
shows the same (a line break is the same white space to it) and the line numbers of an error still fit. What a
page fills in ({{ ... }}: answers, texts of a survey) is never touched, and neither is what stands between <pre>,
<textarea>, <script> and <style> in a template."""
import re

from jinja2.ext import Extension

KEPT = re.compile(r"<(pre|textarea|script|style)\b.*?</\1\s*>", re.S | re.I)
BLANKS = re.compile(r"[ \t]+\n[ \t]*|\n[ \t]+")


def strip(source: str) -> str:
    """The source of a template without the blanks around its line breaks, outside the parts kept as written."""
    out, at = [], 0
    for kept in KEPT.finditer(source):
        out.append(BLANKS.sub("\n", source[at:kept.start()]))
        out.append(kept.group(0))
        at = kept.end()
    out.append(BLANKS.sub("\n", source[at:]))
    return "".join(out)


class WithoutIndentation(Extension):
    """Jinja reads every HTML template through strip(); other templates (Markdown, mails as text, SVG) as written."""

    def preprocess(self, source, name, filename=None):
        return strip(source) if name and name.endswith(".html") else source
