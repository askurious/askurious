"""The whole test suite against PostgreSQL, in a container that lives for this one run (architecture review
2026-11-29, E10).

    python tools/pg_suite.py                       # start the container, run `pytest --full tests` against it
    python tools/pg_suite.py --needed <revision>   # exit 0 when a deploy onto a database at <revision> needs the run

The everyday tests run on SQLite, the server on PostgreSQL, and the two differ most where a migration changes the
schema: types, locks, what a role may do. So deploy/docker/deploy-docker.sh runs the suite here once more before a
deploy that brings a migration the server does not have yet, and only then (Ralf, 2026-11-29): a deploy without one
stays as quick as before.

--needed says yes when the newest migration of the code is not the server's revision and this state of the code has
not already run green here (a mark per git tree as for the plain run, tests/helpers/green_runs.py, kept in a folder
of its own).

The run needs Docker. The container takes the image the server runs (PG_SUITE_IMAGE, which the deploy asks the
server for; else DB_IMAGE; else the default of deploy/docker/compose.yaml), keeps its data inside itself and is
removed afterwards, also when the run breaks off. Its superuser runs the tests: they create and drop databases and
roles and end connections (tests/conftest.py).

On Windows the run goes to WSL, where Docker is: a copy of the checkout's files is unpacked in /tmp there, as for the
WSL half of a plain run (tests/helpers/wsl_deploy.py), and this script runs in it with --here. The test files that
stay on Windows in a split run (they need Node, a browser or git) are not run against PostgreSQL.
"""
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.helpers import green_runs, slots, wsl_deploy  # noqa: E402

IMAGE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:@-]*\Z")  # what may stand in a command line unquoted
READY_SECONDS = 120
SETTINGS = ("fsync=off", "synchronous_commit=off", "full_page_writes=off", "max_connections=300")  # a test server only


def marks():
    """The folder of the marks of green runs against PostgreSQL, beside those of the plain runs."""
    return str(green_runs.folder()) + "-postgres"


def image(root=ROOT, env=None):
    """The image of the database: as asked for, else what compose.yaml takes when the .env names none."""
    env = os.environ if env is None else env
    name = env.get("PG_SUITE_IMAGE") or env.get("DB_IMAGE")
    if not name:
        text = (Path(root) / "deploy" / "docker" / "compose.yaml").read_text("utf-8")
        name = re.search(r"image:\s*\$\{DB_IMAGE:-([^}\s]+)\}", text).group(1)
    if not IMAGE_NAME.match(name):
        raise ValueError(f"not the name of an image: {name!r}")
    return name


def heads(root=ROOT):
    """The newest revisions of the migrations: those no other migration follows."""
    revisions, followed = set(), set()
    for path in sorted((Path(root) / "migrations" / "versions").glob("*.py")):
        text = path.read_text("utf-8")
        own = re.search(r"^revision\s*(?::\s*\w+\s*)?=\s*['\"]([^'\"]+)['\"]", text, re.M)
        if own:
            revisions.add(own.group(1))
        down = re.search(r"^down_revision\s*(?::[^=]+)?=\s*(.+)$", text, re.M)
        if down:
            followed.update(re.findall(r"['\"]([^'\"]+)['\"]", down.group(1)))
    return revisions - followed


def needed(current, root=ROOT):
    """Does a deploy onto a database at revision `current` need the run? (an empty `current`: a new server, yes)"""
    if (current or "") in heads(root):
        return False  # the deploy brings no migration
    return not _marked(root)


def _marked(root):
    before = os.environ.get("TEST_GREEN_DIR")
    os.environ["TEST_GREEN_DIR"] = marks()
    try:
        return bool(green_runs.found(root))
    finally:
        if before is None:
            del os.environ["TEST_GREEN_DIR"]
        else:
            os.environ["TEST_GREEN_DIR"] = before


def start_command(name, image_name, password):
    return ["docker", "run", "-d", "--rm", "--name", name, "-e", f"POSTGRES_PASSWORD={password}",
            "-p", "127.0.0.1::5432", image_name, "postgres"] + [part for s in SETTINGS for part in ("-c", s)]


def _docker(*args, timeout=600):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def _wait(name):
    """Waits until the server takes connections over the network (while it sets itself up it listens on its socket
    only), and gives the port on this machine."""
    end = time.monotonic() + READY_SECONDS
    while time.monotonic() < end:
        if _docker("exec", name, "pg_isready", "-q", "-h", "127.0.0.1", "-U", "postgres", timeout=30).returncode == 0:
            port = _docker("port", name, "5432/tcp", timeout=30).stdout.strip().splitlines()
            if port:
                return int(port[0].rsplit(":", 1)[1])
        time.sleep(1)
    raise RuntimeError(f"PostgreSQL in the container {name} did not start within {READY_SECONDS} s:\n"
                       + _docker("logs", "--tail", "30", name, timeout=30).stderr)


