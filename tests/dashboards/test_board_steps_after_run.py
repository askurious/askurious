"""The links of a dashboard show their state in steps also once the survey ran and is a draft again for changes
(security review 2026-12-06): the links stay open then, and the state without steps would show each participation
since the last step."""
from types import SimpleNamespace

from app.boards import compute
from app.models import Survey


def _board(status, opened):
    survey = Survey(status=status, opened_at=opened, status_log=[])
    return SimpleNamespace(survey=survey)


def test_a_draft_that_ran_keeps_its_steps(monkeypatch):
    from datetime import datetime

    monkeypatch.setattr(compute, "tiles_of", lambda board: [{"key": "item:1"}])
    assert compute.stepped(_board(Survey.RUNNING, datetime(2026, 1, 1)))
    assert compute.stepped(_board(Survey.DRAFT, datetime(2026, 1, 1)))        # ran, a draft again
    assert not compute.stepped(_board(Survey.DRAFT, None))                    # never ran: nothing to protect
    assert not compute.stepped(_board(Survey.RUNNING, datetime(2026, 1, 1)), only=("p", "v"))
