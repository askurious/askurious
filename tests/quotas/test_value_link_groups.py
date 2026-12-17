"""Links per person in groups with a target (anwerbe-links-gruppensoll-konzept.md, Ralf 2026-12-07, E1-E13):
groups made from "Name;Gruppe" lines and in a dialog, the target per person and per group, the table's sums, the
stop of a full group as a quota on the URL parameter, the status link of a person, the CSV and the period
"Kennungen und Kontaktangaben"."""
from datetime import timedelta

from app import duplicate, flow, quotas, retention, transfer
from app.extensions import db
from app.models import Response, Survey, User, utcnow
from app.panel import entry as panel
from app.panel import link_groups
from tests.conftest import CONSENT_OK
from tests.participation.test_participate import build


def _survey():
    return db.session.get(Survey, 1)


def _values(app, name="w"):
    with app.app_context():
        return next(p for p in panel.config(_survey())["params"] if p["name"] == name)["allowed"]


def _groups(app, name="w"):
    with app.app_context():
        return link_groups.groups_of(_survey(), name)


def _three_in_two_groups(client):
    client.post("/surveys/1/value-links", data={"param": "w", "names": "Lena\tTeam Mensa\nJonas; Team Mensa\nAna;Team Bib\nOtto"})


def _complete(app, value, n=1):
    with app.app_context():
        now = utcnow()
        for _ in range(n):
            db.session.add(Response(survey_id=1, source="real", is_preview=False, status=Response.COMPLETED,
                                    params={"w": value}, started_at=now - timedelta(minutes=5), completed_at=now))
        db.session.commit()


def test_lines_with_a_group_make_the_groups(app, client, survey):
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    groups = _groups(app)
    assert [(g["name"], g["values"]) for g in groups] == [("Team Mensa", [lena, jonas]), ("Team Bib", [ana])]
    with app.app_context():
        assert panel.value_labels(_survey())["w"] == {lena: "Lena", jonas: "Jonas", ana: "Ana", otto: "Otto"}
    # a second run with a known group in other letters joins it; a new group is made
    client.post("/surveys/1/value-links", data={"param": "w", "names": "Mia;team mensa\nTim;Team Rad"})
    names = [(g["name"], len(g["values"])) for g in _groups(app)]
    assert names == [("Team Mensa", 3), ("Team Bib", 1), ("Team Rad", 1)]


def test_the_dialog_of_a_group_moves_people_and_deleting_has_undo(app, client, survey):
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    mensa, bib = _groups(app)
    # Ana moves into Team Mensa and Otto with her; Team Bib keeps nobody
    client.post("/surveys/1/value-links/group", data={"param": "w", "code": mensa["code"], "name": "Team Mensa",
                                                     "member": [lena, jonas, ana, otto], "target": "25"})
    mensa, bib = _groups(app)
    assert mensa["values"] == [lena, jonas, ana, otto] and mensa["target"] == 25 and bib["values"] == []
    r = client.post("/surveys/1/value-links/group", data={"param": "w", "code": "", "name": "team bib", "member": [ana]},
                    follow_redirects=True)
    assert "gibt es schon" in r.data.decode()
    client.post("/surveys/1/value-links/group", data={"param": "w", "code": "", "name": "Team Neu", "member": [otto]})
    assert [g["name"] for g in _groups(app)] == ["Team Mensa", "Team Bib", "Team Neu"]
    assert otto not in _groups(app)[0]["values"]
    r = client.post("/surveys/1/value-links/group/delete", data={"param": "w", "code": bib["code"]}, follow_redirects=True)
    assert "Rückgängig" in r.data.decode() and [g["name"] for g in _groups(app)] == ["Team Mensa", "Team Neu"]
    assert _values(app) == [lena, jonas, ana, otto]          # the links stay
    # removing a link takes it out of its group too
    client.post("/surveys/1/value-links/remove", data={"remove": f"w:{lena}"})
    assert lena not in _groups(app)[0]["values"]


