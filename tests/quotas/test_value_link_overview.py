"""The link "Stand für alle" of the links per person (concept stand-fuer-alle, Ralf 2026-12-19, E1-E14): one
dashboard link that shows every group and person with started, completed, usable and target, with names, numbered
or only the groups; never a code or a participation link; one at a time, revocable, only for admins; names go with
the period "Kennungen und Kontaktangaben"."""
from app import balance, boards
from app.extensions import db
from app.models import BoardShare, Survey
from app.panel import entry as panel
from app.panel import link_groups
from tests.quotas.test_value_link_groups import _complete, _three_in_two_groups, _values


def _survey():
    return db.session.get(Survey, 1)


def _overview(app):
    with app.test_request_context():
        return boards.overview_shares(_survey()).get("w")


def _page(app, url):
    return app.test_client().get(f"/d/{url.rsplit('/', 1)[1]}").get_data(as_text=True)


def _setup(app, client, monkeypatch):
    app.config["BOARD_CHECK_SECONDS"] = 0
    _three_in_two_groups(client)
    client.post("/surveys/1/value-links/target", data={"param": "w", "per_person": "3"})
    lena, jonas, ana, otto = _values(app)
    _complete(app, lena, 2)
    _complete(app, jonas, 1)
    _complete(app, ana, 4)
    monkeypatch.setattr(balance, "marked", lambda survey, *a, **k: set())
    return lena, jonas, ana, otto


def test_overview_counts_every_group_and_person(app, client, survey, monkeypatch):
    lena, jonas, ana, otto = _setup(app, client, monkeypatch)
    with app.app_context():
        s = _survey()
        view = link_groups.overview(s, "w", panel.group_counts(s), "names")
        anon = link_groups.overview(s, "w", panel.group_counts(s), "anon")
        only = link_groups.overview(s, "w", panel.group_counts(s), "groups")
    mensa, bib = view["groups"]
    assert (mensa["name"], mensa["members"], mensa["usable"], mensa["target"]) == ("Team Mensa", 2, 3, 6)
    assert [(p["name"], p["usable"]) for p in mensa["people"]] == [("Lena", 2), ("Jonas", 1)]
    assert (bib["usable"], bib["target"]) == (4, 3)
    assert [(p["name"], p["usable"]) for p in view["loose"]] == [("Otto", 0)]
    assert view["total"] == {"started": 7, "completed": 7, "usable": 7, "target": 12, "groups": 2, "reached": 1}
    assert [p["name"] for g in anon["groups"] for p in g["people"]] + [p["name"] for p in anon["loose"]] == [None] * 4
    assert [p["number"] for p in anon["loose"]] == [4]
    assert all(not g["people"] for g in only["groups"]) and only["loose"] == []
    assert lena not in str(view) and otto not in str(view)                   # never a code (E7)


def test_admin_makes_the_link_and_everyone_sees_the_status(app, client, survey, monkeypatch):
    lena, jonas, ana, otto = _setup(app, client, monkeypatch)
    assert _overview(app) is None                                          # off until made (E1)
    r = client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "names"}, follow_redirects=True)
    assert "Stand für alle" in r.get_data(as_text=True)
    made = _overview(app)
    assert made["kind"] == "names" and made["url"] in client.get("/surveys/1/field").get_data(as_text=True)
    page = _page(app, made["url"])
    assert "Stand aller Gruppen und Personen" in page and "Team Mensa" in page and "Lena" in page and "Otto" in page
    assert "3 / 6" in page and "7 / 12" in page and '<span id="board-n">7</span>' in page
    for code in (lena, jonas, ana, otto):                                  # no code, no participation link (E7)
        assert code not in page
    assert "Ihr Teilnahmelink" not in page
    # with another choice the link before stops working: one at a time
    client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "anon"})
    again = _overview(app)
    assert again["url"] != made["url"] and app.test_client().get(f"/d/{made['url'].rsplit('/', 1)[1]}").status_code == 404
    page = _page(app, again["url"])
    assert "Person 1" in page and "Person 4" in page and "Lena" not in page and "Team Mensa" in page
    client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "groups"})
    page = _page(app, _overview(app)["url"])
    assert "Team Mensa" in page and "Person 1" not in page and "Lena" not in page and "ohne Gruppe" not in page
    # revoked: nothing any more
    last = _overview(app)["url"]
    client.post("/surveys/1/value-links/overview/withdraw", data={"param": "w"})
    assert _overview(app) is None and app.test_client().get(f"/d/{last.rsplit('/', 1)[1]}").status_code == 404


