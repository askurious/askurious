"""The languages of another program's file as the survey languages of Askurious (app/surveys/base.py, LANGUAGE_NAMES).

LimeSurvey writes "de", "de-informal", "en", "pt-BR"; Qualtrics "DE", "EN-GB", "ZH-S"; SoSci Survey three letters
("ger", "eng"). A language this installation has no texts for is named in the preview and left out.
"""
from collections.abc import Collection, Iterable

from app.lang import de_en

ALIASES = {"de-informal": "de-du", "de-du": "de-du", "deu": "de", "ger": "de", "eng": "en", "spa": "es", "fre": "fr",
           "fra": "fr", "ita": "it", "dut": "nl", "nld": "nl", "por": "pt", "pol": "pl", "tur": "tr", "rus": "ru", "ukr": "uk",
           "chi": "zh-Hans", "zho": "zh-Hans", "zh-s": "zh-Hans", "zh-hans": "zh-Hans", "zh-cn": "zh-Hans", "zh": "zh-Hans",
           "ara": "ar", "es-es": "es", "pt-br": "pt", "en-gb": "en", "en-us": "en"}
# the survey languages of Askurious (the keys of LANGUAGE_NAMES; tests/exports/test_survey_import.py keeps them equal)
KNOWN = ("de", "de-du", "en", "es", "fr", "it", "nl", "pt", "pl", "tr", "ru", "uk", "zh-Hans", "ar")


def one(code: str, known: Collection[str]) -> str | None:
    """The language of Askurious for `code`, or None."""
    wanted = (code or "").strip().replace("_", "-")
    lowered = wanted.lower()
    if lowered in ALIASES and ALIASES[lowered] in known:
        return ALIASES[lowered]
    if wanted in known:
        return wanted
    if lowered in known:
        return lowered
    base = lowered.split("-", 1)[0]
    if base in ALIASES and ALIASES[base] in known:
        return ALIASES[base]
    return base if base in known else None


def mapping(codes: Iterable[str], known: Collection[str], notes: list[str]) -> dict[str, str]:
    """{code of the file: language here} in the order of the file, the first that maps to a language once; the
    others are named in `notes`. A file without any known language keeps its first one as German."""
    out: dict[str, str] = {}
    dropped = []
    for code in [c for c in dict.fromkeys(codes) if c]:
        lang = one(code, known)
        if lang is not None and lang not in out.values():
            out[code] = lang
        else:
            dropped.append(code)
    if not out and dropped:
        first = dropped.pop(0)
        out[first] = "de" if "de" in known else next(iter(known), "de")
        notes.append(de_en("Die Texte der Sprache „{code}“ stehen unter {lang}; bitte die Sprachen prüfen.",
                           "The texts of the language “{code}” stand under {lang}; please check the languages.",
                           code=first[:20], lang=out[first]))
    for code in dropped:
        notes.append(de_en("Die Sprache „{code}“ gibt es hier nicht; ihre Texte wurden nicht übernommen.",
                           "The language “{code}” does not exist here; its texts were not carried over.", code=code[:20]))
    return out
