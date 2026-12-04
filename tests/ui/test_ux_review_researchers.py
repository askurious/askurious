"""UX review 2026-12, package C (researchers): settings that save in place, one ↶ ↷ for a page with an embedded editor,
↶ ↷ on the interviews, the folds of the live and guide settings, the scan progress and the flow dragged by pointer."""
from pathlib import Path

from app.extensions import db
from app.models import Survey, SurveyMember, User
from tests.conftest import add

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"


def _reader(app):
    other = app.test_client()
    other.get("/auth/dev-login?orcid=0000-0000-0000-002X&name=Gast")
    other.post("/terms/", data={"accept": "1"})
    with app.app_context():
        guest = db.session.scalar(db.select(User).filter_by(orcid="0000-0000-0000-002X"))
        db.session.add(SurveyMember(survey_id=1, user_id=guest.id, role="viewer"))
        db.session.commit()
    return other


def test_e3_a_tick_of_a_block_saves_in_place(app, client, survey):
    r = client.post("/surveys/1/editor/blocks/2", data={"title": "Block", "randomize_items": "1", "changed": "randomize_items",
                                                        "autosave": "1"})
    assert r.status_code == 200 and r.json["status"] == "saved" and r.json["undo"]
    with app.app_context():
        assert db.session.get(Survey, 1).blocks[1].randomize_items
    # without the page's script: as before, back to the editor
    assert client.post("/surveys/1/editor/blocks/2", data={"title": "Block", "changed": "randomize_items"}).status_code == 302
    script = (STATIC / "questionnaire.js").read_text(encoding="utf-8")
    assert 'box.addEventListener("change", function () { saveInPlace(box); });' in script


def test_e4_the_standard_of_the_scales_saves_by_itself_and_is_locked_for_readers(app, client, survey):
    page = client.get("/surveys/1").data.decode()
    form = page.split('id="skalen-standard"')[1].split("</form>")[0]
    assert "data-autosave-form" in form and "Standard festlegen" not in form and "Festlegen und auf alle Skalen anwenden" in form
    r = client.post("/surveys/1/editor/scale-default", data={"sd_points": "7", "sd_anchors": "agree", "autosave": "1"})
    assert r.json["status"] == "saved"
    reader = _reader(app)
    form = reader.get("/surveys/1").data.decode().split('id="skalen-standard"')[1].split("</form>")[0]
    assert '<fieldset class="bare" disabled>' in form
    r = reader.post("/surveys/1/editor/scale-default", data={"sd_points": "5", "autosave": "1"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard/")   # refused like every editor page


def test_e8_an_embedded_editor_has_no_arrows_of_its_own(app, client, survey):
    add(client, "single_choice")
    inner = client.get("/surveys/1/editor/items/2?embed=1").data.decode()
    assert "data-undo" not in inner
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'tell({ type: "frame-save"' in script and 'e.data.type === "frame-arrows"' in script


def test_e9_the_interviews_have_the_arrows(app, client):
    from tests.interview.test_interview import make

    code, _sid = make(app, client)
    assert "data-undo" in client.get(f"/guide/{code}/interviews").data.decode()


def test_e11_cross_reference_and_folds(app, client, survey):
    from tests.interview.test_interview import make

    data = client.get("/surveys/1/data").data.decode()
    assert "(Reiter „Ergebnisse“)" in data and "(Reiter „Datenerhebung“)" not in data
    code, _sid = make(app, client)
    assert "data-fold-all" in client.get(f"/guide/{code}/settings").data.decode()


def test_e12_scans_report_their_reading(app, client, survey):
    r = client.get("/surveys/1/paper/uploads")
    assert r.status_code == 200 and r.json == {"uploads": [], "active": False} and r.headers["Cache-Control"] == "no-store"
    script = (STATIC / "field.js").read_text(encoding="utf-8")
    assert "[data-paper-progress]" in script


def test_e24_flow_nodes_are_dragged_by_pointer(app, client, survey):
    page = client.get("/surveys/1/flow/").data.decode()
    assert "data-drag" in page and 'draggable="true"' not in page
    script = (STATIC / "flow.js").read_text(encoding="utf-8")
    assert "dragstart" not in script and script.count("pointerDrag({") == 2
