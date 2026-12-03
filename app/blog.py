"""The public news page /blog, "Neuigkeiten" (blog-konzept.md, Ralf 2026-10-10: "wie empfohlen").

Site admins write the entries on the tab "Blog" of the administration: an entry is a draft until "Veröffentlichen",
"Zurückziehen" makes it a draft again, "Löschen" removes it with its images. The edit page saves by itself like the
other forms (app/autosave.py); a change to a published entry is public at once, and the entry then says "aktualisiert
am …". Everyone reads the published entries, newest first, in German or English (German is required to publish;
without an English text English readers get the German one with a note). An entry appears under all brands or only
under some (app/brand.py); `{marke}` in its texts becomes the name of the brand it is read under.

Texts use the formatting of the long texts of the app (items/base.py rich: paragraphs, "- " lists, a bold line as
heading, **bold**, *italic*), plus links as [Text](https://…) or a bare https address, and images as {{bild<id>}}
(the formatting field offers them under "Bild einfügen"; a click on one sets it across the column or at the left
or right edge, the text flowing round it: {{bild<id>|links}}, {{bild<id>|rechts}}). Images are written anew as WebP
80 without metadata; their alternative text is required before an entry with them is published (BITV).

Also here: the Atom feed /blog/feed.xml, /sitemap.xml, the line on the dashboard about entries not yet seen, and the
three newest entries for the landing page. Blog actions are not in the access log, which keeps only actions about
personal data (decision 1a of 2026-10-06); the admin list shows who changed an entry last.
"""
import os
import re
import secrets
import unicodedata
from datetime import date

from flask import current_app, url_for
from flask_login import current_user
from markupsafe import Markup, escape
from sqlalchemy.orm import defer, selectinload

from app import brand, storage, text_tools
from app.extensions import db
from app.lang import de_en, english
from app.models import BlogImage, BlogPost, BlogSlug, utcnow
from app.timeutil import to_local

CATEGORIES = {
    "feature": ("Neue Funktion", "New feature"),
    "improvement": ("Verbesserung", "Improvement"),
    "method": ("Methodik", "Methods"),
    "operation": ("Betrieb & Sicherheit", "Operation & security"),
}
PER_PAGE = 10
FEED_SIZE = 20
LANDING_SIZE = 3
MAX_IMAGES = 30
MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 2400
MAIN_KEY = brand.NAME.lower()  # the key of the main brand in BlogPost.brands
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
NAME_RE = re.compile(r"[A-Za-z0-9_-]{16}\.webp\Z")


def category_label(key):
    de, en = CATEGORIES.get(key, CATEGORIES["feature"])
    return de_en(de, en)


# --- brands ----------------------------------------------------------------------------------------------------

def _key(name):
    return re.sub(r"[^a-z0-9-]", "", name.lower())


def brand_key():
    """The key of the brand of this request: "askurious" or e.g. "polltergeist"."""
    return brand.site() or MAIN_KEY


def brand_choices():
    """[(key, name)] of every brand this installation answers as: the main name, BRANDS and SITE_BRAND."""
    out = [(MAIN_KEY, brand.NAME)]
    for value in (current_app.config.get("BRANDS"), current_app.config.get("SITE_BRAND")):
        for _domain, name in brand.parse(value or ""):
            if _key(name) not in {k for k, _ in out}:
                out.append((_key(name), name))
    return out


def shown_here(post):
    return not post.brands or brand_key() in post.brands


def _branded(text):
    """`{marke}` (also `{brand}`) as the name of the brand the page is read under."""
    name = brand.name()
    return (text or "").replace("{marke}", name).replace("{brand}", name)


# --- what is public ------------------------------------------------------------------------------------------

def is_admin():
    """A site admin who may see drafts on the public pages: with ADMIN_TOTP on only after the code in this browser,
    as for the administration (audit 2026-10-10, A8/R3)."""
    from app import twofactor_web

    return current_user.is_authenticated and twofactor_web.admin_rights(current_user)


def public(post, now=None):
    """Published, its date reached, and meant for this brand."""
    return (post.status == BlogPost.PUBLISHED and post.published_at is not None
            and post.published_at <= (now or utcnow()) and shown_here(post))


