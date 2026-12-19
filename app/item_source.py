"""Where the items of a scale come from (user test 2026-10-27, point 7: "Nichts ist schlimmer als sich später zu
fragen, wo die Items herkommen").

Likert matrices, semantic differentials and sliders have a field "Quelle der Items" beside their statements:
an APA reference, or a DOI that Askurious turns into one through doi.org (app/citations.py), or the tick
"selbst formuliert". Below it always a short comment: how the items were adapted ("gekürzt, übersetzt; Items 3, 4,
5 und 11 der Quelle"; user feedback 2026-12-07) or where own items come from ("aus einer Masterarbeit"; Ralf
2026-12-19). Without a typed source the comment stays in the editor: it is no source to cite, and the pre-launch check
still asks for one. Stored in the item's config as {"source": {"text": ..., "doi": ...,
"own": bool, "note": ...}}. A construct
from the toolbox brings its source (app/constructs.py) and needs nothing here. A scale without either gets a
warning in the pre-launch check (app/design.py), never an error, so that a pretest is not blocked.

The methods draft and the README of the data export name a typed source, with its note, next to the construct citations."""
import re
from collections.abc import Mapping
from typing import Any

SCALE_TYPES = ("likert", "semantic", "slider")
MAX_TEXT = 600
MAX_NOTE = 300


def applies(item: Any) -> bool:
    return item.type in SCALE_TYPES


def stored(item: Any) -> dict[str, Any]:
    raw = (item.config or {}).get("source")
    return raw if isinstance(raw, dict) else {}


def construct_citation(item: Any) -> str | None:
    from app import constructs

    info = constructs.info(item)
    return ((info or {}).get("citation") or "").strip() if info else None


def text(item: Any) -> str:
    """The source to cite: the construct's, else the one typed in, else "" (also for "selbst formuliert")."""
    if not applies(item):
        return ""
    cited = construct_citation(item)
    if cited:
        return cited
    return (stored(item).get("text") or "").strip()


def note(item: Any) -> str:
    """The comment to cite with the typed source ("gekürzt, übersetzt; …"); "" without a typed source or for a
    construct of the toolbox, which brings its own changes."""
    if not applies(item) or construct_citation(item) is not None:
        return ""
    src = stored(item)
    return (src.get("note") or "").strip() if (src.get("text") or "").strip() else ""


def own(item: Any) -> bool:
    return bool(stored(item).get("own"))


def missing(item: Any) -> bool:
    """True for a scale whose source nobody gave: not from the toolbox, no source, not ticked as self-written."""
    if not applies(item) or construct_citation(item) is not None:
        return False
    if not item.kind.collects_answer:
        return False
    return not (stored(item).get("text") or "").strip() and not own(item)


def _apa(meta: Mapping[str, Any], doi: str) -> str:
    """A reference in APA style from the record doi.org gave (app/citations.fetch)."""
    authors = meta.get("authors") or []

    def name(a: list[str]) -> str:
        family, given = (a + ["", ""])[:2]
        initials = " ".join(p[0] + "." for p in re.split(r"[\s-]+", given) if p)
        return f"{family}, {initials}".strip().rstrip(",")
    names = [name(a) for a in authors if a and a[0]]
    who = (", ".join(names[:-1]) + ", & " + names[-1]) if len(names) > 1 else (names[0] if names else "")
    year = f"({meta['year']})" if meta.get("year") else "(o. J.)"
    title = (meta.get("title") or "").strip().rstrip(".")
    journal = (meta.get("journal") or "").strip()
    vol = meta.get("volume") or ""
    issue = f"({meta['issue']})" if meta.get("issue") else ""
    pages = meta.get("pages") or ""
    tail = ", ".join(p for p in [journal, (vol + issue) if vol else "", pages] if p)
    parts = [p for p in [f"{who} {year}." if who else f"{year}.", f"{title}." if title else "", f"{tail}." if tail else "",
                         f"https://doi.org/{doi}"] if p]
    return " ".join(parts)


def from_form(item: Any, form: Any) -> None:
    """Store what the editor sent (fields item_source, item_source_note, item_source_own). A bare DOI is looked up
    once. The comment is kept with or without a source."""
    if not applies(item) or "item_source_shown" not in form:
        return
    from app import citations

    typed = " ".join((form.get("item_source") or "").split())[:MAX_TEXT]
    before = stored(item)
    entry = {"text": typed, "own": bool(form.get("item_source_own"))}
    doi = citations.doi_of(typed)
    if doi:
        if before.get("doi") == doi and before.get("text"):
            entry.update(text=before["text"], doi=doi)  # looked up already
        else:
            meta = citations.fetch(doi)
            entry.update(text=_apa(meta, doi) if meta.get("title") else f"https://doi.org/{doi}", doi=doi)
    else:
        found = re.search(r"10\.\d{4,9}/\S+", typed)
        if found:
            entry["doi"] = found.group(0).rstrip(".,;)")
    adapted = " ".join((form.get("item_source_note") or "").split())[:MAX_NOTE]
    if adapted:
        entry["note"] = adapted
    config = dict(item.config or {})
    if entry["text"] or entry["own"] or adapted:
        config["source"] = entry
    else:
        config.pop("source", None)
    item.config = config



def takeable(item: Any, lang: str | None) -> list[dict[str, Any]]:
    """The constructs whose items can be taken into the scale `item` (editor, "Items aus den Konstrukten übernehmen";
    user test 2026-10-27, point 8): [{"key", "name", "by", "same", "items": [statement texts]}], scales only."""
    from app import construct_families, constructs

    families = construct_families.all_()
    out: list[dict[str, Any]] = []
    for c in constructs.search():
        spec = c.spec or {}
        if spec.get("type") not in SCALE_TYPES or constructs.is_linked_key(c.key):
            continue
        texts = spec.get("texts") or {}
        words: Any  # the texts of one language
        words = texts.get(lang) or texts.get("de" if lang == "de-du" else "en") or texts.get("en") or next(iter(texts.values()), {})
        stexts = (words or {}).get("statements") or {}
        statements = [stexts.get(s["id"], "") for s in (spec.get("config") or {}).get("statements", []) if not s.get("check")]
        version = (families.get(c.key) or ("", ""))[1]  # "Kurzfassung BFI-10" beside the name (point 13)
        out.append({"key": c.key, "name": constructs.shown_text(c, "name") + (f" · {version}" if version else ""),
                    "by": f"{c.authors} ({c.year})" if c.authors and c.year else (c.authors or ""),
                    "same": spec.get("type") == item.type, "items": [t for t in statements if t]})
    return out
