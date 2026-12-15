"""The elements whose files go with the page they stand on (multipart): the voice message (app/items/voice.py) and the
file upload (app/items/file_upload.py). Both keep what came with a page in memory until the page goes on; runtime.step
asks here once instead of each of them."""
from app import links
from app.items import file_upload, voice


def commit():
    """The page is left forward: write what came with it (before the answers referring to it are committed)."""
    voice.commit()
    file_upload.commit()


def discard(response):
    """The page does not go on (an error, a nudge, "Back", the language switch): drop what came with it."""
    voice.discard(response)
    file_upload.discard(response)


def records(uid):
    """Bytes a page of the survey behind the participant link `uid` may carry beyond the form: its recordings
    (voice.records) and its files (file_upload.records)."""
    survey = links.resolve(uid) if uid else None
    return voice.records(uid) + file_upload.records(survey)