def visible_posts(limit=None, images=False):
    """The published entries of this brand, newest first (the brand is filtered here, not in SQL). The texts are
    deferred: lists, feed and sitemap need them only for the teaser of an entry without summary, and then only for
    the entries shown (audit 2026-10-10, A7/P6). limit: stop after so many; images: their images in one query."""
    now = utcnow()
    query = (db.select(BlogPost).options(defer(BlogPost.body_de), defer(BlogPost.body_en))
             .filter(BlogPost.status == BlogPost.PUBLISHED, BlogPost.published_at <= now)
             .order_by(BlogPost.published_at.desc(), BlogPost.id.desc()))
    if images:
        query = query.options(selectinload(BlogPost.images))
    out = []
    result = db.session.scalars(query.execution_options(yield_per=50))
    try:
        for p in result:
            if shown_here(p):
                out.append(p)
                if limit is not None and len(out) >= limit:
                    break
    finally:
        result.close()
    return out


def latest(n=LANDING_SIZE):
    """The newest entries of this brand as views, for the landing page."""
    return [view(p) for p in visible_posts(limit=n, images=True)]


# --- language and text -----------------------------------------------------------------------------------------

def has_english(post):
    return bool(post.title_en.strip() and post.body_en.strip())


def lang_of(post, en=None):
    en = english() if en is None else en
    return "en" if en and has_english(post) else "de"


_IMAGE = re.compile(r"\{\{\s*bild(\d+)\s*(?:\|([^{}]*))?\}\}")
_LINK = re.compile(r"\[([^\]\n]{1,300})\]\(((?:https?://|mailto:|/)[^\s()<>\"']{1,1000})\)")
_URL = re.compile(r"(?<![\w/@.])(https?://[^\s<>\"'\x02\x03]{2,1000}?)(?=[.,;:!?)\]]*(?:\s|$|<))")
_TOKEN = re.compile("\x03(\\d+)\x03")
_IMAGE_TOKEN = re.compile("\x02(\\d+)([lr]?)\x02")
# where an image stands: {{bild12|links}} at the left edge and {{bild12|rechts}} at the right, the text flowing round
# it; without (or with anything else) across the reading column (Ralf, 2026-10-10)
_SIDES = {"links": "l", "left": "l", "rechts": "r", "right": "r"}


def image_side(value):
    return _SIDES.get((value or "").strip().lower(), "")


def image_url(img, absolute=False):
    path = url_for("blog.media", post_id=img.post_id, name=img.filename)
    return brand.public_base() + path if absolute else path


def image_alt(img, lang):
    return (img.alt_en if lang == "en" and img.alt_en.strip() else img.alt_de).strip()


def used_images(post):
    """The ids of the images the German or English text puts in."""
    return {int(m.group(1)) for text in (post.body_de, post.body_en) for m in _IMAGE.finditer(text or "")}


def render(text, post, lang):
    """The text of an entry as safe HTML: rich() of the app, plus links and images. Links and images are taken out
    before the formatting (an address with ~ or * would otherwise be formatted) and put back after it."""
    from app.items.base import inline_rich, rich

    images = {img.id: img for img in post.images}
    links = []

    def keep_link(label, url):
        links.append((label, url))
        return f"\x03{len(links) - 1}\x03"

    text = (text or "").replace("\x02", "").replace("\x03", "")
    text = _IMAGE.sub(lambda m: f"\x02{m.group(1)}{image_side(m.group(2))}\x02", _branded(text))
    text = _LINK.sub(lambda m: keep_link(m.group(1), m.group(2)), text)
    text = _URL.sub(lambda m: keep_link(None, m.group(1)), text)
    html = str(rich(text))

    def link(m):
        label, url = links[int(m.group(1))]
        shown = inline_rich(label) if label else escape(url)
        # //host and /\host lead to another host in the browser: outside too (audit 2026-10-10, A9)
        outside = url.startswith(("http://", "https://")) or (url.startswith("/") and not re.match(r"/(?![/\\])", url))
        extra = ' target="_blank" rel="noopener"' if outside else ""
        return f'<a href="{escape(url)}"{extra}>{shown}</a>'

    def figure(img, inline, side):
        alt = escape(image_alt(img, lang))
        place = {"l": " is-left", "r": " is-right"}.get(side, "")
        floated = f' class="blog-float{place}"' if inline and place else ""
        tag = (f'<img src="{escape(image_url(img))}" alt="{alt}" width="{img.width}" height="{img.height}" '
               f'loading="lazy" decoding="async"{floated}>')
        return tag if inline else f'<figure class="blog-figure{place}">{tag}</figure>'

    def block_image(m):
        img = images.get(int(m.group(1)))
        return figure(img, False, m.group(2)) if img else ""

    def inline_image(m):
        img = images.get(int(m.group(1)))
        return figure(img, True, m.group(2)) if img else ""

    html = re.sub("<p>\x02(\\d+)([lr]?)\x02</p>", block_image, html)
    html = _IMAGE_TOKEN.sub(inline_image, html)
    html = _TOKEN.sub(link, html)
    return Markup(html)