def test_the_link_stays_out_of_the_links_of_people_and_groups(app, client, survey, monkeypatch):
    _setup(app, client, monkeypatch)
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "names"})
    with app.test_request_context():
        s = _survey()
        assert len(boards.value_share_urls(s)) == 4 and len(boards.group_share_urls(s)) == 2
        assert all(k[1] != link_groups.ALL for k in boards.group_share_urls(s))
    # a second tick of "Dashboard-Link für jede Person" makes no further links and keeps "Stand für alle"
    client.post("/surveys/1/value-links", data={"param": "w", "board": "1"})
    assert _overview(app) is not None


def test_only_admins_and_a_known_choice(app, client, survey, monkeypatch):
    _setup(app, client, monkeypatch)
    r = client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "alles"}, follow_redirects=True)
    assert "Bitte wählen" in r.get_data(as_text=True) and _overview(app) is None
    r = client.post("/surveys/1/value-links/overview", data={"param": "x", "kind": "names"}, follow_redirects=True)
    assert _overview(app) is None
    with app.app_context():
        assert not db.session.query(BoardShare).filter(BoardShare.link_group == link_groups.ALL).count()


def test_the_period_takes_the_names_but_keeps_the_link(app, client, survey, monkeypatch):
    """E8: after the period "Kennungen und Kontaktangaben" the link shows "Gruppe 1" and "Person 1" ...; its own label
    stays (it names nobody)."""
    _setup(app, client, monkeypatch)
    client.post("/surveys/1/value-links/overview", data={"param": "w", "kind": "names"})
    with app.app_context():
        s = _survey()
        panel.forget_names(s)
        db.session.commit()
        share = next(sh for b in _survey().boards for sh in b.shares if sh.link_group == link_groups.ALL)
        assert share.label == "Stand für alle"
    page = _page(app, _overview(app)["url"])
    assert "Gruppe 1" in page and "Person 1" in page and "Lena" not in page and "Team Mensa" not in page


def test_the_link_through_both_doors(app, client, survey, monkeypatch):
    """E12: list_participant_links names the link, set_overview_link makes, replaces and revokes it (REST and MCP)."""
    from tests.editor.test_agent_tools_more import _rest
    from tests.privacy.test_agent_access import _tool
    from tests.privacy.test_api_personal_tools import _result, _token

    _setup(app, client, monkeypatch)
    api = app.test_client()
    token = _token(client, ["surveys:read", "links:write"])
    listed = _rest(api, token, "GET", "/surveys/1/participant-links").get_json()
    assert listed["parameters"][0]["overview"] is None
    made = _rest(api, token, "PUT", "/surveys/1/participant-links/overview", {"param": "w", "show": "anon"})
    assert made.status_code == 200, made.get_json()
    overview = made.get_json()["parameters"][0]["overview"]
    assert overview["show"] == "anon" and overview["url"] == _overview(app)["url"] and overview["valid_until"]
    page = _page(app, overview["url"])
    assert "Person 1" in page and "Lena" not in page
    again = _result(_tool(api, token, "set_overview_link", survey_id=1, param="w", show="groups"))["structuredContent"]
    assert again["parameters"][0]["overview"]["show"] == "groups"
    assert app.test_client().get(f"/d/{overview['url'].rsplit('/', 1)[1]}").status_code == 404
    gone = _result(_tool(api, token, "set_overview_link", survey_id=1, param="w", show="off"))["structuredContent"]
    assert gone["parameters"][0]["overview"] is None and _overview(app) is None
    wrong = _tool(api, token, "set_overview_link", survey_id=1, param="w", show="all").get_json()["result"]
    assert wrong["isError"]
