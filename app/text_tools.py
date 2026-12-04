"""Small helpers for texts that several modules share, free of the web and the database (computing core,
tests/platform/test_layers.py)."""
from collections.abc import Iterator
from typing import Any

# German umlauts and ß spelled out, for names, keys and file names (a later .lower() gives the same for Ä and ä)
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "ae", "Ö": "oe", "Ü": "ue"})


def strings(value: Any) -> Iterator[str]:
    """Every string inside a nested value of dicts and lists (the texts of an element, a design), in order."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)
