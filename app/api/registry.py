"""The registry of the requests of /api/v1 (api-konzept.md E11 and E15): every route of the interface carries
`@doc(...)` below its `@bp.get(...)`, and from these entries app/api_spec.py builds the OpenAPI file
/api/v1/openapi.json and the reference in the handbook (/docs/api). Nothing is written twice by hand:
tests/platform/test_api_spec.py refuses a route of the interface without an entry, an entry without a route, and a
request of version 1 that went away or changed its parameters (in v1 only adding is allowed).

The texts are pairs, German and English: the OpenAPI file takes the English half, the handbook the half of its
language.

A request can be a tool of the MCP endpoint at the same time (MCP concept E1): `mcp=Mcp(name, de, en)` names the tool,
app/agent_tools.py registers it with `api=` the endpoint here and runs the same function of app/api_queries.py, and
the handbook names the tool beside the request. tests/platform/test_mcp_registry.py refuses a reading tool that is
neither such an entry nor an editor tool, and an entry whose tool is missing."""
from dataclasses import dataclass, field

VERSION = "1.20.0"  # of the interface; a request added raises the minor version (in v1 only adding, E11)


@dataclass(frozen=True)
class Param:
    name: str
    where: str          # "path" | "query" | "header"
    kind: str           # "string" | "integer" | "number" | "boolean"
    de: str
    en: str
    required: bool = False
    enum: tuple = ()
    many: bool = False  # may be given more than once (?source=real&source=test)


@dataclass(frozen=True)
class Mcp:
    name: str  # the tool's name in tools/list (app/agent_tools.py)
    de: str    # its title for people
    en: str


@dataclass
class Doc:
    endpoint: str
    tag: str
    scope: str | None   # the scope of the token it needs; None: no token (the OpenAPI file)
    de: str
    en: str
    params: tuple = ()
    media: tuple = ("application/json",)
    paged: bool = False  # a list read page by page (cursor)
    large: bool = False  # may answer 202 and run as a job (Prefer: respond-async)
    survey: bool = True  # names a survey in its path (checked against the token's list and the role)
    methods: tuple = ("GET",)
    body: str | tuple | None = None  # media type(s) of the request body (writing requests)
    extra: dict = field(default_factory=dict)
    mcp: Mcp | None = None  # the MCP tool that answers the same question
    body_schema: dict | None = None  # JSON schema of a JSON body (the requests of the writing tools)
    status: str | None = None  # the status of a good answer, where not 200 (or 201 with a body)


DOCS = {}

TAGS = {
    "account": ("Konto", "Account"),
    "surveys": ("Befragungen", "Surveys"),
    "data": ("Daten und Ergebnisse", "Data and results"),
    "interviews": ("Interviews", "Interviews"),
    "monitoring": ("Monitoring", "Monitoring"),
    "spec": ("Beschreibung", "Description"),
}

SURVEY_ID = Param("survey_id", "path", "integer", "Nummer der Befragung (oder des Leitfadens)",
                  "number of the survey (or interview guide)", required=True)
PAGING = (Param("cursor", "query", "string", "Stelle, an der die nächste Seite beginnt (aus „next“ der vorigen Seite)",
                "where the next page begins (from “next” of the page before)"),
          Param("limit", "query", "integer", "Einträge je Seite, 1 bis 200 (Standard 50)",
                "entries per page, 1 to 200 (default 50)"))
POOL = (Param("source", "query", "string", "Herkunft der Teilnahmen (mehrfach möglich); ohne Angabe der gespeicherte "
              "Datenpool der Befragung", "origin of the participations (may be repeated); without it the survey’s saved "
              "data pool", enum=("real", "test", "dummy"), many=True),
        Param("all", "query", "integer", "1: auch nicht beendete Teilnahmen", "1: also unfinished participations",
              enum=(0, 1)),
        Param("drop", "query", "integer", "1: markierte Teilnahmen (Speeder) weglassen",
              "1: leave out marked participations (speeders)", enum=(0, 1)),
        Param("scales", "query", "integer", "1: mit Skalenwerten", "1: with scale scores", enum=(0, 1)),
        Param("standard", "query", "integer", "1: mit den Standardvariablen x_…", "1: with the standard variables x_…",
              enum=(0, 1)))
SEP = Param("sep", "query", "string", "Trennzeichen der CSV-Datei", "separator of the CSV file",
            enum=("comma", "semicolon"))


def doc(tag, scope, de, en, params=(), media=("application/json",), paged=False, large=False, survey=True,
        endpoint=None, methods=("GET",), body=None, mcp=None):
    """Enter the route below in the registry (its endpoint is "api.<function name>" unless named)."""
    def register(view):
        name = endpoint or f"api.{view.__name__}"
        DOCS[name] = Doc(name, tag, scope, de, en, tuple(params), tuple(media), paged, large, survey, tuple(methods),
                         body, mcp=mcp)
        return view

    return register
