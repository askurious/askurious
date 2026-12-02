"""What the public interface /api/v1 writes, with the scope "drafts:write" (app/api/drafts_page.py; api-konzept.md E9):
a survey file or interview guide read in as a new draft, the translations of a draft, a transcript or a recording of an
interview. Always through the same functions as the buttons of the pages (transfer.create, translations.save_texts,
interview_transcribe.take_upload, the upload of a recording), never starting or stopping fieldwork, deleting, the
consent or the people involved. No request here: the routes hand in what was sent."""
from app.lang import de_en


def read_in(raw, user, title=""):
    """New drafts from a survey file (JSON) or a ZIP of survey files, as "Befragung aus Datei" does: [(survey, notes)].
    `title`: another title, for a file with one survey. Raises transfer.Refused (nothing stays of a refused survey;
    the surveys of a ZIP before it stay, as on the page)."""
    from app import survey_files, transfer

    if not transfer.may(user):
        raise transfer.Refused(de_en("Ihr Konto darf keine Befragungen anlegen.", "Your account may not create surveys."))
    parts = survey_files.read(raw)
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
        made.append(transfer.create(data, user, title, fetch=part.fetch, budget=budget))
    return made


def is_draft(survey):
    from app.models import Survey

    return survey.status == Survey.DRAFT