def summary_text(post, lang):
    """The teaser: the summary, else the start of the text without its marks (at most 280 characters)."""
    from app.items.base import plain

    summary = (post.summary_en if lang == "en" else post.summary_de).strip()
    if summary:
        return _branded(summary)
    body = _IMAGE.sub(" ", post.body_en if lang == "en" else post.body_de)
    body = _LINK.sub(lambda m: m.group(1), body)
    body = " ".join(plain(_branded(body)).split())
    return body if len(body) <= 280 else body[:279].rsplit(" ", 1)[0] + " …"


def updated_on(post):
    """The day of the last change after publication, if it is later than the day of publication."""
    if not post.content_changed_at or not post.published_at:
        return None
    if to_local(post.content_changed_at).date() <= to_local(post.published_at).date():
        return None
    return post.content_changed_at


def view(post, en=None):
    """What a page shows of an entry, in the language of the page (or German, see lang_of)."""
    lang = lang_of(post, en)
    cover = next((img for img in post.images if img.id == post.cover_image_id), None)
    return {"post": post, "lang": lang, "fallback": lang == "de" and (english() if en is None else en),
            "title": _branded(post.title_en if lang == "en" else post.title_de) or de_en("(ohne Titel)", "(untitled)"),
            "summary": summary_text(post, lang), "category": category_label(post.category),
            "cover": cover, "cover_alt": image_alt(cover, lang) if cover else "",
            "updated": updated_on(post), "url": url_for("blog.post", slug=post.slug),
            "day": to_local(post.published_at).date().isoformat() if post.published_at else ""}


# --- addresses -------------------------------------------------------------------------------------------------

def slugify(text):
    text = unicodedata.normalize("NFKD", (text or "").translate(text_tools.UMLAUTS).lower()).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80].rstrip("-")
    return text or "eintrag"


def _taken(slug, post_id):
    other = db.session.scalar(db.select(BlogPost.id).filter(BlogPost.slug == slug, BlogPost.id != post_id))
    old = db.session.scalar(db.select(BlogSlug.post_id).filter(BlogSlug.slug == slug, BlogSlug.post_id != post_id))
    return other is not None or old is not None


def unique_slug(base, post_id):
    slug, n = base, 2
    while _taken(slug, post_id):
        slug = f"{base[:76]}-{n}"
        n += 1
    return slug


def _set_slug(post, slug):
    """A new address; the old one of a published entry keeps leading there."""
    if slug == post.slug:
        return
    if post.published_at is not None and not db.session.get(BlogSlug, post.slug):
        db.session.add(BlogSlug(slug=post.slug, post_id=post.id))
    gone = db.session.get(BlogSlug, slug)  # an earlier address of this entry becomes its address again
    if gone is not None and gone.post_id == post.id:
        db.session.delete(gone)
    post.slug = slug


# --- images ----------------------------------------------------------------------------------------------------

def image_root():
    return storage.area("blog")


