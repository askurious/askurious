"""How an element goes on paper, said by its type (ItemType.paper; design pattern review 2026-12-18, E2).

The Word questionnaire, the paper PDF and the survey material ask the type instead of keeping lists of type names of
their own, so a new type is one module in app/items and the three documents follow.
"""
from app import paper_pdf
from app.items import REGISTRY

FORMS = {None, "answer", "task", "shown", "live", "online"}


def test_every_type_has_a_known_paper_form():
    assert {key: kind.paper for key, kind in REGISTRY.items() if kind.paper not in FORMS} == {}


def test_what_is_answered_on_paper_has_a_drawing_in_the_pdf():
    answered = {key for key, kind in REGISTRY.items() if kind.paper == "answer"}
    assert answered - set(paper_pdf.RENDER) == set()


def test_every_choice_task_has_its_pages_in_the_pdf():
    tasks = {key for key, kind in REGISTRY.items() if kind.paper == "task"}
    assert tasks == set(paper_pdf.TASK_PAGES)


def test_marked_areas_go_on_paper_a_free_mark_does_not(monkeypatch):
    kind = REGISTRY["image_mark"]
    monkeypatch.setattr(kind, "on_areas", lambda item: True)
    assert kind.on_paper(object()) == "answer"
    monkeypatch.setattr(kind, "on_areas", lambda item: False)
    assert kind.on_paper(object()) is None
