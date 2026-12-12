"""The move of the database to a new major release of PostgreSQL (deploy/docker/pg-major.sh, Ralf 2026-11-30).

The official image of PostgreSQL 18 refuses to start on the mount of before (/var/lib/postgresql/data) and cannot
read the files of 17, so the data move into a volume of their own. Until that evening nothing may change for the
server: compose.yaml renders the database as before while the .env has no DB_VOLUME and DB_DATA_PATH. The script is
played through with a stand-in for docker; with real containers it ran in the rehearsal of 2026-11-30 (17.12 to
18.7, where the comparison found what pg_dumpall leaves behind: the rights on the databases postgres and template1
and a password that was taken away)."""
import os
import re
import stat

import pytest

from tests.helpers import bounded_run
from tests.platform.test_deploy_backup_logs import BASH, BASH_SLOW, needs_bash

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCKER = os.path.join(HERE, "deploy", "docker")
IMAGE = "postgres:18.7@sha256:" + "a" * 64


def _read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as handle:
        return handle.read()


def test_compose_renders_the_database_as_before_without_the_new_lines():
    """A server whose .env names neither DB_VOLUME nor DB_DATA_PATH keeps volume, path and image: a changed db
    service would be refused by the isolation check of every deploy (isolation/transition.py)."""
    compose = _read("deploy", "docker", "compose.yaml")
    assert "image: ${DB_IMAGE:-postgres:17}" in compose
    assert "      - ${DB_VOLUME:-pgdata}:${DB_DATA_PATH:-/var/lib/postgresql/data}\n" in compose
    assert "pgdata:/var/lib/postgresql/data" not in compose.replace("${DB_VOLUME:-pgdata}:${DB_DATA_PATH:-", "")
    volumes = compose.split("\nvolumes:\n", 1)[1].split("\nnetworks:\n", 1)[0]
    declared = set(re.findall(r"^  ([a-z0-9-]+):", volumes, re.M))
    assert {"pgdata", "pgdata18"} <= declared


def test_a_new_server_starts_on_18_and_one_without_the_lines_stays_on_17():
    """askurious.de moved on 2026-11-30. The defaults of compose.yaml stay at 17 and the old path: a server that
    did not move yet would otherwise get an image that refuses its data. A new .env names 18 and its place."""
    deploy = _read("deploy", "docker", "deploy-docker.sh")
    new_env = deploy.split("cat > $ENV_DIR/.env <<EOF\n", 1)[1].split("\nEOF\n", 1)[0]
    assert "DB_IMAGE=postgres:18\nDB_VOLUME=pgdata18\nDB_DATA_PATH=/var/lib/postgresql\n" in new_env
    assert "image: ${DB_IMAGE:-postgres:17}" in _read("deploy", "docker", "compose.yaml")


def test_restart_refuses_another_major_release_in_the_maintenance_window():
    """DB_IMAGE set to 18 by hand would stop the database in the next maintenance window (the image refuses the
    mount): restart.sh compares the image's release with the running server's before it touches anything."""
    restart = _read("deploy", "docker", "restart.sh")
    assert "check_db_major() {" in restart and "./pg-major.sh move" in restart
    assert restart.index("\ncheck_db_major\n") < restart.index('mkdir "$RESTART_LOCK"')
    assert '[ "${ISOLATION_MAINTENANCE:-}" = 1 ] || return 0' in restart


def test_the_comparison_never_holds_a_password_hash():
    script = _read("deploy", "docker", "pg-major.sh")
    assert "md5(coalesce(rolpassword, '-'))" in script
    assert script.count("rolpassword") == 2  # the md5 above, and "IS NULL" for a password that was taken away


def test_an_index_is_compared_by_what_it_is_not_by_its_text():
    """The rehearsal on the server stopped at uq_background_job_open (2026-11-30): PostgreSQL writes the condition
    state IN ('waiting', 'running') differently once the index was read in again, also from 17 to 17."""
    script = _read("deploy", "docker", "pg-major.sh")
    assert "indexdef)" not in script.replace("pg_get_indexdef(i.indexrelid, k, true)", "")
    assert "i.indisunique, i.indisprimary, am.amname" in script and "i.indpred IS NOT NULL" in script


# --- played through with a stand-in for docker -----------------------------------------------------------------------

