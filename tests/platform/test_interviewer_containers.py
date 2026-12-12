"""The interviewers' own name on the server (INTERVIEWER_HOST, e.g. interview.askurious.de; app/hosts.py): two
containers of their own behind nginx (deploy/docker/compose.yaml, profile "interviewer"), restarted one after the other
like the participants', with a maintenance page of their own and their rows on the status page. Without the name in
the .env nothing of it exists: no containers, no server block, no checks."""
import os
import re

import pytest

from tests import nginx_conf
from tests.helpers import bounded_run
from tests.platform.test_deploy_backup_logs import BASH, BASH_SLOW, needs_bash
from tests.platform.test_restore_operation import _restart_world

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCKER = os.path.join(HERE, "deploy", "docker")
HOST = "interview.askurious.de"


def _read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
        return f.read()


COMPOSE = _read("deploy", "docker", "compose.yaml")


def _service(name):
    body = COMPOSE[COMPOSE.index(f"\n  {name}:"):]
    return body[:re.search(r"\n  [\w-]+:", body[1:]).start() + 1]


# --- compose -----------------------------------------------------------------------------------------------------

def test_two_containers_only_with_the_profile_and_as_their_own_side():
    block = _service("interviewer-a")
    assert "  interviewer-a: &interviewer\n" in COMPOSE and "  interviewer-b: *interviewer\n" in COMPOSE
    assert 'profiles: ["interviewer"]' in block and "SIDE: interviewer" in block
    assert "stop_grace_period: 65s" in block and '"--graceful-timeout", "60"' in block
    # their address comes from the one line of the .env, for every container that writes their links
    fixed = COMPOSE[COMPOSE.index("x-app-fixed:"):]
    assert "INTERVIEWER_BASE_URL: ${INTERVIEWER_HOST:+https://}${INTERVIEWER_HOST:-}" in fixed[:fixed.index("\n\n")]


def test_they_get_no_secret_of_the_researchers_side():
    """Whisper and what opens the interviews' data, nothing of sign-in, mail, Zenodo, the platform's AI, the
    Rechenknecht or the researchers' sessions."""
    block = _service("interviewer-a")
    assert "*interviewer-secrets" in block and "*researcher-secrets" not in block and "*app-secrets" not in block
    secrets = COMPOSE[COMPOSE.index("x-interviewer-secrets:"):]
    secrets = secrets[:secrets.index("\n\n")]
    assert "TRANSCRIBE_TOKEN:" in secrets and "SECRET_KEY:" in secrets
    for name in ("ORCID", "MAIL_PASSWORD", "ZENODO", "OPENAI", "RESEARCHER_SESSION_KEY", "COMPUTE_SECRET", "CRON_KEY",
                 "SLACK_SIGNING_SECRET", "\n  TOKEN_KEY:", "\n  TOKEN_KEY_FALLBACKS:"):
        assert name not in secrets, name


def test_isolated_they_share_no_network_with_the_researchers_container():
    text = _read("deploy", "docker", "isolation", "networks.yaml")
    assert "  interviewer-a:\n    networks: !override {interviewer-front: {}, interviewer-back: {}, interviewer-transcribe: {}}" in text
    assert "  interviewer-b:\n    networks: !override {interviewer-front: {}, interviewer-back: {}, interviewer-transcribe: {}}" in text
    assert "  interviewer-transcribe: {internal: true}" in text
    assert ("  transcribe:\n    networks: !override {transcribe-net: {aliases: [whisper]}, "
            "interviewer-transcribe: {aliases: [whisper]}}") in text
    roles = _read("deploy", "docker", "isolation", "roles.yaml")
    assert re.search(r"  interviewer-a:\n    environment: \*interviewer-runtime\n  interviewer-b:\n"
                     r"    environment: \*interviewer-runtime", roles)


# --- nginx -------------------------------------------------------------------------------------------------------

@needs_bash
def test_without_the_name_nginx_has_no_such_server(tmp_path):
    conf, names, _ = nginx_conf.servers(tmp_path)
    assert "interviewer" not in conf and HOST not in names


