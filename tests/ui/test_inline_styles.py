"""Inline styles in the templates, kept by a ratchet (code quality review 2026-12-02, E11).

A look belongs in a style sheet: app.css for what pages of several folders share, app/static/css/<folder>.css for one
folder (tests/ui/test_page_styles.py), with the tokens of app.css. An attribute `style="..."` in a template stays only
where it carries a value of the page: the width of a bar, a colour of the palette, a position (`style="width: {{ pct
}}%"`, better as a CSS variable `style="--pct: {{ pct }}%"` that a rule uses). What stands in the templates today is
counted per file in tests/inline_styles_rest.json, and the list only shrinks: one more `style=` in a file fails here,
and after moving some into classes

    python tests/ui/test_inline_styles.py --update

lowers the counts. Never raise a count or add a file by hand. The attributes left are values of the page (bars,
colours, positions) and the samples of the participant look (participant/theme_sample.html, the ACA task), whose
custom properties stand for the values a real page sets.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATES = os.path.join(ROOT, "app", "templates")
REST = os.path.join(ROOT, "tests", "inline_styles_rest.json")
STYLE = re.compile(r"""(?<![\w-])(?<!set )style\s*=\s*["']""")  # the attribute, not data-style or {% set style %}


def counts():
    """{template relative to app/templates with /: number of style attributes}, sorted."""
    out = {}
    for folder, _, names in os.walk(TEMPLATES):
        for name in names:
            if name.endswith((".html", ".svg", ".xml")):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:  # storage: local
                    n = len(STYLE.findall(f.read()))
                if n:
                    out[os.path.relpath(path, TEMPLATES).replace(os.sep, "/")] = n
    return dict(sorted(out.items()))


def rest():
    with open(REST, encoding="utf-8") as f:  # storage: local
        return json.load(f)


def compare(now, allowed):
    """(more, fewer): lines for every template above, and below, the list."""
    more, fewer = [], []
    for path in sorted(set(now) | set(allowed)):
        n, m = now.get(path, 0), allowed.get(path, 0)
        if n > m:
            more.append(f"{path}: {n} statt {m}")
        elif n < m:
            fewer.append(f"{path}: {n} statt {m}")
    return more, fewer


def test_no_new_inline_style():
    more, _ = compare(counts(), rest())
    assert not more, ("Neue style-Attribute in Templates: das Aussehen gehört in eine Klasse von app.css oder "
                      "app/static/css/<ordner>.css; ein Wert der Seite als CSS-Variable (style=\"--x: {{ x }}\"). "
                      + "; ".join(more[:20]))


def test_the_rest_list_only_shrinks():
    _, fewer = compare(counts(), rest())
    assert not fewer, ("Weniger style-Attribute als in tests/inline_styles_rest.json notiert, bitte die Liste senken: "
                       "python tests/ui/test_inline_styles.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_count_sees_both_quotes_and_no_lookalike(tmp_path, monkeypatch):
    (tmp_path / "a.html").write_text('<p style="x"></p><p style = \'y\'></p><p data-style="z"></p>'
                                     '<p>{{ style }}</p>{% set style = "x" %}', encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "TEMPLATES", str(tmp_path))
    assert counts() == {"a.html": 2}
    assert compare({"a.html": 2}, {"a.html": 1, "b.html": 1}) == (["a.html: 2 statt 1"], ["b.html: 0 statt 1"])


def update():
    now = counts()
    more, _ = compare(now, rest()) if os.path.exists(REST) else ([], [])
    if more:  # the list only shrinks: new styles go into a class, not into the list
        print("Neue style-Attribute, die Liste wird nicht geändert: " + "; ".join(more[:20]))
        sys.exit(1)
    with open(REST, "w", encoding="utf-8", newline="\n") as f:  # storage: local
        json.dump(now, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"{sum(now.values())} style-Attribute in {len(now)} Templates")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