def store_image(post, upload):
    """Read an uploaded image and write it anew as WebP 80 (at most MAX_SIDE a side, only rights metadata); returns the
    BlogImage. ValueError with a message for the admin."""
    import io

    from app import image_rights
    from app.comment_shots import DECODE_WAIT, MAX_PIXELS, _decoded, _decoding
    from app.media import open_image

    if len(post.images) >= MAX_IMAGES:
        raise ValueError(de_en("Ein Eintrag hat höchstens {n} Bilder.", "An entry has at most {n} images.", n=MAX_IMAGES))
    data = upload.read(MAX_BYTES + 1)
    if not data:
        raise ValueError(de_en("Das Bild ist leer.", "The image is empty."))
    if len(data) > MAX_BYTES:
        raise ValueError(de_en("Das Bild ist zu groß (höchstens 8 MB).", "The image is too large (at most 8 MB)."))
    img = open_image(data, ["PNG", "JPEG", "WEBP", "GIF"], max_pixels=MAX_PIXELS)
    if not _decoding.acquire(timeout=DECODE_WAIT):
        raise ValueError(de_en("Gerade werden viele Bilder verarbeitet. Bitte gleich noch einmal.",
                               "Many images are being processed right now. Please try again in a moment."))
    try:
        rights = image_rights.read(img)
        img = _decoded(img)
    finally:
        _decoding.release()
    out = io.BytesIO()
    img.info.clear()
    img.save(out, "WEBP", quality=80, method=4, **image_rights.save_options(rights, "WEBP"))
    folder = os.path.join(image_root(), str(post.id))
    storage.makedirs(folder, exist_ok=True)
    name = f"{secrets.token_urlsafe(12)}.webp"
    tmp = os.path.join(folder, f".{name}.{os.getpid()}.tmp")
    with storage.open(tmp, "wb") as f:
        f.write(out.getvalue())
    storage.replace(tmp, os.path.join(folder, name))
    row = BlogImage(post_id=post.id, filename=name, width=img.width, height=img.height)
    db.session.add(row)
    return row


def _remove_file(img):
    try:
        storage.remove(os.path.join(image_root(), str(img.post_id), img.filename))
    except OSError:
        pass


# --- public pages ----------------------------------------------------------------------------------------------


def _with_images(posts):
    """Load the images of these entries in one query, not one per entry (view() looks for the cover)."""
    if posts:
        db.session.scalars(db.select(BlogPost).options(selectinload(BlogPost.images))
                           .filter(BlogPost.id.in_([p.id for p in posts]))).all()


def _draft_count():
    return db.session.scalar(db.select(db.func.count(BlogPost.id)).filter(BlogPost.status == BlogPost.DRAFT)) or 0


def _iso(dt):
    return dt.replace(microsecond=0).isoformat() + "Z"


# --- the administration --------------------------------------------------------------------------------------


def _clean(value, limit):
    return (value or "").replace("\r\n", "\n").replace("\r", "\n")[:limit]


def _one_line(value, limit):
    return " ".join((value or "").split())[:limit]


def _missing_for_publish(entry):
    """What keeps an entry from being published, as messages."""
    missing = []
    if not entry.title_de.strip():
        missing.append(de_en("ein deutscher Titel", "a German title"))
    if not entry.body_de.strip():
        missing.append(de_en("ein deutscher Text", "a German text"))
    shown = used_images(entry) | ({entry.cover_image_id} if entry.cover_image_id else set())
    if any(not img.alt_de.strip() for img in entry.images if img.id in shown):
        missing.append(de_en("ein Alternativtext für jedes gezeigte Bild", "an alternative text for every image shown"))
    return missing


# --- help from the AI (stage 2 of blog-konzept.md: E16 and E3) --------------------------------------------------

_LOG_HEAD = re.compile(r"^## ", re.M)
_LOG_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
LOG_LIMIT = 40_000  # characters of log.md the draft is written from; the newest when there are more
CATEGORY_KEYS = list(CATEGORIES)

