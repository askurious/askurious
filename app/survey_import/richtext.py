"""The texts of another survey program in the formatting of Askurious texts (app/items/base.py, `rich`).

LimeSurvey and Qualtrics store question texts as HTML, SoSci Survey as HTML or with a markup of its own (**bold**,
//italic//, [b]…[/b], "=== heading ==="). Askurious keeps a small markup: **bold**, *italic*, <u>, <sub>, <sup>,
lines starting with "- " as a list, a blank line between paragraphs. What it has no form for comes along as text:
a link as "text (address)", an image only by its name ("[Bild: logo.png]"), never loaded. Everything else of the
HTML (styles, scripts, attributes) is dropped.
"""
import re
from html import unescape
from html.parser import HTMLParser

from app.lang import de_en

_TAG = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
_KEEP = {"u": "u", "sub": "sub", "sup": "sup"}
_BOLD = ("b", "strong")
_ITALIC = ("i", "em")
_BLOCKS = ("p", "div", "section", "article", "blockquote", "table", "tr", "center")
_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_SILENT = ("script", "style", "head", "title", "noscript", "iframe", "object", "svg")
_ADDRESS = re.compile(r"^(?:https?://|mailto:)", re.I)


def image_label(name: str) -> str:
    return de_en("[Bild: {name}]", "[Image: {name}]", name=name)


def _image_name(src: str, alt: str) -> str:
    """What a text says of an image: its alternative text, else the last part of its address."""
    if alt.strip():
        return " ".join(alt.split())[:120]
    tail = src.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    return tail[:120] or "?"


class _Converter(HTMLParser):
    """Walks the HTML once and writes the markup; `images` collects what images the text named."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.images: list[str] = []
        self.lists: list[list[int]] = []  # per open list: [number of the next item] or [] for bullets
        self.links: list[str] = []
        self.silent = 0

    # --- writing --------------------------------------------------------------------------------------------------

    def put(self, text: str) -> None:
        if not self.silent:
            self.out.append(text)

    def newline(self, blank: bool = False) -> None:
        self.put("\n\n" if blank else "\n")

    # --- the parser's calls ------------------------------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        if tag in _SILENT:
            self.silent += 1
        elif tag in _BOLD or tag in _HEADINGS:
            if tag in _HEADINGS:
                self.newline(True)
            self.put("**")
        elif tag in _ITALIC:
            self.put("*")
        elif tag in _KEEP:
            self.put(f"<{_KEEP[tag]}>")
        elif tag == "br":
            self.newline()
        elif tag in _BLOCKS:
            self.newline(True)
        elif tag in ("ul", "ol"):
            self.lists.append([1] if tag == "ol" else [])
            self.newline()
        elif tag == "li":
            self._item()
        elif tag == "a":
            self.links.append(values.get("href", "").strip())
        elif tag == "img":
            name = _image_name(values.get("src", ""), values.get("alt", ""))
            self.images.append(name)
            self.put(image_label(name))
        elif tag in ("td", "th"):
            self.put(" ")

    def _item(self) -> None:
        self.newline()
        if self.lists and self.lists[-1]:
            self.put(f"{self.lists[-1][0]}. ")
            self.lists[-1][0] += 1
        else:
            self.put("- ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in _SILENT:
            self.silent -= 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _SILENT:
            self.silent = max(0, self.silent - 1)
        elif tag in _BOLD or tag in _HEADINGS:
            self.put("**")
            if tag in _HEADINGS:
                self.newline(True)
        elif tag in _ITALIC:
            self.put("*")
        elif tag in _KEEP:
            self.put(f"</{_KEEP[tag]}>")
        elif tag in _BLOCKS:
            self.newline(True)
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self.newline()
        elif tag == "a" and self.links:
            href = self.links.pop()
            if _ADDRESS.match(href):
                self.put(f" ({href[7:] if href.lower().startswith('mailto:') else href})")

    def handle_data(self, data: str) -> None:
        self.put(re.sub(r"\s+", " ", data))


def _tidy(text: str) -> str:
    """Spaces at the line ends gone, at most one blank line, marks that close right after opening dropped."""
    text = re.sub(r"\*\*\s*\*\*", "", text)
    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def from_html(html: str) -> tuple[str, list[str]]:
    """(the text in the markup of Askurious, the names of the images it showed). A text without any tag is taken
    as plain text: its line breaks stay."""
    if not html:
        return "", []
    if not _TAG.search(html):
        return _tidy(unescape(html)), []
    converter = _Converter()
    converter.feed(html)
    converter.close()
    return _tidy("".join(converter.out)), converter.images


# SoSci Survey's own marks (besides HTML): [b] [i] [u] [url=…]…[/url], //italic//, === heading ===
_BB = ((re.compile(r"\[b\](.*?)\[/b\]", re.I | re.S), r"**\1**"), (re.compile(r"\[i\](.*?)\[/i\]", re.I | re.S), r"*\1*"),
       (re.compile(r"\[u\](.*?)\[/u\]", re.I | re.S), r"<u>\1</u>"),
       (re.compile(r"\[url=([^\]\s]+)\](.*?)\[/url\]", re.I | re.S), r"\2 (\1)"),
       (re.compile(r"(?<![:/])//(?=\S)(.+?)(?<=\S)//"), r"*\1*"),
       (re.compile(r"^\s*={2,}\s*(.+?)\s*={2,}\s*$", re.M), r"**\1**"))


def from_sosci(text: str) -> tuple[str, list[str]]:
    """A text of SoSci Survey: its own marks first, then the HTML it may also hold."""
    for pattern, replacement in _BB:
        text = pattern.sub(replacement, text or "")
    if _TAG.search(text):
        # line breaks typed in SoSci's field count as such, also between HTML tags
        text = text.replace("\r\n", "\n").replace("\n", "<br>")
        text = re.sub(r"(<br>\s*)+(</?(?:p|div|ul|ol|li|h\d)\b)", r"\2", text, flags=re.I)
    return from_html(text)


def plain_line(text: str, limit: int = 300) -> str:
    """A text on one line without its marks, for titles and the names of options in a note."""
    found, _ = from_html(text or "")
    found = re.sub(r"\*\*|(?<!\w)\*|\*(?!\w)|</?(?:u|sub|sup)>", "", found)
    return " ".join(found.split())[:limit]