def test_targets_and_the_table(app, client, survey, monkeypatch):
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    r = client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "2", "autosave": "1"})
    assert r.get_json()["status"] == "saved"
    _complete(app, lena, 3)
    _complete(app, jonas, 1)
    _complete(app, otto, 2)
    from app import balance

    monkeypatch.setattr(balance, "marked", lambda survey, *a, **k: set())
    data = client.get("/surveys/1/value-links/usable").get_json()
    mensa, bib = _groups(app)
    assert data["groups"][f"w:{mensa['code']}"] == {"sum": 4, "target": 4, "pct": 100, "state": "reached", "n": 0}
    assert data["groups"][f"w:{bib['code']}"] == {"sum": 0, "target": 2, "pct": 0, "state": "missing", "n": 2}
    soll = data["soll"]
    assert (soll[f"w={lena}"]["state"], soll[f"w={lena}"]["n"]) == ("extra", 1)
    assert soll[f"w={jonas}"]["state"] == "covered"           # one short, but the group reached its target
    assert (soll[f"w={ana}"]["state"], soll[f"w={ana}"]["n"]) == ("missing", 2)
    assert soll[f"w={otto}"]["state"] == "reached"           # without a group
    page = client.get("/surveys/1/field").data.decode()
    assert 'data-group-sum="w:' in page and "Team Mensa" in page and "ohne Gruppe" in page and 'data-soll="w=' in page
    assert page.index("Team Mensa") < page.index("Team Bib") < page.index("ohne Gruppe") < page.index("über den Link für alle")
    assert 'id="vg-new"' in page and 'id="value-links-add"' in page
    # the group's own target goes before members times the target per person
    client.post("/surveys/1/value-links/group", data={"param": "w", "code": mensa["code"], "name": "Team Mensa",
                                                     "member": [lena, jonas], "target": "10"})
    data = client.get("/surveys/1/value-links/usable").get_json()
    assert data["groups"][f"w:{mensa['code']}"]["target"] == 10
    assert data["soll"][f"w={jonas}"]["state"] == "missing"
    # the CSV has the group columns (E10)
    text = client.get("/surveys/1/value-links.csv").data.decode("utf-8")
    head = text.splitlines()[0]
    assert head.endswith("auffällig;Gruppe;Soll je Person;eigene verwertbar;Gruppe verwertbar;Gruppensoll;erreicht")
    assert f"Lena;w;{lena};" in text and ";Team Mensa;2;3;4;10;nein" in text and ";;2;2;;;ja" in text


def test_without_groups_the_table_is_as_before(app, client, survey):
    client.post("/surveys/1/value-links", data={"param": "w", "names": "Anna\nBen"})
    page = client.get("/surveys/1/field").data.decode()
    assert 'class="value-group"' not in page and "data-soll" not in page and "ohne Gruppe" not in page
    assert client.get("/surveys/1/value-links.csv").data.decode("utf-8").splitlines()[0].endswith("auffällig")
    assert set(client.get("/surveys/1/value-links/usable").get_json()) == {"usable", "flags"}


def test_viewers_see_no_group_names(app, client, survey):
    from app.models import SurveyMember
    from tests.dashboards.test_boards import OTHER

    _three_in_two_groups(client)
    lena = _values(app)[0]
    with app.app_context():
        db.session.add(SurveyMember(survey_id=1, orcid=OTHER, role="viewer", position=1))
        db.session.commit()
    c = app.test_client()
    c.get(f"/auth/dev-login?orcid={OTHER}&name=Bea")
    c.post("/terms/", data={"accept": "1"})
    page = c.get("/surveys/1/field").data.decode()
    assert "Team Mensa" not in page and "Gruppe 1" in page and "Lena" not in page and lena not in page
    usable = c.get("/surveys/1/value-links/usable").get_json()
    assert "Team" not in str(usable) and lena not in str(usable)


def _start(client):
    build(client)
    client.post("/surveys/1/start", data={"use_end": "1", "field_end": "2031-01-01"})