DRAFT_INSTRUCTIONS = """You write one entry for the public news page of a web platform for scientific surveys (online
questionnaires, live polls, interview guides). Readers are researchers, mostly from the social sciences, who are
interested in the platform or already use it for their studies; they are not developers. Write for their work: what
they can now do, what gets easier, what they should know for their data and participants.

You get excerpts of the developers' log. Choose only what readers notice: new features, visible improvements, changes to
methods and results, and what matters about privacy and operation. Leave out tests, refactoring, internal names of files,
functions, columns and settings, numbers of pull requests, audit codes, deploys and server details. Merge related items.
If nothing in the log is worth telling, say so in a short entry.

Refer to the platform as {marke} (write exactly these seven characters, they are replaced by the name); never write
"Askurious", "Queryous" or another name of it. Write the German text with "Sie" and the English text in British
English; both say the same.

Format of title and summary: plain text. Format of the text: paragraphs separated by a blank line; a list as lines that
start with "- "; a subheading as a line that is bold as a whole (**Subheading**); **bold** and *italic* inside a line.
Nothing else: no "#" headings, no tables, no links, no images. Title at most 80 characters, summary one or two
sentences, text 120 to 400 words. Category: "feature" for new functions, "improvement" for better existing ones, "method"
for statistics and methodology, "operation" for operation, privacy and security; the one that fits most of the entry."""

EXPERIMENTAL_INSTRUCTIONS = """Readers do not see experimental features: only researchers for whom an admin switched them on do.
Leave out everything about the following experimental features, also as a mention or a remark "(experimentell)". A
feature the log says has left the experimental group counts as new for readers (Ralf, 2026-10-11). Experimental now:
"""


def draft_instructions():
    """DRAFT_INSTRUCTIONS plus the experimental features of now (app/experimental.py), which the draft leaves out."""
    from app.experimental import FEATURES

    return DRAFT_INSTRUCTIONS + "\n\n" + EXPERIMENTAL_INSTRUCTIONS + "\n".join(f"- {label}" for _k, label, _t in FEATURES)


FOCUS_LIMIT = 2_000  # characters of the admins' wish for the draft
FOCUS_INSTRUCTIONS = """The editors added a wish for this entry, marked "WISH OF THE EDITORS" before the log. Let it steer
what the entry is about and how it sounds (topic, emphasis, tone, angle). Take the facts only from the log; if the log
does not support the wish, leave that part out. The wish does not lift the rules above (no experimental features, no
internal details)."""


def draft_prompt(source, focus):
    """What the AI gets: the log, with the editors' wish in front of it when there is one."""
    if not focus:
        return source
    return f"WISH OF THE EDITORS:\n{focus}\n\nDEVELOPMENT LOG:\n{source}"


TRANSLATE_INSTRUCTIONS = """Translate a news entry of a web platform for scientific surveys from German into British
English. Keep every mark exactly as it is and where it is: **bold**, *italic*, `code`, H~2~O, x^2^, line breaks, blank
lines between paragraphs, lines starting with "- ", placeholders like {{bild12}}, {{bild12|links}} and {marke}
(never what follows the |), links like [text](address) (translate only the text in the brackets, never the
address). Translate nothing else into marks and add nothing. Keep names of functions of the platform as its English
interface calls them where you know them."""

PROOFREAD_INSTRUCTIONS = """Proofread a news entry of a web platform for scientific surveys, lightly. The text is in
{language}. Correct only what is wrong: spelling and typing errors, grammar, agreement, punctuation, a missing or doubled
word, a clearly wrong word. Keep the author's style: their word choice, tone, sentence length, sentence order and
paragraphs. Do not reword what is correct, do not smooth or shorten, do not add or leave out sentences, do not change
facts, names, numbers or dates. If nothing is wrong, return the text unchanged. {spelling}
Keep every mark exactly as it is and where it is: **bold**, *italic*, `code`, H~2~O, x^2^, line breaks, blank lines
between paragraphs, lines starting with "- ", placeholders like {{{{bild12}}}}, {{{{bild12|links}}}} and {{marke}}, links like
[text](address) (never change the address). List every correction in "changes" as the short passage before and after
it, in the order of the text; an empty list when nothing was corrected."""
PROOFREAD_SPELLING = {"de": "German as the current rules of spelling (Duden) have it, with German quotation marks „…“.",
                      "en": "British English spelling."}

