"""Long lists (the admin pages): sorting by a column, a search field and pages, all done by the database.

A page reads only its own rows (LIMIT/OFFSET). What the address may ask for is checked here: the sort column
must be one of the listing's own, the direction "asc" or "desc"; the search words reach the query as bound
values. Several listings on one page keep apart by their prefix (`f_sort`, `f_dir`, `f_q`, `f_page`)."""
import re
import unicodedata
from urllib.parse import parse_qsl


from app.extensions import db

PER_PAGE = 25
ROW_SIZES = (10, 20, 50)  # lists of people and groups: 10 rows, switchable to 20 or 50 (Ralf 2026-10-16)
MAX_WORDS = 6
# kinds: Personen, app/kind_access.py; period and since: the period of the dashboard on "Befragungen" (app/admin/stats.py)
_STATE_KEY = re.compile(r"^(?:[a-z]{1,3}_(sort|dir|q|page|kinds|n|org|group|type|end|by|kind|mode|done|tr)|period|since)\Z")


def text_key(value):
    """How texts are compared: without case and accents ("Özdemir" next to "Oswald", found by "ozdemir").
    SQLite's own lower() and LIKE know ASCII only; registered there as q_key (extensions.sqlite_settings)."""
    if not isinstance(value, str):
        return value
    folded = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


def _fold_table():
    """PostgreSQL: every Latin letter (Latin-1, Extended-A/B, Extended Additional) that text_key turns into one
    other letter, upper case included, so translate() folds as text_key does, also where lower() leaves letters
    outside ASCII as they are (a database with the C collation). Without the extension unaccent, which needs
    rights on the database server that a hosting package does not always give. Was a hand-written list that
    missed ğ, ș and others: "dogan" found "Doğan" only on SQLite (code review 2026-10-03, PG-8)."""
    accented, plain = [], []
    for code in [*range(0xC0, 0x250), *range(0x1E00, 0x1F00)]:
        letter = chr(code)
        folded = text_key(letter) if letter.isalpha() else letter
        if len(folded) == 1 and folded != letter:
            accented.append(letter)
            plain.append(folded)
    return "".join(accented), "".join(plain)


_ACCENTED, _PLAIN = _fold_table()


def key(expr):
    """The SQL side of text_key: in SQLite the function itself (extensions.sqlite_settings), in PostgreSQL the
    same rules in SQL (lower case, accents and ß as text_key does, blanks collapsed)."""
    if db.engine.dialect.name == "sqlite":
        return db.func.q_key(expr)
    if db.engine.dialect.name == "postgresql":
        folded = db.func.replace(db.func.translate(db.func.lower(expr), _ACCENTED, _PLAIN), "ß", "ss")
        return db.func.btrim(db.func.regexp_replace(folded, r"\s+", " ", "g"))
    return db.func.lower(expr)


def by_text(expr):
    """Sort key of a text: empty ones last, in both directions."""
    return db.func.nullif(key(expr), "")


def back_args(value):
    """The state of the listings a form sent along (`back`, the query of the page it came from), for the
    redirect after a POST: only the keys of listings, nothing else."""
    return {k: v[:100] for k, v in parse_qsl(value or "", keep_blank_values=False) if _STATE_KEY.match(k)}


