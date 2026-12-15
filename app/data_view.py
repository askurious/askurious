"""What the page "Daten" (surveys/data.html) reads off the survey before it draws: which elements bring files of
their own and where an archive can go. Plain values for the template, no request."""
from app.lang import de_en

# element types with a stored model per person (HB, latent class): app/export.py hb_module, app/segments.py TYPES
MODEL_TYPES = ("conjoint", "acbc", "maxdiff", "paired", "cva")


def _items(survey):
    return [item for block in survey.blocks for item in block.items]


def model_items(survey):
    """The elements whose estimates per person follow their question in the data file."""
    return [item for item in _items(survey) if item.type in MODEL_TYPES]


def long_items(survey):
    """The elements with a long file of their own (one row per task or answer)."""
    return [item for item in _items(survey) if item.kind.long_export]


def has_voice(survey):
    return any(item.type == "voice" for item in _items(survey))


def has_files(survey):
    """Whether the survey has an element "Datei hochladen" (app/items/file_upload.py)."""
    return any(item.type == "file_upload" for item in _items(survey))


def archives(zen):
    """(offered, linked) of the archive targets in `zen` ({target: state}): the names this server offers, and
    (target, label) of those the survey's owner has connected."""
    offered = [name for name, state in sorted(zen.items()) if state["available"]]
    connected = {name for name in offered if zen[name]["connected"]}
    labels = (("zenodo", "Zenodo"), ("sandbox", de_en("Zenodo-Sandbox (Test)", "Zenodo sandbox (test)")))
    return offered, [(name, label) for name, label in labels if name in connected]