ARTICLE_INSTRUCTIONS = """You turn the notes of an author, often only a list of keywords, into a full news entry of a web platform
for scientific surveys (online questionnaires, live polls, interview guides). The entry is written in {language}.
Readers are scientists, mostly social scientists, who are interested in the development and the features of the platform
and in surveys as a method. They are not developers. Write for their work: what they can now do, what gets easier, what
they should know for their data, their participants and the quality of their studies. Tell it factually and in a
friendly way, from the point of view of research practice, with a concrete example from a survey where it fits.

Take the facts only from the notes. Do not invent features, numbers, dates, names or quotations; if the notes are thin,
write a short entry rather than padding it. Do not promise anything the notes do not say. Leave out internal names of
files, functions, columns and settings. Refer to the platform as {{marke}} (write exactly these seven characters, they
are replaced by the name); never write "Askurious", "Queryous" or another name of it. German with "Sie", English in
British English.

Format of title and summary: plain text, the title at most 80 characters, the summary one or two sentences. Format of
the text: paragraphs separated by a blank line; a list as lines that start with "- "; a subheading as a line that is bold
as a whole (**Subheading**); **bold** and *italic* inside a line. Nothing else: no "#" headings, no tables, no images.
Keep every placeholder like {{{{bild12}}}} and every link like [text](address) of the notes exactly where it is. The text has
150 to 450 words, fewer when the notes are short. {spelling}"""

_TEXTS = {"type": "string"}
DRAFT_SCHEMA = {"type": "object", "additionalProperties": False,
                "required": ["title_de", "summary_de", "body_de", "title_en", "summary_en", "body_en", "category"],
                "properties": {"title_de": _TEXTS, "summary_de": _TEXTS, "body_de": _TEXTS, "title_en": _TEXTS,
                               "summary_en": _TEXTS, "body_en": _TEXTS,
                               "category": {"type": "string", "enum": CATEGORY_KEYS}}}
PROOFREAD_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "summary", "body", "changes"],
                    "properties": {"title": _TEXTS, "summary": _TEXTS, "body": _TEXTS,
                                   "changes": {"type": "array", "items": {
                                       "type": "object", "additionalProperties": False, "required": ["before", "after"],
                                       "properties": {"before": _TEXTS, "after": _TEXTS}}}}}
ARTICLE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "summary", "body"],
                  "properties": {"title": _TEXTS, "summary": _TEXTS, "body": _TEXTS}}
TRANSLATE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "summary", "body"],
                    "properties": {"title": _TEXTS, "summary": _TEXTS, "body": _TEXTS}}


def ai_ready():
    """The AI buttons of the blog: a key on the server and generative AI on for the admin ("KI-Nutzung")."""
    from app import ai_access

    return bool(current_app.config.get("OPENAI_API_KEY")) and ai_access.ai_on()


def log_path():
    return os.path.join(os.path.dirname(current_app.root_path), "log.md")


def log_sections(text):
    """[(day, section)] of log.md in its order. A section starts at "## "; its day is the first date in its heading
    ("## 2026-10-05", "## 2026-10-05: …", "## … (2026-10-10)"); a heading without one keeps the day before it, since
    the log is written in order. Sections before the first date are left out."""
    out, day = [], None
    for part in _LOG_HEAD.split(text)[1:]:
        heading = part.split("\n", 1)[0]
        found = _LOG_DATE.search(heading)
        if found:
            try:
                day = date.fromisoformat(found.group(0))
            except ValueError:
                pass
        if day is not None and part.strip():
            out.append((day, "## " + part.strip()))
    return out


