"""What the public interface /api/v1 writes (app/api/drafts_page.py; api-konzept.md E9; the scopes in its routes):
a survey file or interview guide read in as a new draft, the translations of a draft, a transcript or a recording of an
interview. Always through the same functions as the buttons of the pages (transfer.create, translations.save_texts,
interview_transcribe.take_upload, the upload of a recording), never starting or stopping fieldwork, deleting, the
consent or the people involved. No request here: the routes hand in what was sent."""
from app import limits
from app.lang import de_en


def read_in(raw, user, title=""):
    """New drafts from a survey file (JSON), a ZIP of survey files or a questionnaire of another program (.lss, .qsf,
    SoSci Survey XML), as "Befragung aus Datei" does: [(survey, notes)].
    `title`: another title, for a file with one survey. Raises transfer.Refused (nothing stays of a refused survey;
    the surveys of a ZIP before it stay, as on the page)."""
    from app import survey_files, transfer

    if not transfer.may(user):
        raise transfer.Refused(de_en("Ihr Konto darf keine Befragungen anlegen.", "Your account may not create surveys."))
    parts = survey_files.read(raw)
    if len(parts) > limits.agent_cost_left("survey", user.id):
        # the same daily number of new surveys as create_survey and duplicate_survey (AGENT_SURVEY_LIMIT, per
        # person; security check 2026-12-13): a ZIP counts each survey in it
        raise transfer.Refused(de_en("Über die Schnittstelle sind heute nicht mehr so viele neue Befragungen möglich "
                                     "(noch {n}).", "Not that many new surveys are possible through the interface "
                                     "today ({n} left).", n=limits.agent_cost_left("survey", user.id)))
    if title and len(parts) > 1:
        raise transfer.Refused(de_en("Ein eigener Titel geht nur bei einer Datei mit einer Befragung.",
                                     "A title of your own works only for a file with one survey."))
    made, budget = [], transfer.Budget()
    for part in parts:
        data = part.load()
        wanted = transfer.title_of(data, title)
        if transfer.twin_of(user, wanted) is not None:
            raise transfer.Refused(de_en("Eine Ihrer Befragungen heißt schon „{t}“; bitte mit ?title= einen anderen Titel "
                                         "angeben.", "One of your surveys is already called “{t}”; please give another "
                                         "title with ?title=.", t=wanted))
        made.append(transfer.create(data, user, title, fetch=part.fetch, budget=budget, origin=part.origin))
        limits.allow_agent_cost("survey", user.id)  # counted once it exists
    return made


class Refused(Exception):
    """A request the interface does not carry out: (status, text)."""

    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def write_translations(survey, lang, entries, user):
    """Store translations of a draft as the field of the translation page does (translations.save_texts), for
    /api/v1 and the MCP tool set_translation: [{"unit", "path", "state": "ok" | "missing" | "refused", "detail"?}].
    Raises Refused (409 not a draft, 404 no such language). Part of the caller's transaction."""
    from app import translations

    if not is_draft(survey):
        raise Refused(409, de_en("Übersetzungen schreibt die Schnittstelle nur in Entwürfe.",
                                 "The interface writes translations into drafts only."))
    if lang == survey.default_language or lang not in (survey.languages or []):
        raise Refused(404, de_en("Diese Befragung hat keine Übersetzung in „{l}“.",
                                 "This survey has no translation into “{l}”.", l=lang))
    results = translations.save_texts(survey, lang, entries, user)
    return [{"unit": k, "path": p, "state": s if s in ("ok", "missing") else "refused",
             **({"detail": s} if s not in ("ok", "missing") else {})} for k, p, s in results]


def is_draft(survey):
    from app.models import Survey

    return survey.status == Survey.DRAFT
