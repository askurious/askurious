"""Checks what an MCP tool answered against its outputSchema (agent_tools.OUTPUTS; MCP round 2, E2): a client
checks structuredContent against it and refuses an answer that does not fit. The test helpers that call tools
(tests/privacy/test_agent_access._tool, tests/editor/test_agent_tools._call) run every answer through it."""
KINDS = {"string": str, "integer": int, "boolean": bool, "number": (int, float), "array": list, "object": dict,
         "null": type(None)}


def _fits(value, schema):
    kinds = schema.get("type")
    if kinds is None:
        return True
    for kind in kinds if isinstance(kinds, list) else [kinds]:
        if kind in ("integer", "number") and isinstance(value, bool):
            continue
        if isinstance(value, KINDS[kind]):
            return True
    return False


def check(name, result):
    """Raise AssertionError if `result` (structuredContent of tool `name`) does not fit its outputSchema."""
    from app import agent_tools

    schema = agent_tools.TOOLS[name].output
    assert schema is not None, f"{name}: no outputSchema"
    assert isinstance(result, dict), f"{name}: the answer is no object"
    missing = [k for k in schema["required"] if k not in result]
    assert not missing, f"{name}: outputSchema requires {missing}"
    unknown = [] if schema.get("additionalProperties") is True else sorted(set(result) - set(schema["properties"]))
    assert not unknown, f"{name}: keys not in its outputSchema: {unknown}"
    for key, value in result.items():
        if key not in schema["properties"]:  # free keys (additionalProperties): the JSON a request answers
            continue
        assert _fits(value, schema["properties"][key]), f"{name}.{key}: {value!r} is not {schema['properties'][key]}"
