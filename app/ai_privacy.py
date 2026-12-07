"""Minimise recognisable contact details before AI calls; this is not complete anonymisation."""
import re
import secrets
import string
from collections.abc import Callable
from typing import Any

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
                if item.type == "consent":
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
