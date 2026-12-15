"""The elements whose files go with the page they stand on (multipart): the voice message (app/items/voice.py) and the
file upload (app/items/file_upload.py). Both keep what came with a page in memory until the page goes on; runtime.step
asks here once instead of each of them. Both are reached through the registry, so this module stays out of the
runtime's import cycle (tests/platform/test_import_cycles.py)."""
from app.items import get


def commit():
    """The page is left forward: write what came with it (before the answers referring to it are committed)."""
    get("voice").page.commit()
    get("file_upload").files.commit()


def discard(response):
    """The page does not go on (an error, a nudge, "Back", the language switch): drop what came with it."""
    get("voice").page.discard(response)
    get("file_upload").files.discard(response)


def records(uid):
    """Bytes a page of the survey behind the participant link `uid` may carry beyond the form: its recordings and its
    files."""
    return get("voice").page.records(uid) + get("file_upload").files.records(uid)


def voice_run(now=None):
    """The hourly sweep of the recordings no participation holds any more (voice.run)."""
    return get("voice").page.run(now)


def files_run(now=None):
    """The same for the files of participants (file_upload.run)."""
    return get("file_upload").files.run(now)
