"""Minimise recognisable contact details before AI calls; this is not complete anonymisation."""
import html
import re
import secrets
import string
from collections.abc import Callable, Iterable
from typing import Any
from xml.sax.saxutils import escape

EMAIL = re.compile(r"(?<![\w@])[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
URL = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)
PHONE = re.compile(r"(?<!\w)(?:\+|00)?\d(?:[\d ()/.-]{5,}\d)(?!\w)")
# an IBAN: two letters, two check digits, then 11 to 30 letters and digits, written together or in groups of four
IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?(?![A-Za-z0-9])", re.I)


def contact_details(text: str, replace: Callable[[str, str], str]) -> str:
    text = URL.sub(lambda m: replace(m.group(), "URL"), text)
    text = IBAN.sub(lambda m: replace(m.group(), "IBAN") if sum(c.isdigit() for c in m.group()) >= 8 else m.group(), text)
    text = EMAIL.sub(lambda m: replace(m.group(), "EMAIL"), text)
    return PHONE.sub(lambda m: replace(m.group(), "PHONE") if 7 <= sum(c.isdigit() for c in m.group()) <= 15
                     else m.group(), text)


def redact(text: Any) -> str:
    return contact_details(text if isinstance(text, str) else "", lambda value, kind: f"[{kind}]")


# --- data about persons for an AI agent (Ralf 2026-12-12: "MCP kann alles wie REST; Angaben über Personen nur mit dem
# Haken, Hinweis an Teilnehmende und Schwärzung"; app/api/tools_page.py) ----------------------------------------------
# The tool masks the texts of the data set (export.AI_MASK), transcripts, codings and their files with these. Not
# anonymisation: a name nobody listed stays.

NAME = "[NAME]"
# a number, a date or a time of a data set: never a contact detail to mask (a phone number typed as an answer is not
# one of these and is masked)
NUMBER = re.compile(r"\s*(?:[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?"
                    r"|\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?"
                    r"|\d{1,2}[./]\d{1,2}[./]\d{2,4}(?: \d{1,2}:\d{2}(?::\d{2})?)?|\d{1,2}:\d{2}(?::\d{2})?)?\s*")


def mask_text(text: Any, terms: Iterable[str] = (), keep_length: bool = False) -> str:
    """`text` with e-mail and web addresses, phone numbers and IBANs replaced and the names `terms` (whole words,
    whatever their case, the longest first) as [NAME]. keep_length: each replaced part as as many "*", so that the
    places of coded passages in a file stay right (REFI-QDA)."""
    text = text if isinstance(text, str) else ""
    text = contact_details(text, (lambda value, kind: "*" * len(value)) if keep_length else
                           (lambda value, kind: f"[{kind}]"))
    for term in sorted({t for t in terms if t and len(t) >= 2}, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(term) + r"(?!\w)",
                      (lambda m: "*" * len(m.group())) if keep_length else NAME, text, flags=re.IGNORECASE)
    return text


def mask_cell(value: Any, terms: Iterable[str] = ()) -> Any:
    """A value of a data set as it goes to an AI agent: a text masked, a number or a date as it is."""
    if not isinstance(value, str) or NUMBER.fullmatch(value):
        return value
    return mask_text(value, terms)


def mask_values(found: Any, terms: Iterable[str] = ()) -> Any:
    """Every text in a structure of JSON (dicts, lists) masked; numbers and keys stay."""
    if isinstance(found, dict):
        return {k: mask_values(v, terms) for k, v in found.items()}
    if isinstance(found, list):
        return [mask_values(v, terms) for v in found]
    return mask_cell(found, terms)


XML_TEXT = re.compile(r">([^<]+)<")
XML_ATTR = re.compile(r'(\s)([\w:]+)="([^"]*)"')
KEPT_ATTRS = re.compile(r"(?i).*(guid|position|id|date|time|version|type|color|href|xmlns.*)$")


def mask_xml_text(raw: str, terms: Iterable[str] = (), keep_length: bool = False, attribute: bool = False) -> str:
    """A piece of XML text (between tags, or the value of an attribute) masked as the text it stands for: entities
    (&amp; for "&", &#39; ...) read first, so that "Müller & Söhne" is found as written (security check 2026-12-13),
    then written as XML again. Left as it was when nothing in it is masked."""
    plain = html.unescape(raw)
    masked = mask_text(plain, terms, keep_length)
    if masked == plain:
        return raw
    return escape(masked, {'"': "&quot;"} if attribute else {})


def mask_xml(data: bytes, terms: Iterable[str] = (), keep_length: bool = False) -> bytes:
    """An XML file (REFI-QDA) with its texts and its readable attributes masked; ids, places and dates stay."""
    terms = tuple(terms)
    text = data.decode("utf-8")
    text = XML_TEXT.sub(lambda m: ">" + mask_xml_text(m.group(1), terms, keep_length) + "<", text)
    text = XML_ATTR.sub(lambda m: m.group(0) if KEPT_ATTRS.fullmatch(m.group(2)) else
                        f'{m.group(1)}{m.group(2)}="{mask_xml_text(m.group(3), terms, keep_length, True)}"', text)
    return text.encode("utf-8")


class TranslationMask:
    """Reversible, call-specific placeholders. The mapping never leaves the server."""
    def __init__(self, survey: Any) -> None:
        from app.items import get

        self.values: dict[str, str] = {}
        # letters only: a hex prefix such as "ef91f0f5c1fae292" looks like an IBAN to contact_details and was masked
        # again, so the answer kept the placeholders (seen as a rare failure of the translation privacy test)
        self.prefix = "__ASKURI_" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(16)) + "_"
        self.people: set[str] = set()
        for member in getattr(survey, "members", []):
            self.people.update(value for value in (member.display_name, member.affiliation) if value)
            if member.user:
                self.people.update(value for value in (member.user.name, member.user.affiliation) if value)
        for block in survey.blocks:
            for item in block.items:
                if item.kind.gives_consent:
                    _, real = get(item.type).masked_facts(item, survey.default_language)
                    self.people.update(value for value in real.values() if value)

        from html import escape

        self.people.update(escape(value, quote=True) for value in list(self.people))

    def _keep(self, value: str, kind: str = "PERSON") -> str:
        for token, known in self.values.items():
            if known == value:
                return token
        token = f"{self.prefix}{len(self.values)}__"
        self.values[token] = value
        return token

    def mask(self, text: str) -> str:
        # Longest first: replacing a person's short name must not expose the rest of their affiliation.
        for value in sorted(self.people, key=len, reverse=True):
            text = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", lambda m: self._keep(m.group()), text)
        return contact_details(text, self._keep)

    def restore(self, text: str, source: str) -> str | None:
        expected = {token for token in self.values if token in source}
        found = set(re.findall(re.escape(self.prefix) + r"\d+__", text))
        if expected != found or any(text.count(token) != source.count(token) for token in expected):
            return None
        for token in expected:
            text = text.replace(token, self.values[token])
        return text
