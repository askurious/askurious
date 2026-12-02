"""The summarised results for programs and AI agents (MCP concept E5; app/api_queries.results_summary): per question
n, frequencies with shares, mean and SD from the results page's logic; a number of participations under 5 as "< 5"
(app/small_cells.py) and then no statistic; never typed texts, single values or rows. The tool get_results needs the
scope data:read and the role "Bearbeiten"."""
from datetime import datetime

from app.extensions import db
from app.models import Item, Response
from tests.conftest import add, experiments_on
from tests.privacy.test_agent_access import _rpc, _tool
from tests.privacy.test_mcp_survey_tools import _result, _token


def _answers(app):
    with app.app_context():
        item = db.session.scalar(db.select(Item).filter_by(type="single_choice"))
        codes = [str(o.get("value", n + 1)) if isinstance(o, dict) else str(n + 1)
                 for n, o in enumerate((item.config or {}).get("options", []))] or ["1", "2"]
        for n in range(8):
            db.session.add(Response(survey_id=1, status=Response.COMPLETED, source="real",
                                    started_at=datetime(2026, 11, 2), completed_at=datetime(2026, 11, 2),
                                    answers={str(item.id): codes[0] if n < 6 else codes[1]}))
        db.session.commit()
        return item.id


def test_results_in_numbers_with_small_cells(app, client, survey):
    experiments_on(client, "agent")
    add(client, "single_choice")
    item_id = _answers(app)
    reading = _token(client, ["surveys:read"])
    api = app.test_client()
    assert "get_results" not in {t["name"] for t in _result(_rpc(api, reading, "tools/list"))["tools"]}
    token = _token(client, ["data:read"])
    out = _result(_tool(api, token, "get_results", survey_id=1))
    assert out["isError"] is False and out["_meta"]["de.askurious/untrustedContent"]
    found = out["structuredContent"]
    assert found["computed"] is True
    entry = next(e for e in found["items"] if e["item_id"] == item_id)
    column = entry["columns"][0]
    assert column["n"] == 8 and column["kind"] == "frequencies"
    counts = {r["count"] for r in column["rows"]}
    assert 6 in counts and "< 5" in counts                                            # 2 answers: "< 5"
    small = next(r for r in column["rows"] if r["count"] == "< 5")
    assert small["share"] is None
    assert "texts" not in str(found) and "min" not in column
    same = api.get("/api/v1/surveys/1/results/summary", headers={"Authorization": f"Bearer {token}"}).get_json()
    assert next(e for e in same["items"] if e["item_id"] == item_id)["columns"][0]["n"] == 8   # the same function
