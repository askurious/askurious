"""The interviewers' own database role (prepared, off until INTERVIEWER_DB_USER is in the .env; Ralf 2026-12-01): the
containers with SIDE=interviewer get exactly the rights of app/interviewer_grants.py from the migration job, compose
and the isolation check keep everything as it was while the role is off, and a page of a link that needs a right
outside the list is caught (tests/helpers/interviewer_sql.py; tests/conftest.py checks tests/interview with it)."""
import json
import re
from pathlib import Path

import pytest

from app import interviewer_grants, participant_grants
from tests.helpers import interviewer_sql
from tests.platform.test_deploy_backup_logs import DOCKER, World, _write, needs_bash
from tests.platform.test_participant_grants import BASE, ROLES, _interpolate, _line, transition

RUN = "postgresql://askurious_run:run@db/askurious"
OWNER = "postgresql://askurious_app:app@db/askurious"
IV = "postgresql://askurious_interviewer:iv@db/askurious"
ON = dict(BASE, INTERVIEWER_DB_USER="askurious_interviewer", INTERVIEWER_DB_PASSWORD="iv")


# --- the list ----------------------------------------------------------------------------------------------------

def test_every_entry_names_a_table_its_rights_and_a_reason(app):
    from app import models  # noqa: F401
    from app.extensions import db

    every = set(db.metadata.tables) | {"alembic_version"}
    assert sorted(set(interviewer_grants.GRANTS) - every) == [], "tables that no longer exist"
    for table, (privileges, why) in interviewer_grants.GRANTS.items():
        assert privileges and len(why) > 20, table
        for privilege in privileges:
            m = re.fullmatch(r"(SELECT|INSERT|UPDATE|DELETE)(?: \(([a-z_, ]+)\))?", privilege)
            assert m, (table, privilege)
            if m.group(2):
                assert {c.strip() for c in m.group(2).split(",")} <= set(db.metadata.tables[table].columns.keys())
        assert "SELECT" in interviewer_grants.allowed(table), table  # RETURNING and WHERE need it with every write


def test_accounts_sign_in_and_the_other_survey_types_stay_closed():
    closed = ("user_login", "login_session", "passkey", "auth_token", "agent_token", "data_token", "ai_access",
              "access_log", "sign_in_orcid", "zenodo_connection", "coscine_connection", "account_job",
              "organisation", "organisation_member", "workgroup", "workgroup_member", "experiment_grant",
              "survey_invite", "contact_entry", "enrolment", "edit_step", "feedback")
    for table in closed:
        assert table not in interviewer_grants.GRANTS, table
    # what only a signed-in account touches on these pages is none of the role's rights
    assert not interviewer_sql.ACCOUNT & set(interviewer_grants.GRANTS)
    assert interviewer_grants.GRANTS["alembic_version"][0] == ("SELECT",)
    # the guide itself: only its own settings, never the owner, the status, the flow or the texts
    assert interviewer_grants.columns("survey", "UPDATE") == {"interview", "erase_code", "updated_at"}
    assert interviewer_grants.columns("interviewer_access", "UPDATE") == {"devices", "last_used_at", "hints_version"}
    assert "INSERT" not in interviewer_grants.allowed("survey") and "DELETE" not in interviewer_grants.allowed("survey")
    assert interviewer_grants.allowed("survey_member") == ("SELECT",) and interviewer_grants.allowed("user") == ("SELECT",)
    # the queues of the other containers as the participants' side has them: leave something, read nothing
    for table in ("mail_outbox", "background_job", "seal_entry", "seal_chain", "whisper_cancel", "erasure"):
        assert interviewer_grants.GRANTS[table][0] == participant_grants.GRANTS[table][0], table
    assert interviewer_grants.FUNCTIONS == {}


def test_the_start_check_names_what_the_role_must_not_have():
    tables = {(t, p) for kind, t, c, p in interviewer_grants.FORBIDDEN if kind == "table"}
    assert {("user_login", "SELECT"), ("login_session", "SELECT"), ("survey", "UPDATE"), ("survey", "DELETE")} <= tables
    for kind, table, column, privilege in interviewer_grants.FORBIDDEN:   # nothing the list itself grants
        if kind == "table":
            granted = [p for p in interviewer_grants.GRANTS.get(table, ((), ""))[0] if p == privilege]
            assert not granted, (table, privilege)
        else:
            assert column not in (interviewer_grants.columns(table, privilege) or ()), (table, column)
    startup = Path(__file__).resolve().parents[2].joinpath("app", "factory", "startup.py").read_text("utf-8")
    assert 'app.config.get("INTERVIEWER_ROLE_CHECK")' in startup and "SIDE=interviewer with INTERVIEWER_ROLE_CHECK" in startup


# --- the recorder ------------------------------------------------------------------------------------------------