FAKE_DOCKER = r"""#!/usr/bin/env bash
# a stand-in for docker: logs every call, answers what pg-major.sh asks
S="$FAKE_STATE"
echo "$*" >> "$S/docker.log"
major() { cat "$S/major"; }
case "$*" in
  "compose config --quiet") ;;
  "compose config --volumes")  # as compose: only the volumes a service uses, so pgdata18 only when DB_VOLUME names it
    printf '%s\ninstance\n' "${DB_VOLUME:-pgdata}" ;;
  "compose version --short") echo 2.40.0 ;;
  "compose ps -q db") echo dbid ;;
  "compose ps --services --status running") 
    printf 'db\nnginx\nresearcher\nparticipant-a\nparticipant-b\nstatus\ntranscribe\ncompute\njobs\nhousekeeping\n' ;;
  "compose stop "*|"compose start "*) ;;
  "compose up -d --no-deps --wait db")
    [ -z "${FAKE_UP_FAILS:-}" ] || ! grep -q '^DB_IMAGE=postgres:18' .env || exit 1
    if grep -q '^DB_IMAGE=postgres:18' .env; then echo 18 > "$S/major"; else echo 17 > "$S/major"; fi ;;
  "compose exec -T db pg_dumpall "*) echo "-- dump" ;;
  "compose exec -T db psql "*)
    case "$*" in
      *server_version_num*) major ;;
      *pg_database_size*) echo 1000 ;;
      *"ORDER BY datname <> 'askurious'"*) echo askurious ;;
      *"datname = 'template0'"*) echo "UTF8 en_US.utf8 en_US.utf8" ;;
      *pg_stat_activity*) echo "${FAKE_CONNECTIONS:-0}" ;;
      *"SELECT statement FROM"*) echo "ALTER ROLE askurious PASSWORD NULL;" ;;
      *"-f -")  # the questions of the comparison: about the cluster, or about one database
        if grep -q pg_authid; then printf 'role|askurious|t\nfile-setting|max_wal_size|1024\n'
        else printf 'rows|public|response|42\n'; fi ;;
    esac ;;
  "exec -i proj-pg-major psql -U askurious -d postgres -X -q") cat > "$S/restored.sql" ;;
  "exec -i proj-pg-major psql "*"-f -")
    cat > "$S/asked.sql"; cat "$S/asked.sql" >> "$S/new.sql"
    case "$*" in
      *"-q -f -") ;;
      *) if grep -q pg_authid "$S/asked.sql"; then
           printf 'role|askurious|t\nfile-setting|max_wal_size|1024\nfile-setting|autovacuum_worker_slots|16\n'
         else printf 'rows|public|response|%s\n' "${FAKE_NEW_ROWS:-42}"; fi ;;
    esac ;;
  "exec proj-pg-major psql "*) echo on ;;
  "inspect -f "*) echo proj ;;
  "image inspect -f "*) case "$*" in *postgres:17*) echo PG_MAJOR=17 ;; *) echo PG_MAJOR=18 ;; esac ;;
  "image inspect "*) ;;
  "info -f "*) echo /tmp ;;
  "volume inspect "*) [ -e "$S/volume-${3}" ]; exit $? ;;
  "volume create "*) for last; do :; done; touch "$S/volume-$last" ;;
  "volume rm "*) rm -f "$S/volume-$3" ;;
  "ps -q -f "*) echo tmpid ;;
esac
exit 0
"""


class Server:
    def __init__(self, tmp_path, env=""):
        self.home = tmp_path / "home"
        self.state = tmp_path / "state"
        self.docker = tmp_path / "code" / "deploy" / "docker"
        for folder in (self.home, self.state, self.docker, tmp_path / "bin", tmp_path / "code" / "app"):
            folder.mkdir(parents=True)
        (self.state / "major").write_text("17\n")
        (self.state / "volume-proj_pgdata").write_text("")
        self._script(tmp_path / "bin" / "docker", FAKE_DOCKER)
        for name in ("pg-major.sh", "compose-env.sh"):
            self._script(self.docker / name, _read("deploy", "docker", name))
        for name in ("backup.sh", "wartung.sh", "alarm.sh"):
            self._script(self.docker / name, f'#!/usr/bin/env bash\necho "{name} $*" >> "$FAKE_STATE/docker.log"\n')
        self._script(self.docker / "restart.sh", '#!/usr/bin/env bash\n'
                     'echo "restart.sh $* maintenance=${ISOLATION_MAINTENANCE:-} skip=${SKIP_BACKUP:-} '
                     'lock=$([ -d "$HOME/askurious-env/restart.lock" ] && echo held || echo free)" >> "$FAKE_STATE/docker.log"\n'
                     'exit "${FAKE_RESTART_EXIT:-0}"\n')
        (self.docker / ".env").write_bytes(("POSTGRES_PASSWORD=secret\nSECRET_KEY=k\n" + env).encode())
        self.path = str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", "")

    @staticmethod
    def _script(path, text):
        path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def run(self, *args, **env):
        environment = dict(os.environ, HOME=str(self.home), PATH=self.path, FAKE_STATE=str(self.state), **env)
        for name in ("DB_IMAGE", "DB_VOLUME", "DB_DATA_PATH", "DB_ISOLATION", "COMPOSE_FILE", "POSTGRES_PASSWORD"):
            environment.pop(name, None)
        # BASH: Git's bash on Windows; a plain "bash" there is WSL's, with the real docker and without this PATH
        return bounded_run.run([BASH, "pg-major.sh", *args], timeout=120 * BASH_SLOW, cwd=str(self.docker),
                               env=environment, text=True)

    def log(self):
        path = self.state / "docker.log"
        return path.read_text() if path.exists() else ""

    def env(self):
        return (self.docker / ".env").read_text()

    def before(self):
        return self.home / "askurious-env" / "pg-major-before.env"


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)


