"""The style sheets of the researchers' pages: app/static/app.css with what every page needs, and
app/static/css/<folder>.css with what only the pages of one template folder need (each such page loads it in the block
page_css of base.html). Tests that look for a rule read them together, wherever the rule lives."""
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"


def page_sheets():
    return sorted((STATIC / "css").glob("*.css"))


def researcher_css():
    """app.css followed by every page sheet, in the order a page of that folder reads them"""
    parts = [(STATIC / "app.css").read_text(encoding="utf-8")]
    parts += [p.read_text(encoding="utf-8") for p in page_sheets()]
    return "\n".join(parts)