def test_recorder_turns_statements_into_rights():
    assert interviewer_sql.pairs('SELECT response.id FROM response JOIN survey ON survey.id = response.survey_id') == {
        ("response", "SELECT"), ("survey", "SELECT")}
    # a participation is deleted with DELETE itself here, not through the participants' function
    found = interviewer_sql.pairs("DELETE FROM response WHERE response.id = ? AND response.version = ?")
    assert ("response", "DELETE") in found and not [p for _, p in found if "through" in p]
    found = interviewer_sql.pairs("UPDATE survey SET interview=?, updated_at=? WHERE survey.id = ?")
    assert {("survey", "UPDATE:interview"), ("survey", "UPDATE:updated_at")} <= found


def test_a_right_outside_the_list_is_reported():
    seen = {("response", "UPDATE"): {"interview_data.finish"}, ("user_login", "SELECT"): {"interviewer.start"},
            ("survey", "UPDATE:interview"): {"interview_offline.pack_new"}, ("survey", "UPDATE:status"): {"x.y"},
            ("survey_member", "INSERT"): {"x.z"}}
    assert interviewer_sql.violations(seen) == {("user_login", "SELECT"): ["interviewer.start"],
                                                ("survey", "UPDATE:status"): ["x.y"],
                                                ("survey_member", "INSERT"): ["x.z"]}


def test_the_pages_of_a_link_are_recorded_and_stay_within_the_list(app, client):
    """An interviewer's own pages, opened with the link and without a sign-in."""
    from tests.interview.test_interviewer_address import add, make, open_link

    code, _sid = make(app, client)
    key = add(client, code, "Anna Becker")
    interviewer_sql.start()
    try:
        c, _ = open_link(app, code, key)
        assert c.get(f"/i/{code}/interviews").status_code == 200
    finally:
        seen = interviewer_sql.stop()
    assert ("interviewer_access", "SELECT") in seen and ("survey", "SELECT") in seen
    assert interviewer_sql.violations(seen) == {}
    # other pages are none of the recorder's
    interviewer_sql.start()
    try:
        client.get("/dashboard/")
    finally:
        assert interviewer_sql.stop() == {}


# --- the migration job -------------------------------------------------------------------------------------------

def test_the_job_grants_the_list_like_the_participants():
    from app.schema_migrate import grant_interviewer, run

    for role in ("", "x; DROP TABLE survey", 'p"', "Interviewer"):
        with pytest.raises(ValueError, match="identifier"):
            grant_interviewer(role)
    with pytest.raises(ValueError, match="differ"):
        grant_interviewer("askurious_run", "askurious_run")
    with pytest.raises(ValueError, match="differ"):                       # never the participants' role
        grant_interviewer("askurious_participant", "askurious_run", "askurious_participant")
    with pytest.raises(ValueError, match="PostgreSQL"):
        run("sqlite://", interviewer_role="askurious_interviewer")
    text = Path(__file__).resolve().parents[2].joinpath("app", "schema_migrate.py").read_text("utf-8")
    body = text[text.index("def grant_interviewer"):text.index("# The keys of app/secrets_box.py")]
    assert "grant_participant(role, runtime_role, GRANTS, FUNCTIONS, participant_role)" in body
    assert 'os.environ.get("INTERVIEWER_ROLE") or None' in text


# --- compose -----------------------------------------------------------------------------------------------------

def test_off_the_containers_keep_the_runtime_role_and_on_they_use_their_own():
    runtime = _interpolate(_line(ROLES, "x-runtime: &runtime"), BASE)
    assert _interpolate(_line(ROLES, "x-interviewer-runtime: &interviewer-runtime"), BASE) == runtime
    # the start checks the role's rights only where the role is set
    assert _line(ROLES, "x-interviewer-runtime: &interviewer-runtime", "INTERVIEWER_ROLE_CHECK") == "${INTERVIEWER_DB_USER:+1}"
    assert _interpolate(_line(ROLES, "  migrate:", "INTERVIEWER_ROLE"), BASE) == ""
    assert _interpolate(_line(ROLES, "x-interviewer-runtime: &interviewer-runtime"), ON) == IV
    assert _interpolate(_line(ROLES, "  migrate:", "INTERVIEWER_ROLE"), ON) == "askurious_interviewer"
    assert "interviewer-a:\n    environment: *interviewer-runtime" in ROLES
    assert "interviewer-b:\n    environment: *interviewer-runtime" in ROLES
    # the others keep theirs
    assert _interpolate(_line(ROLES, "x-runtime: &runtime"), ON) == runtime
    assert _interpolate(_line(ROLES, "x-participant-runtime: &participant-runtime"), ON) == runtime


# --- isolation/transition.py -------------------------------------------------------------------------------------

