"""Cross tables with significance letters for programs and AI agents (decision E4.11; api_queries.crosstabs_of): the
request GET /results/crosstabs and the tool get_crosstabs give the same tables, with the scope data:read and the role
"Bearbeiten", unweighted from the saved data pool; a count under 5 as "< 5" and then without its percentage."""
from tests.analysis.test_compare import ROWS, setup
from tests.conftest import experiments_on
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_mcp_survey_tools import _result, _token


def test_cross_tables_as_request_and_tool(app, client, survey):
    experiments_on(client, "agent")
    setup(app, client, ROWS)
    api = app.test_client()
    reading = _token(client, ["surveys:read"])
    assert "get_crosstabs" not in {t["name"] for t in _result(_rpc(api, reading, "tools/list"))["tools"]}
    token = _token(client, ["data:read"])
    first = _result(_tool(api, token, "get_crosstabs", survey_id=1))
    assert first["isError"] is False
    found = first["structuredContent"]
    assert found["computed"] is True and found["tables"] == [] and found["level"] == 95
    assert "2" in {v["key"] for v in found["group_variables"]}
    out = _result(_tool(api, token, "get_crosstabs", survey_id=1, groups=["2"], level=99))["structuredContent"]
    assert out["level"] == 99 and [c["letter"] for c in out["columns"]] == ["", "A", "B", "C"]
    assert out["variables"][0]["key"] == "2" and out["variables"][0]["width"] == 3
    table = next(t for t in out["tables"] if t["code"] == "TA")
    rows = {r["kind"]: r for r in next(b for b in table["blocks"] if b["code"] == "TA_1")["rows"]}
    assert rows["n"]["cells"] == [14, 6, 6, "< 5"]          # the small group: "< 5"; the speeder is left out
    assert rows["mean"]["cells"][3] is None
    grp = next(t for t in out["tables"] if t["code"] == "grp")
    shares = [r for b in grp["blocks"] for r in b["rows"] if r["kind"] == "share"]
    counts = [r for b in grp["blocks"] for r in b["rows"] if r["kind"] == "count"]
    small = [i for i, r in enumerate(counts) if r["cells"][0] == "< 5"]
    assert small and all(shares[i]["cells"][0] is None for i in small)
    headers = {"Authorization": f"Bearer {token}"}
    same = api.get("/api/v1/surveys/1/results/crosstabs?groups=2&level=99", headers=headers).get_json()
    assert same["columns"] == out["columns"] and same["tables"] == out["tables"]