@needs_bash
def test_the_name_lets_through_only_the_pages_a_link_opens(tmp_path):
    conf = nginx_conf.render(tmp_path, INTERVIEWER_HOST=HOST)
    block = nginx_conf.server_blocks(conf)[HOST]
    assert f"ssl_certificate     /etc/nginx/certs/{HOST}/fullchain.pem;" in block
    assert "location ^~ /i/ { limit_req zone=ask_pages burst=2000 nodelay; proxy_pass http://interviewer; }" in block
    assert "location ^~ /guide/ { limit_req zone=ask_pages burst=2000 nodelay; proxy_pass http://interviewer; }" in block
    assert "location ^~ /guide/internal/ { return 404; }" in block
    # never the researchers' or the participants' containers, and nothing else of the app
    assert "researcher_pool" not in block and "participant_pool" not in block
    rest = block[block.index("location / {"):]
    assert "return 302 https://$researchers_host$request_uri;" in rest and "return 404;" in rest
    for path in ("/healthz/compute", "/healthz/jobs", "/healthz/transcribe", "/healthz/whisper"):
        assert f"location = {path} {{ return 404; }}" in block
    # a maintenance switch of its own: a deploy that restarts the researchers' container does not close this name
    assert "set $wartung_seite interviews;" in block and 'set $wartung_name "Askurious";' in block
    assert "proxy_next_upstream error timeout;" in block and "non_idempotent" not in block
    assert "include /etc/nginx/upstream/groups/*.conf;" in conf


@needs_bash
def test_the_group_exists_only_with_the_name_and_keeps_one_container_in(tmp_path):
    script = _read("deploy", "docker", "nginx", "participant-upstream.sh").replace("/etc/nginx/upstream", "$UP")
    path = tmp_path / "up.sh"
    path.write_text(script.replace("nginx -t -q && nginx -s reload", "echo reloaded"), encoding="utf-8", newline="\n")
    folder = tmp_path / "u"

    def run(*args, **env):
        return bounded_run.run([BASH, path.as_posix(), *args], env=dict(os.environ, UP=folder.as_posix(), **env),
                               text=True, timeout=60 * BASH_SLOW)

    assert run().returncode == 0
    assert (folder / "groups" / "interviewer.conf").read_text() == ""
    assert not (folder / "interviewer-a.conf").exists()
    out = run("interviewer-a", "down")
    assert out.returncode == 1 and "INTERVIEWER_HOST" in out.stderr

    assert run(INTERVIEWER_HOST=HOST).returncode == 0
    group = (folder / "groups" / "interviewer.conf").read_text()
    assert "upstream interviewer {" in group and "least_conn;" in group and "interviewer-*.conf;" in group
    a, b = folder / "interviewer-a.conf", folder / "interviewer-b.conf"
    assert a.read_text().strip() == "server interviewer-a:8000 resolve max_fails=0;"
    assert run("interviewer-a", "down").returncode == 0 and a.read_text().strip().endswith(" down;")
    out = run("interviewer-b", "down")                                         # never both
    assert out.returncode == 1 and "down already" in out.stderr
    assert run("interviewer-a", "up", "--handoff").returncode == 0
    assert " down" not in a.read_text() and b.read_text().strip().endswith(" down;")
    # the participants' lines stay as they were
    assert (folder / "participant-b.conf").read_text().strip() == "server participant-b:8000 resolve max_fails=0;"
    # switched off again: the next start of nginx forgets them
    assert run().returncode == 0 and not a.exists() and (folder / "groups" / "interviewer.conf").read_text() == ""


# --- the status page ---------------------------------------------------------------------------------------------

def test_the_status_page_shows_both_containers_and_the_name_only_when_it_is_set():
    status = _service("status")
    assert ("${INTERVIEWER_HOST:+interviewer-a=http:http://interviewer-a:8000/healthz,"
            "interviewer-b=http:http://interviewer-b:8000/healthz,"
            "interviewer-web=https:https://${INTERVIEWER_HOST}/healthz,}") in status
    assert 'STATUS_REDUNDANT: "participant-a|participant-b,interviewer-a|interviewer-b"' in status
    assert "STATUS_CERT_NAMES: ${INTERVIEWER_HOST:-}" in status
    assert status.count("${INTERVIEWER_HOST:+interviewer-a=") == 1
    assert _read("deploy", "docker", "isolation", "networks.yaml").count("${INTERVIEWER_HOST:+interviewer-a=") == 1


def test_the_checks_have_names_in_both_languages_and_no_brand_copies_them():
    from app import containers, status_node

    for key in ("interviewer-a", "interviewer-b", "interviewer-web"):
        de, en = status_node.NAMES[key]
        assert "Interviewende" in de and "nterviewers" in en
    assert "interviewer-a" in containers.SERVICES and "interviewer-b" in containers.SERVICES
    checks = status_node.parse_checks(
        "web=https:https://ask.askurious.de/healthz,cert=tls:ask.askurious.de:443,"
        f"interviewer-a=http:http://interviewer-a:8000/healthz,interviewer-web=https:https://{HOST}/healthz")
    out = status_node.brand_checks(checks, "askurious.de", [("polltergeist.de", "POLLtergeist")], [HOST])
    keys = [key for key, _, _ in out]
    assert "web@polltergeist.de" in keys and not [k for k in keys if k.startswith("interviewer-") and "@" in k]
    # its certificate is watched with the others of the main name
    assert HOST in dict((k, t) for k, _, t in out)["cert"]
    # one of the two answering is enough, as with the participants'
    pairs = status_node.parse_redundant("participant-a|participant-b,interviewer-a|interviewer-b")
    assert {"interviewer-a", "interviewer-b"} in pairs