def _controller(interviewer_url=RUN, role="", with_containers=True, participant_role=""):
    obj = transition.Transition.__new__(transition.Transition)
    env = lambda url: {"DATABASE_URL": url, "DATABASE_SCHEMA_MODE": "check"}  # noqa: E731
    obj.services = {"researcher": {"environment": env(RUN)}, "housekeeping": {"environment": env(RUN)},
                    "jobs": {"environment": env(RUN)}, "participant-a": {"environment": env(RUN)},
                    "participant-b": {"environment": env(RUN)}, "db": {}}
    if with_containers:
        obj.services["interviewer-a"] = {"environment": env(interviewer_url)}
        obj.services["interviewer-b"] = {"environment": env(interviewer_url)}
    job = {"DATABASE_URL": OWNER, "RUNTIME_ROLE": "askurious_run", "PARTICIPANT_ROLE": participant_role}
    if role is not None:
        job["INTERVIEWER_ROLE"] = role
    obj.jobs = {"migrate": {"environment": job}}
    obj.sql = []

    def compose(*args, **kw):
        obj.sql.append(args[-1])
        return json.dumps({"ok": True})

    obj.compose = compose
    return obj


@pytest.mark.parametrize("role", [None, ""])
@pytest.mark.parametrize("with_containers", [True, False])
def test_isolation_check_unchanged_while_off(role, with_containers):
    obj = _controller(role=role, with_containers=with_containers)
    obj.check_roles()
    assert len(obj.sql) == 1 and "askurious_interviewer" not in obj.sql[0]


def test_isolation_check_accepts_the_role_and_checks_its_rights():
    obj = _controller(IV, "askurious_interviewer")
    obj.check_roles()
    assert len(obj.sql) == 2 and "'askurious_interviewer'" in obj.sql[1] and "'askurious_interviewer'" not in obj.sql[0]
    sql = obj.sql[1]
    assert "TRUNCATE" in sql and "alembic_version" in sql
    assert "has_table_privilege('askurious_interviewer','public.coding_event','INSERT')" in sql
    for table in ("user_login", "login_session", "organisation", "access_log"):
        assert f"NOT has_table_privilege('askurious_interviewer','public.{table}','SELECT,INSERT,UPDATE,DELETE')" in sql
    # the sample is of the list
    granted, closed = transition.INTERVIEWER_SAMPLE
    for table, privilege in granted:
        assert privilege in interviewer_grants.allowed(table)
    assert not set(closed) & set(interviewer_grants.GRANTS)


@pytest.mark.parametrize("interviewer_url, role, participant_role", [
    (IV, "", ""),                                       # the containers on a role the job does not grant
    (RUN, "askurious_interviewer", ""),                 # granted, but the containers still on the runtime role
    (IV, "askurious_run", ""),                          # the role is the runtime role
    (IV, "askurious_app", ""),                          # the role is the owner
    ("postgresql://askurious_interviewer:iv@db/other", "askurious_interviewer", ""),   # another database
    ("postgresql://askurious_participant:p@db/askurious", "askurious_participant", "askurious_participant"),  # the participants'
])
def test_isolation_check_refuses_half_or_crossed_configuration(interviewer_url, role, participant_role):
    obj = _controller(interviewer_url, role, participant_role=participant_role)
    if participant_role:
        obj.services["participant-a"]["environment"]["DATABASE_URL"] = interviewer_url
        obj.services["participant-b"]["environment"]["DATABASE_URL"] = interviewer_url
    with pytest.raises(transition.Refused):
        obj.check_roles()


def test_isolation_check_refuses_a_role_without_its_rights():
    obj = _controller(IV, "askurious_interviewer")
    answers = iter([json.dumps({"ok": True}), json.dumps({"role": True, "closed": False})])
    obj.compose = lambda *a, **kw: next(answers)
    with pytest.raises(transition.Refused):
        obj.check_roles()


# --- restart.sh and the role script ------------------------------------------------------------------------------

@needs_bash
@pytest.mark.parametrize("env, message", [
    ("INTERVIEWER_DB_USER=askurious_interviewer\n", "both or neither"),
    ("INTERVIEWER_DB_USER=askurious_interviewer\nINTERVIEWER_DB_PASSWORD=abc\n", "needs DB_ISOLATION=1"),
])
def test_restart_refuses_a_half_switched_role(tmp_path, env, message):
    w = World(tmp_path)
    folder = w.repo / "deploy/docker"
    _write(str(folder / ".env"), env)
    out = w.run("--no-build", script=str(folder / "restart.sh"), AS_SERVER="1", FAKE_PARTICIPANTS="1",
                FAKE_DB_VERSION="0059")
    assert out.returncode != 0 and message in out.stderr, out.stdout + out.stderr
    assert "up -d" not in (w.text("docker.log") or "")


def test_the_role_script_takes_the_interviewers_role_too():
    text = Path(DOCKER, "participant-db-role.sh").read_text("utf-8")
    assert "--interviewer" in text and "KIND=interviewer; VAR=INTERVIEWER" in text and "ROLE=${database}_$KIND" in text
    assert '"${VAR}_DB_USER=$ROLE" "${VAR}_DB_PASSWORD=$pw"' in text
    assert not re.search(r"echo[^\n]*\$pw", text)
    restart = Path(DOCKER, "restart.sh").read_text("utf-8")
    assert "check_interviewer_role\n" in restart and 'the profile \\"interviewer\\" is off: its containers do not run' in restart
