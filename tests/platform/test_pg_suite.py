"""The run of the whole suite against PostgreSQL before a deploy with a new migration (tools/pg_suite.py, the step
in deploy/docker/deploy-docker.sh; architecture review 2026-11-29, E10): when it is needed, which image the container
takes, how it is started, and that the deploy runs it only then and stops when it is red. The deploy script is played
through with the stand-ins of test_deploy_backup_logs.py."""
import importlib.util
import os

import pytest

from tests.helpers import green_runs
from tests.platform.test_deploy_backup_logs import FAKE_DOCKER, _server_from_before, _write, needs_bash, world  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="module")
def pg_suite():
    spec = importlib.util.spec_from_file_location("pg_suite", os.path.join(ROOT, "tools", "pg_suite.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migration(folder, revision, down):
    _write(str(folder / "migrations" / "versions" / f"{revision}_step.py"),
           f'"""step"""\nrevision = "{revision}"\ndown_revision = {down!r}\nROLLING = True\n\n\ndef upgrade():\n    pass\n')


def test_the_newest_migration_is_the_one_nothing_follows(pg_suite, tmp_path):
    _migration(tmp_path, "0001", None)
    _migration(tmp_path, "0002", "0001")
    _migration(tmp_path, "0003", "0002")
    assert pg_suite.heads(tmp_path) == {"0003"}
    _write(str(tmp_path / "migrations" / "versions" / "0004_typed.py"),
           'revision: str = "0004"\ndown_revision: str | None = "0003"\n')
    assert pg_suite.heads(tmp_path) == {"0004"}
    assert len(pg_suite.heads(ROOT)) == 1  # the migrations of the code have one end


def test_the_run_is_needed_only_for_a_migration_the_server_lacks(pg_suite, tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_GREEN_DIR", str(tmp_path / "plain"))
    _migration(tmp_path, "0001", None)
    _migration(tmp_path, "0002", "0001")
    seen = []
    monkeypatch.setattr(green_runs, "found", lambda root: seen.append(os.environ["TEST_GREEN_DIR"]) or None)
    assert pg_suite.needed("0002", tmp_path) is False and seen == []   # the server has the newest: no run
    assert pg_suite.needed("0001", tmp_path) is True                   # the deploy brings 0002
    assert pg_suite.needed("", tmp_path) is True                       # a new server
    # the marks of the runs against PostgreSQL lie beside those of the plain runs, and the plain ones do not count
    assert seen == [str(tmp_path / "plain") + "-postgres"] * 2
    assert os.environ["TEST_GREEN_DIR"] == str(tmp_path / "plain")
    monkeypatch.setattr(green_runs, "found", lambda root: {"passed": 9000})
    assert pg_suite.needed("0001", tmp_path) is False                  # this state already ran green there


def test_the_image_is_the_servers_or_the_default_of_compose(pg_suite):
    assert pg_suite.image(ROOT, {}) == "postgres:17"
    assert pg_suite.image(ROOT, {"DB_IMAGE": "postgres:17.12"}) == "postgres:17.12"
    pinned = "postgres:17.12@sha256:" + "a" * 64
    assert pg_suite.image(ROOT, {"PG_SUITE_IMAGE": pinned, "DB_IMAGE": "postgres:16"}) == pinned
    assert pg_suite.image(ROOT, {"PG_SUITE_IMAGE": ""}) == "postgres:17"
    for bad in ("postgres:17; rm -rf ~", "$(id)", "-v /:/host postgres", "a b"):
        with pytest.raises(ValueError):
            pg_suite.image(ROOT, {"PG_SUITE_IMAGE": bad})


def test_the_container_lives_for_one_run_and_listens_only_here(pg_suite):
    command = pg_suite.start_command("askurious-pgsuite-1", "postgres:17", "secret")
    assert command[:4] == ["docker", "run", "-d", "--rm"]
    assert command[command.index("-p") + 1] == "127.0.0.1::5432"       # this machine only, a free port
    assert "-v" not in command and "--volume" not in command           # its data stays inside it
    assert command[command.index("postgres:17") + 1] == "postgres" and "fsync=off" in command


def test_the_line_for_wsl_runs_the_script_in_a_copy_and_removes_it(pg_suite):
    line = pg_suite.wsl_command("/tmp/askurious-pg-7", "/mnt/e/t/a.tar", 4, "postgres:17")
    assert line.startswith("rm -rf /tmp/askurious-pg-7 && mkdir -p /tmp/askurious-pg-7 && tar -xf '/mnt/e/t/a.tar'")
    assert "PG_SUITE_IMAGE=postgres:17 " in line and "tools/pg_suite.py --here -n 4;" in line
    assert "TEST_SLOTS=0" in line                                      # the place is held on Windows
    assert line.endswith("status=$?; cd /; rm -rf /tmp/askurious-pg-7; exit $status")


def test_main_says_whether_the_run_is_needed(pg_suite, monkeypatch, capsys):
    monkeypatch.setattr(pg_suite, "needed", lambda current: current != "0131")
    assert pg_suite.main(["--needed", "0131"]) == 1
    assert pg_suite.main(["--needed", "0130"]) == 0 and "0130" in capsys.readouterr().out
    assert pg_suite.main(["--needed"]) == 0


def _python(world, calls, needed):
    """A stand-in for the Python of the tests: notes its calls; --needed answers as asked, the run is red if wanted.
    The code brings two migrations, the second one compatible with the old code."""
    for revision, down in (("0130", None), ("0131", "0130")):
        _migration(world.repo, revision, down)
    world.commit("with migrations", push=True)
    _write(str(world.repo / ".venv" / "bin" / "python"),
           '#!/usr/bin/env bash\n'
           f'echo "${{PG_SUITE_IMAGE-unset}} $*" >> "{calls.as_posix()}"\n'
           f'case "$*" in *"pg_suite.py --needed"*) exit {0 if needed else 1} ;; '
           '*pg_suite.py*) exit "${FAKE_PG_RED:-0}" ;; esac\n', 0o755)


@needs_bash
def test_a_deploy_without_a_new_migration_does_not_run_against_postgresql(world):
    _server_from_before(world)
    calls = world.tmp / "calls.txt"
    _python(world, calls, needed=False)
    out = world.run(SKIP_TESTS="", FAKE_DB_VERSION="0131")
    assert out.returncode == 0, out.stdout + out.stderr
    lines = [line for line in calls.read_text(encoding="utf-8").splitlines() if "pg_suite.py" in line]
    assert len(lines) == 1 and lines[0].endswith("pg_suite.py --needed 0131")
    assert "against PostgreSQL" not in out.stdout


@needs_bash
def test_a_deploy_with_a_new_migration_runs_against_the_servers_image_first(world):
    _server_from_before(world)
    calls = world.tmp / "calls.txt"
    _python(world, calls, needed=True)
    _write(str(world.bin / "docker"), FAKE_DOCKER.replace(
        'case "$*" in', 'case "$*" in\n  "compose ps -q db") echo dbid ;;\n'
        '  "inspect -f {{.Config.Image}} dbid") echo postgres:17.12@sha256:abc ;;', 1), 0o755)
    # (a run of these tests through pg_suite.py has the variable set: the deploy would take it before the server's)
    out = world.run(SKIP_TESTS="", FAKE_DB_VERSION="0130", FAKE_PG_RED="1", PG_SUITE_IMAGE="")
    assert out.returncode != 0 and "Tests against PostgreSQL failed, not deploying." in out.stdout
    assert world.text("askurious", "app", "deployed_at.txt") == "before\n" and not world.path("askurious.new").exists()
    lines = [line for line in calls.read_text(encoding="utf-8").splitlines() if "pg_suite.py" in line]
    assert lines[0].endswith("pg_suite.py --needed 0130")
    assert lines[1].startswith("postgres:17.12@sha256:abc ") and lines[1].endswith("pg_suite.py -n 4")
    out = world.run(SKIP_TESTS="", FAKE_DB_VERSION="0130", PG_SUITE_IMAGE="")  # green: the deploy goes on
    assert out.returncode == 0, out.stdout + out.stderr
    assert world.text("askurious", "app", "deployed_at.txt") != "before\n"


@needs_bash
def test_skipped_tests_skip_the_run_against_postgresql_too(world):
    _server_from_before(world)
    calls = world.tmp / "calls.txt"
    _python(world, calls, needed=True)
    out = world.run(FAKE_DB_VERSION="0130")                            # SKIP_TESTS=1 with its reason
    assert out.returncode == 0, out.stdout + out.stderr
    assert not calls.exists()
