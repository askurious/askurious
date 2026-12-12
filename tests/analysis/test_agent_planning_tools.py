"""Sample size planning and the market simulator through both doors (app/agent_tools_more.py; Ralf 2026-12-12,
"wie empfohlen"): the numbers of app/power.py and the shares of app/simulator.py, as the pages compute them."""
from tests.analysis.test_cbc_results import setup as cbc_setup
from tests.analysis.test_conjoint_hb import simulate_segments
from tests.editor.test_agent_tools_more import _rest
from tests.privacy.test_agent_access import _tool
from tests.privacy.test_api_personal_tools import _result, _token


def test_the_planner_gives_the_numbers_of_the_calculator(app, client, survey):
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    t = _rest(api, token, "GET", "/planning/sample-size?analysis=t&effect=0.5").get_json()
    assert t["n"] == 128 and t["total_n"] == 128 and t["cohen"]["medium"] == 0.5    # 64 per group (Cohen, 1988)
    more = _rest(api, token, "GET", "/planning/sample-size?analysis=t&effect=0.5&design_effect=1.5"
                                    "&subgroup_share=0.5").get_json()
    assert more["total_n"] == 384
    chi = _result(_tool(api, token, "plan_sample_size", analysis="chi2", effect=0.3, df=1))["structuredContent"]
    assert chi["n"] == 88
    found = _result(_tool(api, token, "plan_sample_size", analysis="t", solve="effect", sizes=[64, 64]))
    assert abs(found["structuredContent"]["effect"] - 0.5) < 0.01
    had = _result(_tool(api, token, "plan_sample_size", analysis="t", solve="power", effect=0.5, sizes=[64, 64]))
    assert abs(had["structuredContent"]["power"] - 0.80) < 0.01
    assert _rest(api, token, "GET", "/planning/sample-size?analysis=t&effect=9").status_code == 422


def test_the_simulator_gives_the_shares_of_the_page(app, client, survey):
    cbc_setup(client, price_attr=True, none=True, tasks=12, versions=6)
    simulate_segments(app, 40, none_asc=-0.5)
    read, data = _token(client, ["surveys:read"]), _token(client, ["surveys:read", "data:read"])
    api = app.test_client()
    assert _rest(api, read, "POST", "/surveys/1/simulator/2", {}).status_code == 403       # needs data:read
    bare = _result(_tool(api, data, "simulate_market_shares", survey_id=1, item_id=2))["structuredContent"]
    assert bare["computed"] and bare["attributes"] and bare["shares"] == [] and bare["none_offered"]
    products = [{"levels": [0, None, 0], "price": 75}, {"levels": [1, None, 0], "price": 50},
                {"levels": [2, None, 1], "price": 150}]
    got = _result(_tool(api, data, "simulate_market_shares", survey_id=1, item_id=2, products=products, none=True))
    shares = got["structuredContent"]["shares"]
    assert len(shares) == 4 and shares[-1]["none"] and abs(sum(s["share"] for s in shares) - 1) < 0.01
    outside = _result(_tool(api, data, "simulate_market_shares", survey_id=1, item_id=2,
                            products=[{**products[0], "price": 160}, products[1]]))["structuredContent"]
    assert outside["shares"] == [] and "Preisspanne" in outside["error"]
    assert _result(_tool(api, data, "simulate_market_shares", survey_id=1, item_id=1))["isError"]


def test_the_planner_reads_numbers_and_lists_from_the_address(app, client, survey):
    token = _token(client, ["surveys:read"])
    api = app.test_client()
    found = _rest(api, token, "GET", "/planning/sample-size?analysis=t&solve=power&effect=0.5&sizes=64&sizes=64")
    assert found.status_code == 200 and abs(found.get_json()["power"] - 0.80) < 0.01
    assert _rest(api, token, "GET", "/planning/sample-size?analysis=t&effect=viel").status_code == 400
