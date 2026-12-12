"""One logic for /api/v1 and the MCP endpoint (MCP concept E1 and E2): every reading tool of app/agent_tools.py is
either a request of the interface at the same time (its registry entry names it with `mcp=`, app/api/registry.py) or
expressly a tool of the editor; a tool of a request needs that request's scope and the role that scope asks; the
editor's tools need one of the same scopes (concept "Bereiche der Programmzugänge", E1: one set of scopes for both). The handbook and the OpenAPI file name the tool beside its request."""
import pytest

from app import agent_tools, api_tokens
from app.api.registry import DOCS


def test_every_reading_tool_is_a_request_or_an_editor_tool(app):
    for t in agent_tools.TOOLS.values():
        if t.read_only:
            assert bool(t.api) != bool(t.editor), f"{t.name}: name its request (api=) or mark it editor=True"
        if not t.api:
            assert t.scope in api_tokens.SCOPES and t.scope not in api_tokens.ALIASES, t.name  # editor's tools, images
            continue
        entry = DOCS.get(t.api)
        assert entry is not None and entry.mcp is not None and entry.mcp.name == t.name, t.name
        assert t.scope == (entry.scope or "any"), t.name  # the description of the interface: any token
        assert t.role == (api_tokens.SCOPES.get(entry.scope) or "viewer"), t.name
        assert t.titles() == (entry.mcp.de, entry.mcp.en)


def test_every_entry_with_a_tool_has_it(app):
    for name, entry in DOCS.items():
        if entry.mcp is None:
            continue
        found = agent_tools.TOOLS.get(entry.mcp.name)
        assert found is not None and found.endpoint() == name, f"{name}: the tool {entry.mcp.name} is missing"


def test_scopes_of_tokens_on_mcp(app):
    """A token of before keeps exactly what it allowed (concept "Bereiche der Programmzugänge", E2), now on both doors."""
    assert api_tokens.expand(["agent:read"]) == {"surveys:read"}
    assert api_tokens.expand(["agent:edit"]) == {"surveys:read", "surveys:write"}
    assert api_tokens.expand(["agent:create"]) == {"surveys:read", "surveys:write", "surveys:create"}
    assert api_tokens.expand(["surveys:read"]) == {"surveys:read"}
    reading = agent_tools.Agent(None, 1, "x", scopes=("surveys:read",))
    assert {t.name for t in agent_tools.available(reading)} == {
        t.name for t in agent_tools.TOOLS.values() if t.scope in ("surveys:read", "any")}
    before = agent_tools.Agent(None, 1, "x", agent_tools.READ)  # a token with agent:read
    assert {t.name for t in agent_tools.available(before)} == {t.name for t in agent_tools.available(reading)}
    assert all(t.read_only for t in agent_tools.available(reading))


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_handbook_names_the_tool(app, lang):
    page = app.test_client().get("/docs/api", headers={"Accept-Language": lang}).get_data(as_text=True)
    for entry in DOCS.values():
        if entry.mcp is not None:
            assert f"<code>{entry.mcp.name}</code>" in page, (lang, entry.mcp.name)
    spec = app.test_client().get("/api/v1/openapi.json").get_json()
    assert spec["paths"]["/surveys/{survey_id}/codebook"]["get"]["x-mcp-tool"] == "get_codebook"


def test_the_scopes_mcp_names_are_those_of_its_tools(app):
    """/mcp describes the scopes of its tools (RFC 9728), and a 401 suggests them without texts:ai: an MCP client
    asks for what they name (probe 2026-12-03). "images" is the scope of generate_image."""
    assert set(api_tokens.MCP_SCOPES) == {t.scope for t in agent_tools.TOOLS.values()} - {"any", *api_tokens.OWN_ONLY}
    assert set(api_tokens.MCP_ASKED) == set(api_tokens.MCP_SCOPES) - {api_tokens.DATA_SCOPE}


def test_no_difference_between_rest_and_mcp(app):
    """Ralf 2026-12-12: "Es sollte keinen Unterschied in den Fähigkeiten zwischen REST und MCP geben". Every request
    of /api/v1 has its tool and every tool its request (app/api/tools_page.py); the requests with data about persons
    get theirs with the rules for an AI agent (tools_page.PERSONAL)."""
    from app import api_spec
    from app.api import tools_page

    for _path, _method, entry in api_spec.operations(app):
        if entry.endpoint in tools_page.PERSONAL:
            assert entry.mcp is None, entry.endpoint
            continue
        assert entry.mcp is not None and entry.mcp.name in agent_tools.TOOLS, f"{entry.endpoint}: its tool is missing"
    for t in agent_tools.TOOLS.values():
        assert t.endpoint() in DOCS, f"{t.name}: its request of /api/v1 is missing (rest= or api=)"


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
