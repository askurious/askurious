"""The description of the public interface /api/v1 (app/api/registry.py, app/api_spec.py; api-konzept.md E11, E15):
made from one registry, never written twice, and version 1 only adds.

VERSIONS holds the requests of each version as they were published: (method, path) -> (operationId, parameters). A
request once written is not removed or changed within its major version (programs rely on it): a new one is a new
line, a new parameter goes at the end. Removing something means announcing it with Deprecation and Sunset and, after
six months, a new major version."""
import pytest

from app import api_spec
from app.api.registry import DOCS

VERSIONS = {
    (1, 0): {
        ("get", "/surveys/{survey_id}/data.csv"): ("data_access_api_csv", ('survey_id', 'sep', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/data.rds"): ("data_access_api_rds", ('survey_id', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/codebook.csv"): ("data_access_api_codebook", ('survey_id', 'sep', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/results.zip"): ("data_access_api_results", ('survey_id', 'sep', 'lang')),
        ("get", "/me"): ("me", ()),
        ("get", "/surveys"): ("surveys", ('cursor', 'limit')),
        ("get", "/surveys/{survey_id}"): ("survey", ('survey_id',)),
        ("get", "/surveys/{survey_id}/questionnaire"): ("questionnaire", ('survey_id', 'files')),
        ("get", "/surveys/{survey_id}/codebook"): ("codebook", ('survey_id', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/field"): ("field", ('survey_id',)),
        ("get", "/surveys/{survey_id}/link"): ("link", ('survey_id',)),
        ("get", "/surveys/{survey_id}/qr.{fmt}"): ("qr", ('survey_id', 'fmt')),
        ("get", "/surveys/{survey_id}/ddi-lifecycle.xml"): ("ddi_lifecycle", ('survey_id',)),
        ("get", "/surveys/{survey_id}/ddi-codebook.xml"): ("ddi_codebook", ('survey_id',)),
        ("get", "/surveys/{survey_id}/cdif.jsonld"): ("cdif", ('survey_id',)),
        ("get", "/surveys/{survey_id}/data"): ("data", ('survey_id', 'cursor', 'limit', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/data.sav"): ("data_sav", ('survey_id', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/data.dta"): ("data_dta", ('survey_id', 'source', 'all', 'drop', 'scales', 'standard')),
        ("get", "/surveys/{survey_id}/interviews"): ("interviews", ('survey_id', 'cursor', 'limit')),
        ("get", "/surveys/{survey_id}/interviews/{rid}/transcript"): ("transcript", ('survey_id', 'rid')),
        ("get", "/surveys/{survey_id}/interviews/{rid}/transcript.txt"): ("transcript_txt", ('survey_id', 'rid')),
        ("get", "/surveys/{survey_id}/interviews/{rid}/transcript.docx"): ("transcript_docx", ('survey_id', 'rid')),
        ("get", "/surveys/{survey_id}/interviews/{rid}/audio"): ("audio", ('survey_id', 'rid')),
        ("get", "/surveys/{survey_id}/interviews/{rid}/audio/{part}"): ("audio_part", ('survey_id', 'rid', 'part')),
        ("get", "/surveys/{survey_id}/codings"): ("codings", ('survey_id',)),
        ("get", "/surveys/{survey_id}/codings/{pid}"): ("coding", ('survey_id', 'pid')),
        ("get", "/surveys/{survey_id}/codings/{pid}.qdpx"): ("coding_qdpx", ('survey_id', 'pid')),
        ("get", "/surveys/{survey_id}/codings/{pid}.qdc"): ("coding_qdc", ('survey_id', 'pid')),
        ("get", "/openapi.json"): ("openapi", ()),
    },
    (1, 1): {  # stage 2: writing with the scope drafts:write (2026-12-02)
        ("post", "/surveys"): ("create_survey", ('title',)),
        ("get", "/surveys/{survey_id}/translations/{lang}"): ("translations", ('survey_id', 'lang')),
        ("put", "/surveys/{survey_id}/translations/{lang}"): ("translations_write", ('survey_id', 'lang')),
        ("post", "/surveys/{survey_id}/interviews/{rid}/transcript"): ("transcript_upload", ('survey_id', 'rid')),
        ("post", "/surveys/{survey_id}/interviews/{rid}/audio"): ("audio_upload", ('survey_id', 'rid', 'part', 'seq', 'size', 'origin', 'speaker', 'consent')),
    },
    (1, 2): {  # the check before the start, also an MCP tool (2026-12-02)
        ("get", "/surveys/{survey_id}/check"): ("check", ('survey_id',)),
        ("get", "/surveys/{survey_id}/results/summary"): ("results_summary", ('survey_id',)),
        ("get", "/surveys/{survey_id}/guide"): ("guide", ('survey_id',)),
    },
    (1, 3): {  # the model results in numbers, also an MCP tool (MCP round 2, E7, 2026-12-03)
        ("get", "/surveys/{survey_id}/results/models"): ("model_results", ('survey_id',)),
    },
    (1, 4): {  # the monitoring of the platform for site admins, for the desk display (2026-12-05)
        ("get", "/monitoring"): ("monitoring", ('org',)),
    },
    (1, 5): {  # translations as a file of "Exportieren" and back (parameters format, scope, dry_run; 2026-12-11)
    },
    (1, 6): {  # the scopes renamed (surveys:write, surveys:create, images, texts:ai); the old names stay aliases
    },
    (1, 7): {  # the writing tools of the MCP endpoint as requests (Ralf 2026-12-12: "Direkt einheitlich MCP und REST")
        ("post", "/surveys/{survey_id}/blocks"): ("add_block", ('survey_id',)),
        ("patch", "/surveys/{survey_id}/blocks/{block_id}"): ("update_block", ('survey_id', 'block_id')),
        ("post", "/surveys/{survey_id}/blocks/{block_id}/items"): ("add_item", ('survey_id', 'block_id')),
        ("post", "/surveys/{survey_id}/blocks/{block_id}/constructs"): ("insert_construct", ('survey_id', 'block_id')),
        ("patch", "/surveys/{survey_id}/items/{item_id}"): ("update_item", ('survey_id', 'item_id')),
        ("post", "/surveys/{survey_id}/items/{item_id}/move"): ("move_item", ('survey_id', 'item_id')),
        ("delete", "/surveys/{survey_id}/items/{item_id}"): ("delete_item", ('survey_id', 'item_id')),
        ("post", "/surveys/{survey_id}/undo"): ("undo", ('survey_id',)),
        ("post", "/surveys/{survey_id}/redo"): ("redo", ('survey_id',)),
        ("post", "/surveys/{survey_id}/changes"): ("apply_changes", ('survey_id',)),
        ("post", "/surveys/{survey_id}/dummies"): ("generate_dummies", ('survey_id',)),
        ("post", "/drafts"): ("create_draft", ()),
        ("patch", "/surveys/{survey_id}"): ("update_survey", ('survey_id',)),
        ("post", "/surveys/{survey_id}/languages"): ("add_language", ('survey_id',)),
        ("put", "/surveys/{survey_id}/image-style"): ("set_image_style", ('survey_id',)),
        ("post", "/surveys/{survey_id}/flow"): ("add_flow_node", ('survey_id',)),
        ("patch", "/surveys/{survey_id}/flow/{node_id}"): ("update_flow_node", ('survey_id', 'node_id')),
        ("post", "/surveys/{survey_id}/flow/move"): ("move_block", ('survey_id',)),
        ("delete", "/surveys/{survey_id}/flow/{node_id}"): ("remove_flow_node", ('survey_id', 'node_id')),
        ("post", "/surveys/{survey_id}/items/{item_id}/image"): ("generate_image", ('survey_id', 'item_id')),
        ("post", "/surveys/{survey_id}/guide/topics"): ("add_guide_topic", ('survey_id',)),
        ("patch", "/surveys/{survey_id}/guide/topics/{block_id}"): ("rename_guide_topic", ('survey_id', 'block_id')),
        ("post", "/surveys/{survey_id}/guide/topics/{block_id}/questions"): ("add_guide_question", ('survey_id', 'block_id')),
        ("post", "/surveys/{survey_id}/guide/questions/{item_id}/subquestions"): ("add_guide_subquestion", ('survey_id', 'item_id')),
        ("patch", "/surveys/{survey_id}/guide/questions/{item_id}"): ("update_guide_question", ('survey_id', 'item_id')),
        ("delete", "/surveys/{survey_id}/guide/questions/{item_id}"): ("delete_guide_question", ('survey_id', 'item_id')),
    },
    (1, 8): {  # the reading tools of the editor and the coding help as requests (Ralf 2026-12-12: "Es sollte keinen
        # Unterschied in den Fähigkeiten zwischen REST und MCP geben")
        ("get", "/surveys/{survey_id}/items/{item_id}"): ("get_item", ('survey_id', 'item_id', 'lang')),
        ("get", "/surveys/{survey_id}/element-types"): ("list_element_types", ('survey_id',)),
        ("get", "/constructs"): ("list_constructs", ('query', 'limit')),
        ("get", "/surveys/{survey_id}/dummies"): ("dummy_progress", ('survey_id',)),
        ("get", "/surveys/{survey_id}/images/{asset_id}"): ("get_image", ('survey_id', 'asset_id')),
        ("get", "/constructs/{construct_key}/access"): ("construct_access", ('construct_key', 'survey_id')),
        ("get", "/surveys/{survey_id}/coding/columns"): ("list_coding_columns", ('survey_id',)),
        ("get", "/surveys/{survey_id}/coding/columns/{key}/scheme"): ("get_coding_scheme", ('survey_id', 'key')),
        ("get", "/surveys/{survey_id}/coding/columns/{key}/answers"): ("get_open_answers", ('survey_id', 'key', 'limit')),
        ("post", "/surveys/{survey_id}/coding/columns/{key}/suggestions"): ("suggest_codings", ('survey_id', 'key')),
        ("get", "/surveys/{survey_id}/coding/transcripts"): ("list_transcripts", ('survey_id',)),
        ("get", "/surveys/{survey_id}/codings/{project_id}/section"): ("get_transcript_section", ('survey_id', 'project_id', 'transcript', 'section')),
        ("post", "/surveys/{survey_id}/codings/{project_id}/suggestions"): ("suggest_passages", ('survey_id', 'project_id')),
    },
    (1, 9): {  # comments of test runs, duplicating, quotas (Ralf 2026-12-12, "wie empfohlen")
        ("delete", "/surveys/{survey_id}/quotas/{quota_id}"): ("delete_quota", ("survey_id", "quota_id")),
        ("get", "/surveys/{survey_id}/comments"): ("list_comments", ("survey_id", "status")),
        ("get", "/surveys/{survey_id}/quotas"): ("get_quotas", ("survey_id",)),
        ("patch", "/surveys/{survey_id}/comments/{comment_id}"): ("handle_comment", ("survey_id", "comment_id")),
        ("patch", "/surveys/{survey_id}/quotas/{quota_id}"): ("update_quota", ("survey_id", "quota_id")),
        ("post", "/surveys/{survey_id}/duplicate"): ("duplicate_survey", ("survey_id",)),
        ("post", "/surveys/{survey_id}/quotas"): ("add_quota", ("survey_id",)),
    },    (1, 10): {  # sample size planning and the market simulator (Ralf 2026-12-12, "wie empfohlen")
        ("get", "/planning/sample-size"): ("plan_sample_size", ("analysis", "solve", "effect", "power", "alpha", "groups", "df", "sizes", "design_effect", "subgroup_share")),
        ("post", "/surveys/{survey_id}/simulator/{item_id}"): ("simulate_market_shares", ("survey_id", "item_id")),
    },
    (1, 11): {  # the results report as PDF and webhooks (Ralf 2026-12-12, "wie empfohlen")
        ("delete", "/surveys/{survey_id}/webhooks/{webhook_id}"): ("delete_webhook", ("survey_id", "webhook_id")),
        ("get", "/surveys/{survey_id}/results/report.pdf"): ("data_access_api_report", ("survey_id", "lang")),
        ("get", "/surveys/{survey_id}/webhooks"): ("list_webhooks", ("survey_id",)),
        ("post", "/surveys/{survey_id}/webhooks"): ("add_webhook", ("survey_id",)),
    },
    (1, 12): {  # dashboards (Ralf 2026-12-12, "wie empfohlen")
        ("delete", "/surveys/{survey_id}/dashboards/{dashboard_id}"): ("delete_dashboard", ("survey_id", "dashboard_id")),
        ("get", "/surveys/{survey_id}/dashboards"): ("list_dashboards", ("survey_id",)),
        ("patch", "/surveys/{survey_id}/dashboards/{dashboard_id}"): ("update_dashboard", ("survey_id", "dashboard_id")),
        ("post", "/surveys/{survey_id}/dashboards"): ("add_dashboard", ("survey_id",)),
    },
    (1, 16): {  # the consent of a draft: duration, contact and text (concept "Einwilligung über MCP", Ralf 2026-12-14)
        ("patch", "/surveys/{survey_id}/consent"): ("update_consent", ("survey_id",)),
    },
    (1, 17): {  # cross tables with significance letters, also an MCP tool (decision E4.11, 2026-12-15)
        ("get", "/surveys/{survey_id}/results/crosstabs"): ("results_crosstabs", ("survey_id", "groups", "level")),
    },
    (1, 18): {  # the study plan, its pre-registrations and power simulations (concept "Studienplan über API und MCP")
        ("get", "/surveys/{survey_id}/plan"): ("get_study_plan", ("survey_id",)),
        ("get", "/surveys/{survey_id}/preregistrations"): ("list_preregistrations", ("survey_id",)),
        ("get", "/surveys/{survey_id}/preregistrations/{snapshot}"): ("preregistration_file", ("survey_id", "snapshot")),
        ("post", "/surveys/{survey_id}/plan/simulation"): ("start_power_simulation", ("survey_id",)),
    },
    (1, 19): {  # changing the study plan of a draft (same concept, E3 to E5)
        ("patch", "/surveys/{survey_id}/plan"): ("update_study_plan", ("survey_id",)),
        ("post", "/surveys/{survey_id}/plan/hypotheses"): ("add_hypothesis", ("survey_id",)),
        ("patch", "/surveys/{survey_id}/plan/hypotheses/{hid}"): ("update_hypothesis", ("survey_id", "hid")),
        ("delete", "/surveys/{survey_id}/plan/hypotheses/{hid}"): ("delete_hypothesis", ("survey_id", "hid")),
    },
    (1, 20): {  # the results of the hypotheses (same concept, E7)
        ("get", "/surveys/{survey_id}/results/hypotheses"): ("get_hypothesis_results", ("survey_id",)),
    },
    (1, 23): {  # "Vorhandene Texte auswerten": texts uploaded, analyses created (textauswertung-konzept.md, 2026-12-16)
        ("post", "/surveys/{survey_id}/interviews/texts"): ("text_upload", ("survey_id", "basis")),
        ("post", "/surveys/{survey_id}/codings"): ("coding_create", ("survey_id", "name", "question", "start")),
        ("post", "/surveys/{survey_id}/codings/qdc"): ("coding_create_qdc", ("survey_id", "name", "question")),
    },
    (1, 25): {  # own links, their groups and dashboards (concept "Teilnahmelinks und Gruppen über MCP", 2026-12-17)
        ("get", "/surveys/{survey_id}/participant-links"): ("list_participant_links", ("survey_id", "param")),
        ("post", "/surveys/{survey_id}/participant-links"): ("add_participant_links", ("survey_id",)),
        ("patch", "/surveys/{survey_id}/participant-links/names"): ("rename_participant_links", ("survey_id",)),
        ("post", "/surveys/{survey_id}/participant-links/groups"): ("save_link_group", ("survey_id",)),
        ("delete", "/surveys/{survey_id}/participant-links/{param}/groups/{code}"): ("delete_link_group",
                                                                                     ("survey_id", "param", "code")),
        ("patch", "/surveys/{survey_id}/participant-links/target"): ("set_link_target", ("survey_id",)),
        ("patch", "/surveys/{survey_id}/participant-links/limit"): ("set_link_limit", ("survey_id",)),
    },
    (1, 26): {  # the link "Stand für alle" (concept stand-fuer-alle, 2026-12-19)
        ("put", "/surveys/{survey_id}/participant-links/overview"): ("set_overview_link", ("survey_id",)),
    },
}


def _now(app):
    with app.test_request_context():
        return {(method, path): (api_spec._operation_id(spec.endpoint), tuple(p.name for p in spec.params))
                for path, method, spec in api_spec.operations(app)}


def test_every_route_of_the_interface_has_an_entry_and_every_entry_a_route(app):
    routes = {r.endpoint for r in app.url_map.iter_rules()
              if r.endpoint.startswith("api.") or r.endpoint.startswith("data_access.api_")}
    assert routes == set(DOCS), "a route of /api/v1 without @doc, or an entry of the registry without its route"


def test_version_1_only_adds(app):
    now = _now(app)
    for version, published in VERSIONS.items():
        for key, (operation, params) in published.items():
            assert key in now, f"{version}: {key} went away; that needs Deprecation, Sunset and a new major version"
            assert now[key][0] == operation, f"{key} changed its operationId"
            assert now[key][1][:len(params)] == params, f"{key} changed its parameters (only adding at the end)"
    assert set(now) == set().union(*(set(p) for p in VERSIONS.values())), \
        "a new request: add it to VERSIONS under the newest version and raise registry.VERSION"


def test_the_openapi_file_without_a_token(app):
    r = app.test_client().get("/api/v1/openapi.json")
    assert r.status_code == 200 and "Set-Cookie" not in r.headers
    spec = r.get_json()
    assert spec["openapi"] == "3.1.0" and spec["servers"][0]["url"].endswith("/api/v1")
    assert spec["paths"]["/openapi.json"]["get"]["security"] == []
    data = spec["paths"]["/surveys/{survey_id}/data"]["get"]
    assert data["x-scope"] == "data:read" and "202" in data["responses"] and "429" in data["responses"]
    assert data["responses"]["403"]["content"]["application/problem+json"]
    ids = [op["operationId"] for path in spec["paths"].values() for op in path.values()]
    assert len(ids) == len(set(ids)) == len(_now(app))


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_handbook_has_every_request_in_its_reference(app, lang):
    page = app.test_client().get("/docs/api", headers={"Accept-Language": lang}).get_data(as_text=True)
    assert "{api:reference}" not in page and ("Bereich" if lang == "de" else "Scope") in page
    for method, path in _now(app):
        assert f"{method.upper()} /api/v1{path}" in page, (lang, method, path)
