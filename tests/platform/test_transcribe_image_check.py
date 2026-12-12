"""Before a deploy restarts anything, restart.sh asks transcribe/check-image.sh whether the image of the transcription
service is built from the code that goes live (the label of transcribe/build.sh against transcribe/source-hash.sh) and
whether it starts with this compose.yaml (preflight() in a container of its own). On the deploy of 2026-12-12 the image
was older than the renamed service and restart.sh removed the running container before the new one failed."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.helpers import bounded_run
from tests.platform.test_deploy_backup_logs import BASH, BASH_SLOW, DOCKER, _read, _write, needs_bash

FAKE_DOCKER = r'''#!/usr/bin/env bash
echo "$*" >> "$LOG"
case "$*" in
  "image inspect -f "*) echo "${FAKE_LABEL:-<no value>}" ;;
  "image inspect "*) [ -n "${FAKE_IMAGE:-}" ] ;;
  "build "*) exit "${FAKE_BUILD:-0}" ;;
  "compose run "*) exit "${FAKE_PREFLIGHT:-0}" ;;
  *) exit 0 ;;
esac
'''
WRAP = ('p() { if command -v cygpath >/dev/null; then cygpath -u "$1"; else echo "$1"; fi; }; '
        'export PATH="$(p "$FAKEBIN"):$PATH" LOG="$(p "$LOG")"; exec bash "$(p "$SCRIPT")" "$@"')


@pytest.fixture
def docker_dir(tmp_path):
    folder = tmp_path / "deploy" / "docker"
    folder.mkdir(parents=True)
    shutil.copy(os.path.join(DOCKER, "compose.yaml"), folder / "compose.yaml")
    shutil.copytree(Path(DOCKER) / "transcribe", folder / "transcribe",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _write(str(tmp_path / "bin" / "docker"), FAKE_DOCKER, 0o755)
    return folder


def _run(folder, script, **env):
    full = dict(os.environ, FAKEBIN=str(folder.parents[1] / "bin"), LOG=str(folder.parents[1] / "docker.log"),
                SCRIPT=str(folder / "transcribe" / script))
    full.update(env)
    return bounded_run.run([BASH, "-c", WRAP, "check", "docker compose"], env=full, text=True,
                           stdin=subprocess.DEVNULL, timeout=60 * BASH_SLOW)


def _log(folder):
    path = folder.parents[1] / "docker.log"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _hash(folder):
    out = _run(folder, "source-hash.sh")
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_the_fingerprint_covers_exactly_what_goes_into_the_build():
    allowed = [line[1:] for line in _read("deploy", "docker", "transcribe", ".dockerignore").splitlines()
               if line.startswith("!") and not line.endswith("/")]
    script = _read("deploy", "docker", "transcribe", "source-hash.sh")
    for pattern in allowed:
        assert pattern in script, pattern


def test_restart_checks_the_image_before_anything_restarts():
    restart = _read("deploy", "docker", "restart.sh")
    check = restart.index("bash transcribe/check-image.sh")
    for first in ("./backup.sh before-deploy", "$C run --rm --no-deps migrate", "wartung_an forschende",
                  "$C up -d", "old_transcribe=$(docker ps"):
        assert check < restart.index(first), first
    assert "TRANSCRIBE_BUILD='${TRANSCRIBE_BUILD:-}'" in _read("deploy", "docker", "deploy-docker.sh")


def test_the_service_starts_through_its_preflight():
    main = _read("deploy", "docker", "transcribe", "transcribe_service", "__main__.py")
    assert "def preflight():" in main and "settings, data = preflight()" in main
    assert "from transcribe_service.__main__ import preflight; preflight()" in _read(
        "deploy", "docker", "transcribe", "check-image.sh")


def test_preflight_names_a_setting_it_cannot_use(monkeypatch, tmp_path):
    import sys

    pytest.importorskip("fcntl")  # the service runs on Linux (its lock); WSL plays this test through
    sys.path.insert(0, os.path.join(DOCKER, "transcribe"))
    try:
        from transcribe_service.__main__ import preflight
    finally:
        sys.path.remove(os.path.join(DOCKER, "transcribe"))
    monkeypatch.setenv("TRANSCRIBE_TOKEN", "short")
    monkeypatch.setenv("TRANSCRIBE_MODELS_DIR", str(tmp_path))
    with pytest.raises(SystemExit, match="TRANSCRIBE_TOKEN"):
        preflight()
    monkeypatch.setenv("TRANSCRIBE_TOKEN", "x" * 40)
    with pytest.raises(SystemExit, match="Prepare the local model volume"):
        preflight()


@needs_bash
def test_the_image_name_is_the_one_compose_runs(docker_dir):
    out = _run(docker_dir, "image-name.sh")
    assert out.returncode == 0 and out.stdout.strip().startswith("askurious-transcribe:"), out.stdout + out.stderr
    assert f"image: {out.stdout.strip()}" in (docker_dir / "compose.yaml").read_text(encoding="utf-8")


@needs_bash
def test_the_fingerprint_follows_the_code_not_the_readme(docker_dir):
    before = _hash(docker_dir)
    readme = docker_dir / "transcribe" / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "\nmore\n", encoding="utf-8")
    assert _hash(docker_dir) == before
    settings = docker_dir / "transcribe" / "transcribe_service" / "settings.py"
    settings.write_text(settings.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    assert _hash(docker_dir) != before


@needs_bash
def test_an_image_of_this_code_is_started_beside_the_running_one(docker_dir):
    out = _run(docker_dir, "check-image.sh", FAKE_IMAGE="1", FAKE_LABEL=_hash(docker_dir))
    assert out.returncode == 0, out.stderr
    assert "compose run --rm --no-deps -T --entrypoint python transcribe" in _log(docker_dir)


@needs_bash
@pytest.mark.parametrize("image, label, reason", [("1", "0" * 64, "other sources"), ("1", "", "no fingerprint"),
                                                  ("", "", "is missing")])
def test_a_stale_image_stops_the_deploy_before_anything_starts(docker_dir, image, label, reason):
    out = _run(docker_dir, "check-image.sh", FAKE_IMAGE=image, FAKE_LABEL=label or "<no value>")
    assert out.returncode == 1 and reason in out.stderr and "transcribe/build.sh" in out.stderr, out.stderr
    assert "compose run" not in _log(docker_dir) and "build " not in _log(docker_dir)


@needs_bash
def test_a_start_that_fails_stops_the_deploy(docker_dir):
    out = _run(docker_dir, "check-image.sh", FAKE_IMAGE="1", FAKE_LABEL=_hash(docker_dir), FAKE_PREFLIGHT="1")
    assert out.returncode == 1 and "would not start" in out.stderr


@needs_bash
def test_transcribe_build_builds_a_stale_image_with_its_fingerprint(docker_dir):
    want = _hash(docker_dir)
    out = _run(docker_dir, "check-image.sh", FAKE_IMAGE="1", FAKE_LABEL="0" * 64, TRANSCRIBE_BUILD="1")
    assert out.returncode == 0, out.stderr
    log = _log(docker_dir)
    assert f"--label askurious.transcribe.source={want}" in log and "--memory=8g" in log
    assert log.index("build ") < log.index("compose run")


@needs_bash
def test_a_failed_build_stops_the_deploy(docker_dir):
    out = _run(docker_dir, "check-image.sh", FAKE_IMAGE="1", FAKE_LABEL="0" * 64, TRANSCRIBE_BUILD="1", FAKE_BUILD="1")
    assert out.returncode == 1 and "did not build" in out.stderr and "compose run" not in _log(docker_dir)