def run_here(root, workers, pytest_args=()):
    """Starts the container, runs the suite against it and removes it; the exit code of pytest."""
    name = f"askurious-pgsuite-{os.getpid()}"
    password = secrets.token_hex(16)
    image_name = image(root)
    print(f"==> PostgreSQL for the tests: {image_name}", flush=True)
    started = _docker(*start_command(name, image_name, password)[1:])
    if started.returncode != 0:
        print(f"Docker could not start {image_name}:\n{started.stderr}", file=sys.stderr)
        return 2
    try:
        port = _wait(name)
        env = dict(os.environ, TEST_DATABASE_URL=f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres",
                   TEST_GREEN_DIR=marks())
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:warnings", "-n", str(workers), "--full",
                   *pytest_args, "tests"]
        return subprocess.run(command, cwd=str(root), env=env).returncode
    finally:
        _docker("rm", "-f", "-v", name, timeout=120)


def wsl_command(folder, tar, workers, image_name):
    """The bash line for WSL: unpack the copy, run this script in it, remove the copy."""
    return (f"rm -rf {folder} && mkdir -p {folder} && tar -xf '{tar}' -C {folder} && cd {folder} "
            f"&& ASKURIOUS_WSL_PART={wsl_deploy.PART_FILE} TEST_SLOTS=0 PG_SUITE_IMAGE={image_name} "
            f"{wsl_deploy.PYTHON} tools/pg_suite.py --here -n {workers}; status=$?; cd /; rm -rf {folder}; exit $status")


def run_in_wsl(root, workers):
    """From Windows: the run in WSL on a copy of the files, holding one of this machine's test places meanwhile."""
    if not wsl_deploy.available():
        print("The run against PostgreSQL needs WSL with the test venv and Docker (tools/pg_suite.py).", file=sys.stderr)
        return 2
    image_name = image(root)
    part = [name for name in wsl_deploy.test_files(root) if not wsl_deploy.stays_here(root, name)]
    count = int(os.environ.get("TEST_SLOTS", "2") or 0)
    place = slots.take(count, say=lambda text: print(text, file=sys.stderr, flush=True)) if count > 0 else None
    tar = wsl_deploy._snapshot(root, part)
    try:
        script = wsl_command(f"/tmp/askurious-pg-{os.getpid()}", wsl_deploy._wsl_path(tar), workers, image_name)
        log = Path(tempfile.gettempdir()) / f"askurious-pg-{os.getpid()}.log"
        with open(log, "wb") as out:
            code = subprocess.run(["wsl.exe", "-e", "bash", "-c", script], stdout=out, stderr=subprocess.STDOUT,
                                  timeout=2 * wsl_deploy.LIMIT).returncode
        text = log.read_text("utf-8", errors="replace")
        print(text, flush=True)
        if code == 0:  # the copy in WSL has no .git, so the mark of this state is written here
            before = os.environ.get("TEST_GREEN_DIR")
            os.environ["TEST_GREEN_DIR"] = marks()
            try:
                green_runs.record(root, wsl_deploy.counted(text, "passed"), wsl_deploy.counted(text, "skipped"))
            finally:
                if before is None:
                    del os.environ["TEST_GREEN_DIR"]
                else:
                    os.environ["TEST_GREEN_DIR"] = before
        return code
    finally:
        if place is not None:
            slots.release(place)
        for path in (tar, str(Path(tempfile.gettempdir()) / f"askurious-pg-{os.getpid()}.log")):
            try:
                os.unlink(path)
            except OSError:
                pass


def main(argv):
    if argv[:1] == ["--needed"]:
        current = argv[1] if len(argv) > 1 else ""
        if needed(current):
            print(f"The code brings a migration the database (at {current or 'no revision'}) does not have: "
                  "the tests run against PostgreSQL too.")
            return 0
        return 1
    here = "--here" in argv
    argv = [a for a in argv if a != "--here"]
    workers = int(os.environ.get("TEST_WORKERS") or 4)
    if "-n" in argv:
        at = argv.index("-n")
        workers = int(argv[at + 1])
        del argv[at:at + 2]
    if sys.platform == "win32" and not here:
        return run_in_wsl(ROOT, workers)
    return run_here(ROOT, workers, argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
