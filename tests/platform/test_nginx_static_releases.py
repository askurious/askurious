"""The static files outside nginx's image (Ralf, 2026-12-05): with them built into the image, every deploy that changed
CSS or JavaScript created nginx anew, a few seconds without any answer for everyone, which the maintenance page cannot
cover because nginx itself shows it. restart.sh now publishes them from the app image into ~/askurious-env/static (one
folder per release, current.conf naming the one served), nginx mounts that folder and takes a new release, and a
change of its own files, with a reload."""
import importlib.util
import re
from pathlib import Path

from tests.platform.test_deploy_backup_logs import _read, _server_from_before, _write, needs_bash, world  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def _releases(world):
    return world.path("askurious-env", "static", "releases")


def _served(world):
    conf = world.text("askurious-env", "static", "current.conf")
    assert conf, "no current.conf"
    return re.search(r'^map "" \$static_release \{ default "([A-Za-z0-9-]+)"; \}$', conf, re.M).group(1), conf


def test_nginx_image_holds_no_static_files_and_mounts_the_releases():
    dockerfile = _read("deploy", "docker", "nginx-image", "Dockerfile")
    assert "app/static" not in dockerfile and "build_static" not in dockerfile and "previous-static" not in dockerfile
    compose = _read("deploy", "docker", "compose.yaml")
    nginx = compose[compose.index("\n  nginx:\n"):]
    nginx = nginx[:nginx.index("\n  brand-")]
    assert "- ${HOME}/askurious-env/static:/srv/assets:ro" in nginx
    template = _read("deploy", "docker", "nginx", "askurious.conf.template")
    assert "include /srv/assets/current.conf;" in template and "/srv/static-hashes.conf" not in template
    for side in ("researcher", "participant", "interviewer"):
        assert "root /srv/assets/releases/$static_release;" in _read("deploy", "docker", "nginx", "locations", f"{side}.conf")


def test_restart_reloads_nginx_and_never_restarts_it():
    restart = _read("deploy", "docker", "restart.sh")
    assert "restart nginx" not in restart
    assert restart.count("nginx_reload again") == 2
    # the release before the researchers' container restarts, so its new pages find their files
    assert restart.index("publish_static || exit 1") < restart.index("$C up -d --no-deps researcher compute")


def test_built_files_keep_their_bytes_without_the_minifiers(tmp_path):
    """The app image runs build_static.py --built without rcssmin and rjsmin: its files are minified already."""
    spec = importlib.util.spec_from_file_location("static_builder_built", ROOT / "tools" / "build_static.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    current, old = tmp_path / "static", tmp_path / "previous" / "static"
    current.mkdir()
    old.mkdir(parents=True)
    built = b"/* kept */ .a { color: red; }\n"
    (current / "app.css").write_bytes(built)
    (old / "app.css").write_bytes(b".a{color:blue}\n")
    module.with_previous(current, old, minify=False)
    assert (current / "app.css").read_bytes() == built
    assert (current / "app.css.gz").exists()
    assert '"/static/app.css" ' in (tmp_path / "static-hashes.conf").read_text(encoding="utf-8")
    assert '"/previous/static/app.css"' in (tmp_path / "static-versions.conf").read_text(encoding="utf-8")


@needs_bash
def test_a_deploy_publishes_a_release_before_the_researchers_and_reloads_nginx(world):
    _server_from_before(world)
    out = world.run()
    assert out.returncode == 0, out.stdout + out.stderr
    release, conf = _served(world)
    folder = _releases(world) / release
    assert (folder / "static-hashes.conf").exists() and (folder / "static" / "app.css").exists()
    assert f"include /srv/assets/releases/{release}/static-hashes.conf;" in conf
    assert f"include /srv/assets/releases/{release}/static-versions.conf;" in conf
    log = world.text("docker.log")
    assert log.index("build_static.py /release/static") < log.index("compose up -d --no-deps researcher")
    assert "restart nginx" not in log and "nginx -s reload" in log
    # nginx's own files changed (no sum yet): the start scripts again, then the reload
    assert "for f in /docker-entrypoint.d/*" in log


@needs_bash
def test_the_release_served_becomes_previous_and_old_releases_go(world):
    _server_from_before(world)
    releases = _releases(world)
    for name in ("20000101T000000-1", "20000102T000000-2", "20000103T000000-3"):
        _write(str(releases / name / "static" / "app.css"), f"/* {name} */\n")
    _write(str(world.path("askurious-env", "static", "current.conf")),
           'map "" $static_release { default "20000103T000000-3"; }\n')
    out = world.run()
    assert out.returncode == 0, out.stdout + out.stderr
    release, _conf = _served(world)
    previous = releases / release / "previous" / "static" / "app.css"
    assert previous.read_text(encoding="utf-8") == "/* 20000103T000000-3 */\n"
    assert sorted(p.name for p in releases.iterdir()) == ["20000102T000000-2", "20000103T000000-3", release]


@needs_bash
def test_a_failed_publish_stops_before_anything_restarts(world):
    _server_from_before(world)
    out = world.run(FAKE_STATIC_FAIL="1")
    assert out.returncode != 0 and "static files were not published" in out.stderr
    log = world.text("docker.log")
    assert "compose up -d --no-deps researcher" not in log and "compose up -d --no-deps participant-a" not in log
    assert world.text("askurious-env", "static", "current.conf") is None
    assert not [p for p in _releases(world).iterdir() if not p.name.endswith(".tmp")]