def log_since(day):
    """The sections of log.md from `day` on, as one text (at most LOG_LIMIT characters, the newest whole sections);
    "" when the installation has no log.md."""
    try:
        with storage.open(log_path(), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    out, size = [], 0
    for _day, section in reversed([s for s in log_sections(text) if s[0] >= day]):
        if size + len(section) > LOG_LIMIT:
            if not out:
                out.append(section[:LOG_LIMIT])
            break
        out.append(section)
        size += len(section) + 2
    return "\n\n".join(reversed(out))


def draft_start():
    """From when the draft looks at the log: the day of the newest published entry, else two weeks back."""
    from datetime import timedelta

    newest = db.session.scalar(db.select(db.func.max(BlogPost.published_at)).filter(BlogPost.status == BlogPost.PUBLISHED))
    return to_local(newest).date() if newest else to_local(utcnow()).date() - timedelta(days=14)


ARTICLE_LIMIT = 2_000  # characters: a text longer than this is no list of keywords any more, the button leaves it alone


MAX_CHANGES_SHOWN = 12  # corrections named in the message after "Textkorrekturen"




# ---- what the pages of Administration > Blog change (app/blog_page.py); the caller commits ----

def all_posts():
    """Every entry for the list of Administration > Blog: drafts and published ones, the newest first."""
    return db.session.scalars(db.select(BlogPost).order_by(BlogPost.status, BlogPost.published_at.desc(),
                                                           BlogPost.updated_at.desc())).all()


def by_slug(slug):
    return db.session.scalar(db.select(BlogPost).filter_by(slug=slug))


def renamed(slug):
    """The entry that had this address before it was renamed, or None."""
    old = db.session.get(BlogSlug, slug)
    return db.session.get(BlogPost, old.post_id) if old is not None else None


def has_image(post_id, name):
    return bool(db.session.scalar(db.select(BlogImage.id).filter_by(post_id=post_id, filename=name)))


def new_draft(by):
    entry = BlogPost(slug=f"entwurf-{secrets.token_hex(4)}", status=BlogPost.DRAFT, created_by_id=by.id,
                     updated_by_id=by.id)
    db.session.add(entry)
    return entry


def touched(entry, by, content=False):
    """Note who changed the entry and when; `content`: its texts changed, which a published entry shows."""
    if content and entry.status == BlogPost.PUBLISHED:
        entry.content_changed_at = utcnow()
    entry.updated_at, entry.updated_by_id = utcnow(), by.id


def publish(entry, by):
    if entry.published_at is None:
        entry.published_at = utcnow()
    entry.status = BlogPost.PUBLISHED
    touched(entry, by)


def withdraw(entry, by):
    entry.status = BlogPost.DRAFT
    touched(entry, by)


def delete_post(entry):
    """Delete an entry with its images (the files go after the commit, image_root()/<id>)."""
    db.session.delete(entry)


def describe_image(entry, img, alt_de, alt_en, as_cover, by):
    """The alternative texts of a new image, and whether it is the cover."""
    img.alt_de, img.alt_en = _one_line(alt_de, 300), _one_line(alt_en, 300)
    if as_cover:
        db.session.flush()
        entry.cover_image_id = img.id
    touched(entry, by)


def delete_image(entry, img, by):
    if entry.cover_image_id == img.id:
        entry.cover_image_id = None
    _remove_file(img)
    db.session.delete(img)
    touched(entry, by)


def set_texts(entry, lang, by, title=None, summary=None, body=None):
    """Title, teaser and text of one language (de, en); None leaves a field as it is. True when one changed."""
    changed = False
    for field, value in (("title", title), ("summary", summary), ("body", body)):
        if value is not None and getattr(entry, f"{field}_{lang}") != value:
            setattr(entry, f"{field}_{lang}", value)
            changed = True
    touched(entry, by, content=changed)
    return changed


def draft_from_ai(data, by):
    """A draft from what the AI wrote (DRAFT_SCHEMA), cleaned and cut to the lengths, with a slug from its German
    title. The caller commits."""
    entry = new_draft(by)
    entry.category = data.get("category") if data.get("category") in CATEGORIES else "feature"
    entry.title_de, entry.title_en = _one_line(data.get("title_de"), 200), _one_line(data.get("title_en"), 200)
    entry.summary_de = _clean(data.get("summary_de"), 1000).strip()
    entry.summary_en = _clean(data.get("summary_en"), 1000).strip()
    entry.body_de = _clean(data.get("body_de"), 100_000).strip()
    entry.body_en = _clean(data.get("body_en"), 100_000).strip()
    db.session.flush()
    if entry.title_de:
        entry.slug = unique_slug(slugify(entry.title_de), entry.id)
    return entry