def test_a_full_group_takes_nobody_more_but_begun_ones_finish(app, client, survey):
    """E7/E8: off by default; on, a soft quota with a cell per group on the URL parameter, its end at the start of the
    flow: the link of a full group ends at once, the other group is not hit, whoever began finishes."""
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "1"})
    with app.app_context():
        assert panel.stop_quota(_survey(), "w") is None   # off by default
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "1", "stop": "1"})
    with app.app_context():
        s = _survey()
        quota = panel.stop_quota(s, "w")
        assert quota.code == "groups_w" and quota.mode == "soft" and quota.tolerance == 0
        assert [(c.code, c.target, c.conds) for c in quota.cells] == [
            ("g1", 2, [{"item": "p:w", "op": "in", "value": f"{lena}, {jonas}"}]),
            ("g2", 1, [{"item": "p:w", "op": "in", "value": ana}])]
        first = flow.tree(s)["children"][0]
        assert first["t"] == "end" and quota.id in quotas.end_quotas(first)
        assert any(n["t"] == "quota" and quota.id in n["quotas"] for n, _, _ in flow.walk(flow.tree(s)))
    _start(client)
    with app.app_context():
        code = _survey().code
    begun = app.test_client()                                   # began while the group still had room
    begun.get(f"/s/{code}?w={lena}")
    begun.post(f"/s/{code}", data=CONSENT_OK)
    with app.app_context():
        quota = panel.stop_quota(_survey(), "w")
        quota.cells[0].done = 2                                  # meanwhile Team Mensa reached its target
        db.session.commit()
        assert quotas.full_at_entry(_survey(), {"w": jonas}) is not None
        assert quotas.full_at_entry(_survey(), {"w": ana}) is None      # the other group goes on
        assert quotas.full_at_entry(_survey(), {"w": otto}) is None     # and so does a link without a group
    turned = app.test_client()
    turned.get(f"/s/{code}?w={jonas}")
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Response.id)).filter(
            Response.params["w"].as_string() == jonas)) == 0          # nothing stored for the one turned away
    # the one who began is not turned away on the next pages and completes
    begun.post(f"/s/{code}", data={"nav": "next", "i2_s1": "2", "i2_s2": "2", "i3": "40"})
    assert "Fast fertig" in begun.get(f"/s/{code}").data.decode()
    begun.post(f"/s/{code}", data={"nav": "next"})
    assert "Vielen Dank" in begun.get(f"/s/{code}").data.decode()
    with app.app_context():
        assert db.session.scalar(db.select(Response.status).filter(Response.params["w"].as_string() == lena)) == "completed"


def test_stop_in_the_field_follows_groups_and_off_opens(app, client, survey):
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "1", "stop": "1"})
    _start(client)
    # in the field a new member changes the condition and the target of the cell
    with app.app_context():
        mensa = link_groups.groups_of(_survey(), "w")[0]
    client.post("/surveys/1/value-links/group", data={"param": "w", "code": mensa["code"], "name": "Team Mensa",
                                                     "member": [lena, jonas, otto]})
    with app.app_context():
        cell = panel.stop_quota(_survey(), "w").cells[0]
        assert cell.target == 3 and cell.conds[0]["value"] == f"{lena}, {jonas}, {otto}"
    # switched off in the field: the quota stays, its targets are open
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "1"})
    with app.app_context():
        quota = panel.stop_quota(_survey(), "w")
        assert quota is not None and {c.target for c in quota.cells} == {link_groups.OPEN}
        quota.cells[0].done = 5
        db.session.commit()
        assert quotas.full_at_entry(_survey(), {"w": lena}) is None


def test_stop_together_with_a_maximum_per_link(app, client, survey):
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    client.post("/surveys/1/value-links/limit", data={"param": "w", "limit": "1"})
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "5", "stop": "1"})
    _start(client)
    with app.app_context():
        s = _survey()
        assert panel.cap_quota(s, "w") is not None and panel.stop_quota(s, "w") is not None
        next(c for c in panel.cap_quota(s, "w").cells if c.name == lena).done = 1
        db.session.commit()
        assert quotas.full_at_entry(_survey(), {"w": lena}) is not None   # the link is full
        assert quotas.full_at_entry(_survey(), {"w": jonas}) is None      # its group is not


def test_status_link_shows_own_and_group_numbers_only(app, client, survey, monkeypatch):
    app.config["BOARD_CHECK_SECONDS"] = 0
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "3"})
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    _complete(app, lena, 2)
    _complete(app, jonas, 1)
    from app import balance, boards

    monkeypatch.setattr(balance, "marked", lambda survey, *a, **k: set())
    with app.test_request_context():
        url = boards.value_share_urls(_survey())[("w", lena)]
    page = app.test_client().get(f"/d/{url.rsplit('/', 1)[1]}").data.decode()
    assert "Über Ihren Link" in page and "2 von 3" in page
    assert "Ihre Gruppe „Team Mensa“" in page and "3 von 6" in page and "Es fehlen noch 3." in page
    assert "Jonas" not in page and "Ana" not in page and jonas not in page


