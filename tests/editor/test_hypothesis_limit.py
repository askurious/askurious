"""At most study_plan.MAX_HYPOTHESES hypotheses per research plan (Ralf 2026-12-17: 100 instead of 20): the form of the
plan takes that many in one save (more fields than Flask's 1000), and what lies beyond is not cut off silently but
named, on the page, on saving and when a survey file is read in."""
from werkzeug.datastructures import MultiDict

from app import study_plan
from app.extensions import db
from app.models import Survey
from tests.exports.test_transfer import _file, _upload

MOST = study_plan.MAX_HYPOTHESES


def _rows(n):
    """The form of the plan with n hypotheses, every column as the page sends it."""
    texts = [f"Hypothese {k}" for k in range(1, n + 1)]
    data = MultiDict({"research_question": "", "design": "", "sample_target": "", "recruitment": "", "sample_note": "",
                      "rules": ""})
    for name, value in (("h_id", ""), ("h_kind", "correlation"), ("h_dir", ""), ("h_iv", ""), ("h_dv", ""),
                        ("h_analysis", ""), ("h_effect", ""), ("h_basis", ""), ("h_basis_note", ""), ("h_power", ""),
                        ("h_mv", ""), ("h_wv", "")):
        data.setlist(name, [value] * n)
    data.setlist("h_text", texts)
    return data


def test_the_limit_is_a_hundred():
    assert MOST == 100


def test_a_hundred_hypotheses_are_saved_in_one_form(app, client, survey):
    # sent as the page's autosave sends it (FormData: multipart), where Flask stops at 1000 fields by default
    r = client.post("/surveys/1/researchdesign", data=_rows(MOST), content_type="multipart/form-data",
                    follow_redirects=True)
    assert r.status_code == 200
    page = r.data.decode()
    assert "weitere wurden nicht gespeichert" not in page
    with app.app_context():
        assert len(study_plan.plan_of(db.session.get(Survey, 1))["hypotheses"]) == MOST


def test_more_are_named_not_cut_off_silently(app, client, survey):
    r = client.post("/surveys/1/researchdesign", data=_rows(MOST + 3), content_type="multipart/form-data",
                    follow_redirects=True)
    assert r.status_code == 200
    assert f"Höchstens {MOST} Hypothesen je Studienplan: 3 weitere wurden nicht gespeichert." in r.data.decode()
    with app.app_context():
        hs = study_plan.plan_of(db.session.get(Survey, 1))["hypotheses"]
        assert len(hs) == MOST and hs[-1]["text"] == f"Hypothese {MOST}"


def test_the_page_adds_no_row_beyond_the_limit(client, survey):
    page = client.get("/surveys/1/researchdesign").data.decode()
    assert f'data-row-max="{MOST}"' in page and f"Höchstens {MOST} Hypothesen je Studienplan." in page


def test_a_file_with_more_says_so(app, client, survey):
    data = _file(client)
    data["survey"]["title"] = "Viele Hypothesen"
    data["survey"]["study_plan"] = {"hypotheses": [{"text": f"H {k}"} for k in range(MOST + 2)] + [{"text": ""}]}
    page = _upload(client, data)
    assert "ist als Entwurf angelegt" in page
    assert f"Höchstens {MOST} Hypothesen je Studienplan: 2 weitere aus der Datei wurden nicht übernommen." in page
    with app.app_context():
        new = db.session.scalar(db.select(Survey).where(Survey.title == "Viele Hypothesen"))
        assert len(new.study_plan["hypotheses"]) == MOST


def test_empty_hypotheses_of_a_file_take_no_place():
    raw = {"hypotheses": [{"text": ""}] * 5 + [{"text": f"H {k}"} for k in range(MOST)]}
    assert len(study_plan.given_hypotheses(raw)) == MOST
    assert len(study_plan.clean(raw)["hypotheses"]) == MOST and study_plan.dropped_hypotheses(MOST) == 0
