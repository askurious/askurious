"""The questionnaire files of other programs that "Aus Datei einlesen" reads, told apart by their content.

`detect` names the format of a file (None: not one of them), `translate` turns it into survey files of Askurious
(app/transfer.py), each with the list of what had to be adapted and the comments for the editor. The translators
never load anything a file points to (images, style sheets, entities).
"""
from collections.abc import Callable, Collection

from app.survey_import import limesurvey, qualtrics, soscisurvey
from app.survey_import.builder import Translated

HEAD = 4096  # bytes at the start of a file that tell its format
FORMATS: dict[str, tuple[Callable[[bytes], bool], Callable[[bytes, Collection[str]], list[Translated]]]] = {
    limesurvey.SOURCE: (limesurvey.detect, limesurvey.translate),
    qualtrics.SOURCE: (qualtrics.detect, qualtrics.translate),
    soscisurvey.SOURCE: (soscisurvey.detect, soscisurvey.translate),
}
ENDINGS = (".lss", ".qsf", ".xml")
NAMES = tuple(FORMATS)


def detect(raw: bytes) -> str | None:
    head = raw[:HEAD]
    if raw[:2] == b"PK":
        return None
    return next((name for name, (sniff, _) in FORMATS.items() if sniff(head)), None)


def translate(raw: bytes, known: Collection[str]) -> list[Translated]:
    """The surveys of the file; raises builder.Unreadable or safe_xml.Unsafe with a message for the person."""
    name = detect(raw)
    if name is None:
        return []
    return FORMATS[name][1](raw, known)
