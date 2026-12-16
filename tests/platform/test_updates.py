"""Updates from Administration > Server, section "Aktualisierung" (Ralf 2026-12-02, stage 1): the signed release
manifest (tools/release_manifest.py), the service on the server that lists the releases and offers only newer ones
that contain the running state (deploy/docker/update_service.py), the line release= of app/deployed_at.txt and the
section of the page (app/updates.py), which only reads."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from app import _deployed_at, updates
from tools import release_manifest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)
A, B, C, X = "a" * 40, "b" * 40, "c" * 40, "d" * 40


def _service(home):
    spec = importlib.util.spec_from_file_location("update_service_under_test",
                                                  os.path.join(HERE, "deploy", "docker", "update_service.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.setup(str(home))
    return mod


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# --- the manifest -------------------------------------------------------------------------------------------------

def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                           "-c", "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout


def _migration(rev, down, rolling):
    return (f"revision = '{rev}'\ndown_revision = {down!r}\n" + ("ROLLING = True\n" if rolling else "")
            + "\ndef upgrade():\n    pass\n")


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    script = open(os.path.join(HERE, "deploy", "docker", "deploy-docker.sh"), encoding="utf-8").read()
    _write(str(r / "deploy" / "docker" / "deploy-docker.sh"), script)
    for path in ("app/__init__.py", "migrations/env.py", "deploy/docker/compose.yaml", "instance_overlay/README.md",
                 "tests/privacy/storage_guard_probe.py", ".dockerignore", "wsgi.py", "log.md", "LICENSE",
                 "LICENSE.de.txt", "NOTICE", "requirements.lock", "requirements-postgres.txt",
                 "tools/check_vulnerabilities.py", "tools/vendor_versions.txt", "tools/build_static.py",
                 "tools/translate_templates.py",
                 "tools/fetch_pdf_fonts.py", "tools/storage_backup_lock.py", "tools/image_digests.py",
                 "tests/platform/test_x.py"):
        _write(str(r / path), "# stand-in\n")
    _write(str(r / "deploy" / "docker" / "transcribe" / "Dockerfile"), "FROM x\n")
    _write(str(r / "app" / "plugins.py"), "API = (1, 0)\n")
    _write(str(r / "licence.md"), "# Terms\n\nVersion: 2026-11-18\n")
    _write(str(r / "config.py"), "# config\n")
    _write(str(r / "migrations" / "versions" / "0001_a.py"), _migration("0001", None, False))
    _git(r, "init", "-q")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "first")
    _git(r, "tag", "2026.11.0")
    _write(str(r / "migrations" / "versions" / "0002_b.py"), _migration("0002", "0001", True))
    _write(str(r / "migrations" / "versions" / "0003_c.py"), _migration("0003", "0002", False))
    _write(str(r / "licence.md"), "# Terms\n\nVersion: 2026-12-01\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "second")
    return r


def test_the_manifest_names_what_a_server_needs_and_the_package_it_checks(repo):
    manifest, data = release_manifest.build("2026.12.0", repo=str(repo))
    assert manifest["version"] == "2026.12.0" and manifest["previous"] == "2026.11.0"
    assert manifest["commit"] == _git(repo, "rev-parse", "HEAD").strip()
    assert manifest["sha256"] == hashlib.sha256(data).hexdigest() and manifest["size"] == len(data)
    assert manifest["migration_head"] == "0003"
    assert manifest["migrations"] == [{"revision": "0002", "rolling": True, "drops_unused_since": None},
                                      {"revision": "0003", "rolling": False, "drops_unused_since": None}]
    assert manifest["plugin_api"] == "1.0" and manifest["terms_version"] == "2026-12-01"
    assert manifest["transcribe_image_changed"] is False and manifest["whisper_image_changed"] is False and manifest["postgres"] == [17, 18]
    assert manifest["package"] == "askurious-2026.12.0.tar.gz"
    assert manifest["notes_url"] == "https://github.com/askurious/askurious/releases/tag/2026.12.0"
    # the same bytes for the same commit: a package built again has the signed sum
    assert release_manifest.build("2026.12.0", repo=str(repo))[1] == data
    # the files of deploy-docker.sh's archive, nothing else
    files = release_manifest.archived_files("HEAD", repo=str(repo))
    assert "app" in files and "migrations" in files and "deploy/docker" in files and "tests" not in files


def test_a_version_is_calendar_shaped(repo):
    with pytest.raises(SystemExit):
        release_manifest.build("v1.2", repo=str(repo))


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="no ssh-keygen")
def test_a_signed_manifest_holds_against_the_signers_file_and_nothing_else(repo, tmp_path):
    key = tmp_path / "release-key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(key)], check=True)
    manifest, data = release_manifest.build("2026.12.0", repo=str(repo))
    paths = release_manifest.write(manifest, data, str(tmp_path / "dist"), str(key))
    assert [os.path.basename(p) for p in paths] == ["askurious-2026.12.0.tar.gz", "askurious-2026.12.0.manifest.json",
                                                    "askurious-2026.12.0.manifest.json.sig"]
    home = tmp_path / "server"
    svc = _service(home)
    body = open(paths[1], "rb").read()
    signature = open(paths[2], "rb").read()
    assert not svc.verify(body, signature)                                      # no signers' file: nothing holds
    public = open(str(key) + ".pub", encoding="utf-8").read().split()
    _write(str(home / "askurious-env" / "release-signers"),
           f'askurious-release namespaces="askurious-release" {public[0]} {public[1]}\n')
    assert svc.verify(body, signature)
    assert not svc.verify(body.replace(b"2026.12.0", b"2026.12.9"), signature)  # a changed manifest
    other = tmp_path / "other-key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "x", "-f", str(other)], check=True)
    _write(str(tmp_path / "m.json"), body.decode("utf-8"))
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(other), "-n", "askurious-release", str(tmp_path / "m.json")],
                   check=True, capture_output=True)
    assert not svc.verify(body, open(str(tmp_path / "m.json.sig"), "rb").read())  # another key


# --- the service: which releases are offered ---------------------------------------------------------------------

def _release(version, commit, **extra):
    entry = {"version": version, "published": "2026-12-01T10:00:00Z", "commit": commit, "verified": True,
             "problem": None, "migrations": 1, "not_rolling": [], "terms_version": "2026-11-18",
             "transcribe_image_changed": False, "postgres": [17, 18], "plugin_api": "1.0",
             "notes_url": f"https://github.com/askurious/askurious/releases/tag/{version}"}
    entry.update(extra)
    return entry


def _github(svc, monkeypatch, releases, ancestry):
    """GitHub stands in: `releases` as read_release would give them, `ancestry` {(base, head): status}."""
    listed = [{"tag_name": e["version"]} for e in releases]
    monkeypatch.setattr(svc, "fetch_json", lambda url, limit=0: listed)
    by_version = {e["version"]: dict(e) for e in releases}
    monkeypatch.setattr(svc, "read_release", lambda rel: dict(by_version[rel["tag_name"]]))
    asked = []

    def compare(base, head):
        asked.append((base, head))
        return ancestry.get((base, head))

    monkeypatch.setattr(svc, "compare", compare)
    monkeypatch.setattr(svc, "alarm", lambda text: asked.append(("alarm", text)))
    return asked


def _deployed(home, commit, release=None):
    _write(str(home / "askurious" / "app" / "deployed_at.txt"),
           f"2026-12-01T14:24:00Z\n{commit[:8]}\n" + (f"release={release}\n" if release else ""))


def test_a_newer_release_that_contains_the_running_one_is_offered(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, A, "2026.12.0")
    asked = _github(svc, monkeypatch, [_release("2026.12.0", A), _release("2026.12.1", B), _release("2026.11.0", X)],
                    {(B, A[:8]): "behind", (A[:8], B): "ahead"})
    out = svc.refresh()
    offered = {e["version"]: e["offered"] for e in out["releases"]}
    assert offered == {"2026.12.1": True, "2026.12.0": False, "2026.11.0": False}
    assert out["running"]["after"] == "2026.12.0" and out["running"]["exact"] and out["running"]["release"] == "2026.12.0"
    assert asked[:2] == [(B, A[:8]), (A[:8], B)] and not any(X in a for a in asked)  # never about the older one
    assert ("alarm", "New release 2026.12.1 of Askurious: Administration > Server, section Aktualisierung") in asked
    written = json.loads((tmp_path / "askurious-status" / "releases.json").read_text(encoding="utf-8"))
    assert written["running"]["commit"] == A[:8]
    asked.clear()
    svc.refresh()                                                                # told once in Slack, not every day
    assert not [a for a in asked if a[0] == "alarm"]


def test_a_state_after_a_release_and_one_beside_it(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, C)                                                       # main after 2026.12.0, no release
    _github(svc, monkeypatch, [_release("2026.12.0", A), _release("2026.12.1", B), _release("2026.12.2", X)],
            {(X, C[:8]): "behind", (B, C[:8]): "behind", (A, C[:8]): "ahead",
             (C[:8], B): "diverged", (C[:8], X): "ahead"})
    out = svc.refresh()
    assert out["running"]["after"] == "2026.12.0" and not out["running"]["exact"]
    by = {e["version"]: e for e in out["releases"]}
    assert by["2026.12.2"]["offered"] and not by["2026.12.1"]["offered"]
    assert by["2026.12.1"]["problem"] == "not_after_running"                    # a hotfix beside it: never offered


def test_a_commit_github_does_not_know_gets_no_offer(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, C)
    _github(svc, monkeypatch, [_release("2026.12.1", B)], {})
    out = svc.refresh()
    assert not out["running"]["known"] and not any(e["offered"] for e in out["releases"])


def test_unsigned_releases_are_listed_but_not_offered(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, A, "2026.12.0")
    _github(svc, monkeypatch, [_release("2026.12.0", A), _release("2026.12.1", None, verified=False, problem="unsigned")],
            {})
    out = svc.refresh()
    assert [(e["version"], e["offered"], e["problem"]) for e in out["releases"]] == [
        ("2026.12.1", False, "unsigned"), ("2026.12.0", False, None)]


def test_read_release_takes_only_a_manifest_that_is_signed_and_names_itself(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    manifest = {"format": 1, "version": "2026.12.1", "commit": B, "sha256": "f" * 64,
                "package": "askurious-2026.12.1.tar.gz", "migrations": [{"revision": "0133", "rolling": True}],
                "notes_url": "https://evil.example/x"}
    files = {"m": json.dumps(manifest).encode(), "s": b"sig"}
    monkeypatch.setattr(svc, "fetch", lambda url, limit: files[url])
    rel = {"tag_name": "2026.12.1", "assets": [{"name": "askurious-2026.12.1.manifest.json", "browser_download_url": "m"},
                                               {"name": "askurious-2026.12.1.manifest.json.sig", "browser_download_url": "s"}]}
    assert svc.read_release(rel)["problem"] == "no_signers"
    _write(str(tmp_path / "askurious-env" / "release-signers"), "x\n")
    monkeypatch.setattr(svc, "verify", lambda data, sig: False)
    assert svc.read_release(rel)["problem"] == "bad_signature"
    monkeypatch.setattr(svc, "verify", lambda data, sig: True)
    entry = svc.read_release(rel)
    assert entry["verified"] and entry["commit"] == B and entry["migrations"] == 1
    assert entry["notes_url"] == "https://github.com/askurious/askurious/releases/tag/2026.12.1"  # never elsewhere
    files["m"] = json.dumps(dict(manifest, version="2026.12.2")).encode()      # a manifest of another release
    assert svc.read_release(rel)["problem"] == "bad_manifest"
    assert svc.read_release({"tag_name": "2026.12.1", "assets": []})["problem"] == "no_manifest"
    assert svc.read_release({"tag_name": "nightly"}) is None
    assert svc.read_release({"tag_name": "2026.12.3", "draft": True}) is None


def test_tick_asks_once_a_day_waits_an_hour_after_a_failure_and_never_when_off(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, A, "2026.12.0")
    calls = []

    def listed(url, limit=0):
        calls.append(url)
        raise svc.Unreachable("unreachable")

    monkeypatch.setattr(svc, "fetch_json", listed)
    svc.tick()
    assert len(calls) == 1
    status = json.loads((tmp_path / "askurious-status" / "releases.json").read_text(encoding="utf-8"))
    assert status["error"] == "unreachable" and status["time"] is None
    svc.tick()
    assert len(calls) == 1                                                       # within the hour: not again
    _write(str(tmp_path / "askurious-env" / ".env"), "UPDATE_CHECK=0\n")
    svc.tick()
    assert len(calls) == 1
    assert json.loads((tmp_path / "askurious-status" / "releases.json").read_text(encoding="utf-8"))["check"] is False
    assert svc.main(["x", "releases"]) == 1 and len(calls) == 1


def test_a_deploy_since_the_last_list_places_the_new_commit_at_once(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    _deployed(tmp_path, A, "2026.12.0")
    _github(svc, monkeypatch, [_release("2026.12.0", A)], {})
    svc.refresh()
    seen = []
    monkeypatch.setattr(svc, "refresh", lambda: seen.append(1))
    svc.tick()
    assert not seen                                                              # a day has not passed
    _deployed(tmp_path, C)
    svc.tick()
    assert seen == [1]


def test_update_sh_is_one_run_at_a_time_with_pipefail():
    script = open(os.path.join(HERE, "deploy", "docker", "update.sh"), encoding="utf-8").read()
    assert "set -euo pipefail" in script and "flock -n 9" in script and "| grep -q" not in script
    deploy = open(os.path.join(HERE, "deploy", "docker", "deploy-docker.sh"), encoding="utf-8").read()
    assert "update.sh tick" in deploy and "echo 'release=$RELEASE'" in deploy
    # the tick of every minute holds the lock a few seconds: the deploy waits for it instead of stopping at once
    assert "flock -w 60 ~/$ENV_DIR/update.lock true" in deploy and "flock -n ~/$ENV_DIR/update.lock" not in deploy


# --- the line release= and the page -------------------------------------------------------------------------------

def test_deployed_at_reads_the_release_line_and_files_from_before(tmp_path):
    path = tmp_path / "deployed_at.txt"
    path.write_text("2026-12-01T14:24:00Z\n0bdef88f\nskipped=tests\nrelease=2026.12.0\n", encoding="utf-8")
    d = _deployed_at(str(path))
    assert d["id"] == "0bdef88f" and d["skipped"] == ["tests"] and d["release"] == "2026.12.0"
    path.write_text("2026-12-01T14:24:00Z\n0bdef88f\n", encoding="utf-8")
    assert _deployed_at(str(path))["release"] is None
    path.write_text("2026-12-01T14:24:00Z\n0bdef88f\nrelease=; rm -rf\n", encoding="utf-8")
    assert _deployed_at(str(path))["release"] is None


def _status(tmp_path, **data):
    folder = tmp_path / "stamps"
    folder.mkdir(exist_ok=True)
    (folder / "releases.json").write_text(json.dumps(data), encoding="utf-8")
    return str(folder / "containers.json")


def _listing(commit="0bdef88f", **extra):
    data = {"check": True, "time": "2026-12-02T05:00:00Z", "error": None, "signers": True,
            "running": {"commit": commit, "release": "2026.12.0", "after": "2026.12.0", "exact": True, "known": True},
            "releases": [_release("2026.12.2", B, offered=True, migrations=2, terms_version="2099-01-01"),
                         _release("2026.12.1", C, offered=True),
                         _release("2026.12.0", A, offered=False),
                         _release("2026.12.3", None, offered=False, verified=False, problem="bad_signature")]}
    data.update(extra)
    return data


def test_overview_offers_only_for_the_running_commit(tmp_path, app):
    deployed = {"id": "0bdef88f", "release": "2026.12.0", "at": None}
    with app.app_context():
        up = updates.overview(_status(tmp_path, **_listing()), deployed, now=NOW)
        assert up["newest"]["version"] == "2026.12.2" and up["path"] == ["2026.12.0", "2026.12.1", "2026.12.2"]
        assert up["migrations"] == 3 and not up["not_rolling"] and up["terms"] and not up["stale"]
        assert [h["version"] for h in up["held"]] == ["2026.12.3"]
        # a deploy since: the list was worked out for another commit, nothing offered
        moved = updates.overview(_status(tmp_path, **_listing()), dict(deployed, id="11111111"), now=NOW)
        assert not moved["current"] and moved["newest"] is None
        assert updates.overview(_status(tmp_path, **_listing()), deployed, now=NOW + timedelta(days=3))["stale"]
        assert updates.overview(_status(tmp_path, check=False), deployed, now=NOW)["off"]
        assert updates.overview(None, deployed) is None


def test_page_shows_the_section_first_and_only_reads(app, client, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "CONTAINER_STATS", _status(tmp_path, **_listing()))
    monkeypatch.setattr("app._deployed_at", lambda path=None: {"id": "0bdef88f", "release": "2026.12.0", "at": None,
                                                               "skipped": []})
    page = client.get("/admin/database").get_data(as_text=True)
    assert page.index('id="aktualisierung"') < page.index('id="container"')
    section = page.split('id="aktualisierung"', 1)[1].split("</section>", 1)[0]
    assert "2026.12.2" in section and "2026.12.0 → 2026.12.1 → 2026.12.2" in section
    assert "Signatur passt nicht" in section and "<form" not in section