@needs_bash
@pytest.mark.parametrize("args", [(), ("move",), ("move", "postgres:18; id"), ("move", "$(id)"), ("back",),
                                  ("probe", "postgres 18")])
def test_what_is_not_an_image_or_lacks_its_word_changes_nothing(server, args):
    out = server.run(*args)
    assert out.returncode != 0
    assert "compose stop" not in server.log() and "wartung.sh" not in server.log()
    assert "DB_IMAGE" not in server.env() and not server.before().exists()


@needs_bash
def test_the_same_major_release_is_not_a_move(server):
    out = server.run("move", "postgres:17.13")
    assert out.returncode != 0 and "nothing to move" in out.stderr
    assert "backup.sh" not in server.log() and "compose stop" not in server.log()


@needs_bash
def test_check_only_reads(server):
    out = server.run("check", IMAGE)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "PostgreSQL 17" in out.stdout and "volume proj_pgdata18 at /var/lib/postgresql" in out.stdout
    log = server.log()
    for word in ("compose stop", "compose up", "volume create", "run -d", "backup.sh", "wartung.sh"):
        assert word not in log
    assert "DB_IMAGE" not in server.env()


@needs_bash
def test_probe_copies_into_a_container_and_volume_that_go_again(server):
    out = server.run("probe", IMAGE)
    assert out.returncode == 0, out.stdout + out.stderr
    log = server.log()
    assert "--network none" in log and "proj_pg-major-probe:/var/lib/postgresql " in log
    assert "volume rm proj_pg-major-probe" in log and "rm -f -v proj-pg-major" in log
    for word in ("compose stop", "compose up", "backup.sh", "wartung.sh", "restart.sh"):
        assert word not in log
    assert "DB_IMAGE" not in server.env() and not (server.state / "volume-proj_pgdata18").exists()


@needs_bash
def test_the_move_in_its_order(server):
    out = server.run("move", IMAGE)
    assert out.returncode == 0, out.stdout + out.stderr
    log = server.log()
    order = ["backup.sh", "wartung.sh an alle 120 Datenbank-Umzug",
             "compose stop researcher participant-a participant-b jobs housekeeping",
             "volume create", "run -d --name proj-pg-major --network none", "compose exec -T db pg_dumpall -U askurious",
             "vacuumdb", "stop -t 300 proj-pg-major", "compose up -d --no-deps --wait db",
             "restart.sh --no-build maintenance=1 skip=1 lock=free", "wartung.sh aus alle"]
    places = [log.index(step) for step in order]
    assert places == sorted(places), log
    # nginx (the maintenance page), the status page, the database itself, the transcription service and the Rechenknecht are not stopped
    stopped = re.search(r"^compose stop (.*)$", log, re.M).group(1).split()
    assert stopped == ["researcher", "participant-a", "participant-b", "jobs", "housekeeping"]
    # the new cluster: one mount at /var/lib/postgresql, the old server's encoding and locale, the volume as
    # compose would label it; the password goes by the environment, never on the command line
    run = re.search(r"^run -d .*$", log, re.M).group(0)
    assert "-v proj_pgdata18:/var/lib/postgresql " in run and "secret" not in log
    assert "--encoding=UTF8 --lc-collate=en_US.utf8 --lc-ctype=en_US.utf8" in run
    assert "--label com.docker.compose.project=proj --label com.docker.compose.volume=pgdata18" in log
    # what pg_dumpall leaves behind went into the new server
    assert "ALTER ROLE askurious PASSWORD NULL;" in (server.state / "new.sql").read_text()
    assert server.env().endswith(f"DB_IMAGE={IMAGE}\nDB_VOLUME=pgdata18\nDB_DATA_PATH=/var/lib/postgresql\n")
    assert server.env().startswith("POSTGRES_PASSWORD=secret\nSECRET_KEY=k\n")
    assert server.before().read_text() == "DB_IMAGE=\nDB_VOLUME=\nDB_DATA_PATH=\n"
    assert (server.state / "volume-proj_pgdata").exists()          # the old volume: never removed
    assert "volume rm" not in log
    assert not (server.home / "askurious-env" / "restart.lock").exists()