def test_a_group_has_a_status_link_with_its_sum(app, client, survey, monkeypatch):
    """E8 of the concept "Teilnahmelinks und Gruppen über MCP" (Ralf 2026-12-17: every link and every group sees how
    many took part through it): the tick makes a link per group as well; it counts the participations through all
    links of the group against its target, never a name or a number of one member, and no results of questions."""
    app.config["BOARD_CHECK_SECONDS"] = 0
    _three_in_two_groups(client)
    lena, jonas, ana, otto = _values(app)
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "3"})
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    _complete(app, lena, 2)
    _complete(app, jonas, 1)
    _complete(app, ana, 4)
    from app import balance, boards

    monkeypatch.setattr(balance, "marked", lambda survey, *a, **k: set())
    with app.test_request_context():
        groups = boards.group_share_urls(_survey())
        mensa = link_groups.groups_of(_survey(), "w")[0]
        assert set(groups) == {("w", g["code"]) for g in link_groups.groups_of(_survey(), "w")}
        assert ("w", lena) in boards.value_share_urls(_survey()) and len(boards.value_share_urls(_survey())) == 4
    page = app.test_client().get(f"/d/{groups[('w', mensa['code'])].rsplit('/', 1)[1]}").data.decode()
    assert "Nur Teilnahmen über die Links Ihrer Gruppe" in page
    assert "Ihre Gruppe „Team Mensa“" in page and "3 von 6" in page and "Über Ihren Link" not in page
    assert '<span id="board-n">3</span>' in page                                   # Ana's 4 do not count here
    assert "Lena" not in page and "Jonas" not in page and lena not in page
    # the field page shows the group's link in its row; a second tick makes no second one
    field = client.get("/surveys/1/field").get_data(as_text=True)
    assert groups[("w", mensa["code"])] in field
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    with app.app_context():
        assert sum(1 for b in _survey().boards for s in b.shares if s.link_group) == 2


def test_names_stay_out_of_copies_and_files(app, client, survey):
    _three_in_two_groups(client)
    with app.app_context():
        s = _survey()
        out = transfer._panel_out(s)
        assert "value_labels" not in out and [g["name"] for g in out["value_groups"]["w"]] == ["Gruppe 1", "Gruppe 2"]
        assert "Team Mensa" not in str(out)
    with app.app_context():
        new, _ = duplicate.create(_survey(), db.session.get(User, 1), "Welle 2")
        db.session.commit()
        assert "Team" not in str(new.panel) and "Lena" not in str(new.panel)
        assert [g["name"] for g in link_groups.groups_of(new, "w")] == ["Gruppe 1", "Gruppe 2"]


def test_the_period_takes_the_names_of_people_and_groups(app, client, survey):
    """E12: codes, values, groups and numbers stay; the names go (also those of surveys anonymised before)."""
    _three_in_two_groups(client)
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    values = _values(app)
    with app.app_context():
        s = _survey()
        assert panel.forget_names(s) == 6
        db.session.commit()
        s = _survey()
        assert panel.value_labels(s) == {}
        assert [g["name"] for g in link_groups.groups_of(s, "w")] == ["Gruppe 1", "Gruppe 2"]
        assert link_groups.groups_of(s, "w")[0]["values"] == values[:2]
        codes = {g["code"] for g in link_groups.groups_of(s, "w")}
        assert {sh.label for b in s.boards for sh in b.shares} <= set(values) | codes   # a group's link: its code
        assert panel.forget_names(s) == 0                  # once is enough
    # retention.anonymise takes them with the identifiers
    client.post("/surveys/1/value-links", data={"param": "w", "names": "Neu;Team X"})
    with app.app_context():
        s = _survey()
        assert retention.anonymise(s) >= 2
        assert "Neu" not in str(s.panel) and "Team X" not in str(s.panel)
