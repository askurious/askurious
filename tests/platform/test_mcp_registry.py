"""One logic for /api/v1 and the MCP endpoint (MCP concept E1 and E2): every reading tool of app/agent_tools.py is
either a request of the interface at the same time (its registry entry names it with `mcp=`, app/api/registry.py) or
expressly a tool of the editor; a tool of a request needs that request's scope and the role that scope asks; the
editor's tools need an agent scope. The handbook and the OpenAPI file name the tool beside its request."""
import pytest

from app import agent_tools, api_tokens
from app.api.registry import DOCS


def test_every_reading_tool_is_a_request_or_an_editor_tool(app):
    for t in agent_tools.TOOLS.values():
        if t.read_only:
            assert bool(t.api) != bool(t.editor), f"{t.name}: name its request (api=) or mark it editor=True"
        if not t.api:
            assert t.scope.startswith("agent:"), t.name  # the editor's tools and images
            continue
        entry = DOCS.get(t.api)
        assert entry is not None and entry.mcp is not None and entry.mcp.name == t.name, t.name
        assert t.scope == entry.scope and t.role == api_tokens.SCOPES[entry.scope], t.name
        assert t.titles() == (entry.mcp.de, entry.mcp.en)


def test_every_entry_with_a_tool_has_it(app):
    for name, entry in DOCS.items():
        if entry.mcp is None:
            continue
        found = agent_tools.TOOLS.get(entry.mcp.name)
        assert found is not None and found.api == name, f"{name}: the tool {entry.mcp.name} is missing"


def test_scopes_of_tokens_on_mcp(app):
    assert api_tokens.mcp_scopes(["agent:read"]) >= {"agent:read", "surveys:read"}
    assert api_tokens.mcp_scopes(["agent:create"]) >= {"agent:edit", "agent:read", "surveys:read"}
    assert api_tokens.mcp_scopes(["surveys:read"]) == {"surveys:read"}
    reading = agent_tools.Agent(None, 1, "x", scopes=("surveys:read",))
    assert {t.name for t in agent_tools.available(reading)} == {
        t.name for t in agent_tools.TOOLS.values() if t.api and t.scope == "surveys:read"}
    before = agent_tools.Agent(None, 1, "x", agent_tools.READ)  # a token with agent:read
    assert {t.name for t in agent_tools.available(before)} == {
        t.name for t in agent_tools.TOOLS.values() if t.read_only and t.scope not in ("data:read", "agent:data")}
    assert api_tokens.mcp_scopes(["agent:edit"]) >= {"drafts:write", "surveys:read"}


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_handbook_names_the_tool(app, lang):
    page = app.test_client().get("/docs/api", headers={"Accept-Language": lang}).get_data(as_text=True)
    for entry in DOCS.values():
        if entry.mcp is not None:
            assert f"<code>{entry.mcp.name}</code>" in page, (lang, entry.mcp.name)
    spec = app.test_client().get("/api/v1/openapi.json").get_json()
    assert spec["paths"]["/surveys/{survey_id}/codebook"]["get"]["x-mcp-tool"] == "get_codebook"


def test_the_scopes_mcp_names_are_those_of_its_tools(app):
    """/mcp describes the scopes of its tools (RFC 9728), and a 401 suggests them without agent:data: an MCP client
    asks for what they name (probe 2026-12-03)."""
    images = {"agent:images"} if any(t.images for t in agent_tools.TOOLS.values()) else set()  # a tick, not a scope of a tool
    assert set(api_tokens.MCP_SCOPES) == {t.scope for t in agent_tools.TOOLS.values()} | images
    assert set(api_tokens.MCP_ASKED) == set(api_tokens.MCP_SCOPES) - {api_tokens.DATA_SCOPE}


def test_every_tool_says_what_it_answers(app):
    """outputSchema for each tool (MCP round 2, E2): every answer of the tests is checked against it
    (tests/helpers/mcp_output.py)."""
    for t in agent_tools.TOOLS.values():
        assert t.output and t.output["type"] == "object" and set(t.output["required"]) <= set(t.output["properties"]), t.name
        assert t.describe()["outputSchema"] == t.output


def test_every_tool_is_in_exactly_one_group(app):
    """MCP round 3, E2: /mcp?tools=… loads groups of tools; each tool lies in one group, none is left out."""
    seen = [name for _title, _alias, names in agent_tools.GROUPS.values() for name in names]
    assert len(seen) == len(set(seen)), "a tool stands in two groups"
    assert set(seen) == set(agent_tools.TOOLS), set(seen) ^ set(agent_tools.TOOLS)
    aliases = [alias for _title, alias, _names in agent_tools.GROUPS.values()]
    assert not set(aliases) & set(agent_tools.GROUPS) and len(set(aliases)) == len(aliases)