@needs_bash
def test_a_copy_that_differs_stops_before_the_switch_and_puts_everything_back(server):
    out = server.run("move", IMAGE, FAKE_NEW_ROWS="41")
    assert out.returncode != 0 and "the copy differs" in out.stderr and "rows|public|response|41" in out.stderr
    log = server.log()
    assert "compose up" not in log and "restart.sh" not in log
    assert log.index("compose stop researcher") < log.index("compose start researcher participant-a participant-b jobs housekeeping")
    assert "volume rm proj_pgdata18" in log and "wartung.sh aus alle" in log
    assert "alarm.sh Database move stopped before the switch" in log
    assert "DB_IMAGE" not in server.env() and not server.before().exists()
    assert not (server.home / "askurious-env" / "restart.lock").exists()
    assert (server.state / "volume-proj_pgdata").exists()


@needs_bash
def test_open_connections_stop_the_move(server):
    out = server.run("move", IMAGE, FAKE_CONNECTIONS="2")
    assert out.returncode != 0 and "2 connections" in out.stderr
    log = server.log()
    assert "run -d" not in log and "compose start researcher" in log and "DB_IMAGE" not in server.env()


@needs_bash
def test_a_database_that_does_not_start_on_the_new_volume_goes_back_by_itself(server):
    out = server.run("move", IMAGE, FAKE_UP_FAILS="1")
    assert out.returncode != 0 and "Going back to the old one" in out.stderr
    log = server.log()
    assert log.count("compose up -d --no-deps --wait db") == 2
    assert "compose start researcher participant-a participant-b jobs housekeeping" in log and "restart.sh" not in log
    assert "DB_IMAGE" not in server.env() and not server.before().exists()
    assert (server.state / "major").read_text().strip() == "17"


@needs_bash
def test_a_restart_that_stops_says_how_to_go_on_and_back(server):
    out = server.run("move", IMAGE, FAKE_RESTART_EXIT="1")
    assert out.returncode != 0
    assert "ISOLATION_MAINTENANCE=1 ./restart.sh --no-build" in out.stderr and "pg-major.sh back" in out.stderr
    assert f"DB_IMAGE={IMAGE}" in server.env() and server.before().exists()      # moved and compared: stays moved
    assert "compose start" not in server.log()


@needs_bash
def test_a_lock_of_a_running_restart_stops_the_move(server):
    (server.home / "askurious-env" / "restart.lock").mkdir(parents=True)
    out = server.run("move", IMAGE)
    assert out.returncode != 0 and "restart.lock" in out.stderr
    assert "backup.sh" not in server.log()
    assert (server.home / "askurious-env" / "restart.lock").exists()             # not ours: left alone


@needs_bash
def test_a_volume_left_by_an_earlier_move_stops_before_anything_is_touched(server):
    (server.state / "volume-proj_pgdata18").write_text("")
    out = server.run("move", IMAGE)
    assert out.returncode != 0 and "proj_pgdata18 is there already" in out.stderr
    log = server.log()
    assert "backup.sh" not in log and "wartung.sh" not in log and "compose stop" not in log
    assert (server.state / "volume-proj_pgdata18").exists()                      # not ours to remove


@needs_bash
def test_back_takes_the_lines_of_before_and_needs_its_word(tmp_path):
    server = Server(tmp_path, env="DB_IMAGE=postgres:17.12@sha256:" + "b" * 64 + "\n")
    assert server.run("move", IMAGE).returncode == 0
    assert server.before().read_text() == "DB_IMAGE=postgres:17.12@sha256:" + "b" * 64 + "\nDB_VOLUME=\nDB_DATA_PATH=\n"
    assert server.run("back").returncode != 0 and f"DB_IMAGE={IMAGE}" in server.env()
    out = server.run("back", "--lose-everything-since-the-move")
    assert out.returncode == 0, out.stdout + out.stderr
    env = server.env()
    assert "DB_IMAGE=postgres:17.12@sha256:" + "b" * 64 in env and "DB_VOLUME" not in env and "DB_DATA_PATH" not in env
    assert not server.before().exists() and (server.state / "major").read_text().strip() == "17"
    assert server.log().count("restart.sh --no-build maintenance=1 skip=1 lock=free") == 2
