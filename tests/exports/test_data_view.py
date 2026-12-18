"""What the page "Daten" reads off the survey (app/data_view.py), without a request."""
from types import SimpleNamespace as NS

from app import data_view


def _survey(*types):
    items = [NS(type=t, kind=NS(long_export=t in ("conjoint", "maxdiff"))) for t in types]
    return NS(blocks=[NS(items=items[:1]), NS(items=items[1:])], elements=lambda: items)


def test_elements_with_files_of_their_own():
    survey = _survey("single", "conjoint", "voice", "maxdiff")
    assert [i.type for i in data_view.model_items(survey)] == ["conjoint", "maxdiff"]
    assert [i.type for i in data_view.long_items(survey)] == ["conjoint", "maxdiff"]
    assert data_view.has_voice(survey) and not data_view.has_voice(_survey("single"))


def test_archives_offered_and_connected(app):
    with app.test_request_context():
        zen = {"zenodo": {"available": True, "connected": False}, "sandbox": {"available": True, "connected": True}}
        offered, linked = data_view.archives(zen)
        assert offered == ["sandbox", "zenodo"] and [t for t, _ in linked] == ["sandbox"]
        zen["sandbox"]["available"] = False
        assert data_view.archives(zen) == (["zenodo"], [])
