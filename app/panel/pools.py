"""Templates for participant pools and recruiting platforms (2026-12-11, E1): what the panel form of "Datenerhebung"
fills in for a provider when "Vorlage übernehmen …" is chosen. Data only, without pages: the page reads them as JSON
(page_data) and field.js fills the fields of the form; nothing is stored until the form saves itself as after any
other change, so the step can be undone like every setting and every value stays free to change.

The names of the providers are needed to pick one; they are no recommendation. What a provider asks for:

- Prolific hands its participant, study and session IDs in the link (PROLIFIC_PID, STUDY_ID, SESSION_ID) and takes
  participants back at https://app.prolific.com/submissions/complete?cc=<code>, with a code of its own per
  completion path (Prolific researcher help, "Custom completion codes", checked 2026-12-11). The code comes from
  the study's set-up page at Prolific; the template asks for it and leaves the link out while it is missing.
- SurveyCircle, SurveySwap and Clickworker ask for a completion code that participants copy at the end (SurveySwap
  also takes a completion link).
"""
from app.lang import de_en

PROLIFIC_COMPLETE = "https://app.prolific.com/submissions/complete?cc="


def _prolific():
    return {
        "key": "prolific", "name": "Prolific",
        "params": [{"name": "PROLIFIC_PID", "mode": "once", "required": True},
                   {"name": "STUDY_ID", "mode": "store", "required": False},
                   {"name": "SESSION_ID", "mode": "store", "required": False}],
        # the code of each completion path goes behind "cc=" (fields "code_<outcome>" of the dialog)
        "links": {"completed": PROLIFIC_COMPLETE, "screenout": PROLIFIC_COMPLETE},
        "code": False,
        "note": de_en("Übernimmt die Kennungen PROLIFIC_PID (gespeichert, jeder Wert nur einmal), STUDY_ID und "
                      "SESSION_ID und den Abschlusslink zu Prolific. Den Code dahinter nennt Prolific beim Anlegen der "
                      "Studie unter „Completion paths“; für Screen-outs gibt es dort einen eigenen Code.",
                      "Takes over the IDs PROLIFIC_PID (stored, each value only once), STUDY_ID and SESSION_ID and "
                      "the completion link to Prolific. Prolific names the code behind it when the study is set up, "
                      "under “Completion paths”; screen-outs have a code of their own there."),
    }


def _code_only(key, name, note_de, note_en, link=False):
    return {"key": key, "name": name, "params": [], "links": {}, "code": True, "link": link,
            "note": de_en(note_de, note_en)}


def templates():
    """The templates in the order the dialog offers them, with their texts in the language of the page."""
    return [
        _prolific(),
        _code_only("surveycircle", "SurveyCircle",
                   "Setzt den Abschlusscode, den SurveyCircle für Ihre Studie nennt. Teilnehmende sehen ihn nach dem "
                   "Abschluss auf der Endseite und tragen ihn bei SurveyCircle ein.",
                   "Sets the completion code SurveyCircle names for your study. Participants see it on the end page "
                   "after completing and enter it at SurveyCircle."),
        _code_only("surveyswap", "SurveySwap",
                   "Setzt den Abschlusscode, den SurveySwap für Ihre Befragung nennt; nennt SurveySwap stattdessen "
                   "einen Abschlusslink, tragen Sie ihn unten ein.",
                   "Sets the completion code SurveySwap names for your survey; if SurveySwap names a completion "
                   "link instead, enter it below.", link=True),
        _code_only("clickworker", "Clickworker",
                   "Setzt den Abschlusscode, den Sie im Auftrag bei Clickworker angeben. Teilnehmende tragen ihn "
                   "dort ein, um bezahlt zu werden.",
                   "Sets the completion code you give in the job at Clickworker. Participants enter it there to be "
                   "paid."),
    ]


def page_data():
    """What field.js needs to fill the form: the templates and the words of its question before replacing."""
    return {"templates": templates(),
            "texts": {"replace": de_en("Vorhandene Einträge ersetzen?", "Replace existing entries?"),
                      "replace_note": de_en("Die Vorlage würde ersetzen: {fields}", "The template would replace: {fields}"),
                      "ok": de_en("Ersetzen", "Replace"),
                      "code": de_en("Abschlusscode", "Completion code"),
                      "link": de_en("Abschlusslink „{o}“", "Completion link “{o}”"),
                      "param": de_en("Umgang mit Parameter {name}", "Handling of parameter {name}"),
                      "done": de_en("Vorlage „{name}“ übernommen. Bitte prüfen; alles bleibt änderbar.",
                                    "Template “{name}” applied. Please check; everything stays editable.")}}