def test_the_maintenance_switch_of_the_name_is_shown(tmp_path):
    from app import status_node

    (tmp_path / "interviews.an").write_text("1\n")
    ok, _, detail = status_node.check("absent", str(tmp_path))
    assert ok is False and detail == "interviews"


# --- the deploy --------------------------------------------------------------------------------------------------

@needs_bash
@pytest.mark.parametrize("lines,services,says", [
    ([f"INTERVIEWER_HOST={HOST}"], "", 'profile "interviewer" is off'),
    (["COMPOSE_PROFILES=interviewer"], "interviewer-a\\ninterviewer-b\\n", "INTERVIEWER_HOST is empty"),
    (["COMPOSE_PROFILES=interviewer", "INTERVIEWER_HOST=ask.askurious.de", "PARTICIPANT_HOST=ask.askurious.de"],
     "interviewer-a\\ninterviewer-b\\n", "name of another side"),
    (["COMPOSE_PROFILES=interviewer", "INTERVIEWER_HOST=askurious.de"], "interviewer-a\\ninterviewer-b\\n",
     "name of another side"),
])
def test_restart_refuses_the_name_half_switched_on(tmp_path, lines, services, says):
    w, run = _restart_world(tmp_path, lines, services=services)
    out = run()
    assert out.returncode != 0 and says in out.stderr, out.stdout + out.stderr
    assert "up -d" not in (w.text("docker.log") or "")                    # nothing started


@needs_bash
def test_restart_starts_them_one_after_the_other(tmp_path):
    w, run = _restart_world(tmp_path, ["COMPOSE_PROFILES=interviewer", f"INTERVIEWER_HOST={HOST}"],
                            services="interviewer-a\\ninterviewer-b\\n")
    out = run()
    assert "half" not in out.stderr, out.stderr
    log = w.text("docker.log") or ""
    a, b = log.index("up -d --no-deps interviewer-a"), log.index("up -d --no-deps interviewer-b")
    assert a < b and "up -d --no-deps interviewer-a interviewer-b" not in log
    # a server without the name starts none
    (tmp_path / "plain").mkdir()
    w, run = _restart_world(tmp_path / "plain", ["RESEARCHER_HOST=askurious.de"])
    run()
    assert "interviewer" not in (w.text("docker.log") or "")


def test_restart_rolls_them_like_the_participants_and_the_other_scripts_know_them():
    restart = _read("deploy", "docker", "restart.sh")
    roll = restart[restart.index("roll_interviewers() {"):]
    roll = roll[:roll.index("\n}\n")]
    # out of nginx, restarted, healthy, back in; the first one takes over in one reload
    assert roll.index('upstream "$p" down') < roll.index('$C up -d --no-deps "$p"') < roll.index('healthy "$p"') \
        < roll.index('upstream "$p" up --handoff')
    assert 'healthy "$other"' in roll[:roll.index('upstream "$p" down')]
    assert "check_interviewer\n" in restart[:restart.index("mkdir \"$RESTART_LOCK\"")]
    # the certificate step, the backup's gate and the check of the isolated networks
    deploy = _read("deploy", "docker", "deploy-docker.sh")
    assert "sed -n 's/^INTERVIEWER_HOST=//p'" in deploy and '"$STATUS_HOST" $interviewer $brands' in deploy
    assert "participant-a participant-b interviewer-a interviewer-b housekeeping" in _read("deploy", "docker", "backup.sh")
    assert '"interviewer-a", "interviewer-b"' in _read("deploy", "docker", "isolation", "transition.py")


def test_without_isolation_they_take_their_own_role_once_it_is_set():
    """As the participants' containers: INTERVIEWER_DB_USER in the .env is enough for the role of
    app/interviewer_grants.py, and the start checks it; without it the app's role as before."""
    block = _service("interviewer-a")
    assert "DATABASE_URL: postgresql://${INTERVIEWER_DB_USER:-${DB_APP_USER:" in block
    assert "${INTERVIEWER_DB_PASSWORD:-${DB_APP_PASSWORD:" in block
    assert "INTERVIEWER_ROLE_CHECK: ${INTERVIEWER_DB_USER:+1}" in block
