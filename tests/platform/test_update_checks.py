"""Updates from Administration > Server, stage 2 (Ralf 2026-12-02): a platform admin leaves a request "check" in
update_request (only with UPDATE_FROM_WEB=1, only an admin of the configuration); the service on the server takes it
(deploy/docker/update_service.py), reads only fixed words and a version from it, and checks without changing anything:
signature and sum of every package on the way, newer and containing the running state, space, restart.sh
--check-migrations of the new code, PostgreSQL major, add-on modules, the installation's files, restart.lock, jobs."""
import hashlib
import io
import json
import os
import tarfile
import zipfile

import pytest

from app.extensions import db
from app.models import UpdateRequest
from tests.platform.test_deploy_backup_logs import BASH, needs_bash
from tests.platform.test_updates import A, B, C, _deployed, _service, _status, _listing, _write

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --- requests from the database -----------------------------------------------------------------------------------

def _psql(svc, monkeypatch, row):
    sent = []

    def psql(sql):
        sent.append(sql)
        if sql.startswith("SELECT id, kind"):
            return [row] if row else []
        if "RETURNING id" in sql:
            return [[row[0]]]
        return []

    monkeypatch.setattr(svc, "psql", psql)
    return sent


def test_a_request_is_taken_only_with_fixed_words(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    sent = _psql(svc, monkeypatch, ["7", "check", "2026.12.1", "t", "now", "3"])
    assert svc.take_request() == {"id": 7, "kind": "check", "version": "2026.12.1", "backup": True, "timing": "now",
                                  "user": 3}
    assert "state = 'taken'" in sent[1] and "WHERE id = 7 AND state = 'open'" in sent[1]
    for bad in (["8", "check", "2026.12.1; DROP TABLE x", "t", "now", "3"], ["8", "rm", "", "t", "now", "3"],
                ["8", "check", "", "t", "tomorrow", "3"], ["8", "check", "", "yes", "now", "3"]):
        sent = _psql(svc, monkeypatch, bad)
        assert svc.take_request() is None
        assert "state = 'refused'" in sent[1] and "DROP" not in sent[1]


def test_without_update_from_web_every_request_is_refused(tmp_path, monkeypatch):
    svc = _service(tmp_path)
    sent = _psql(svc, monkeypatch, ["7", "check", "", "t", "now", "3"])
    assert svc.serve()
    assert "state = 'refused'" in sent[-1]
    state = json.loads((tmp_path / "askurious-status" / "update.json").read_text(encoding="utf-8"))
    assert state["items"][0]["key"] == "from_web" and not state["ok"]


# --- the checks ---------------------------------------------------------------------------------------------------

def _package(tmp_path, migrations):
    """A package as tools/release_manifest.py makes it: restart.sh and the migrations of the new code."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        def add(name, text):
            data = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        add("deploy/docker/restart.sh", open(os.path.join(HERE, "deploy", "docker", "restart.sh"), encoding="utf-8")
            .read())
        for rev, down, rolling in migrations:
            add(f"migrations/versions/{rev}_x.py", f"revision = '{rev}'\ndown_revision = {down!r}\n"
                + ("ROLLING = True\n" if rolling else ""))
    return buf.getvalue()


def _server(tmp_path, monkeypatch, migrations=(("0001", None, False), ("0002", "0001", True)), db_version="0001",
            major=18):
    svc = _service(tmp_path)
    monkeypatch.setattr(svc, "BASH", BASH)
    _deployed(tmp_path, A, "2026.12.0")
    _write(str(tmp_path / "askurious" / "licence.md"), "Version: 2026-11-18\n")
    listing = _listing(commit=A[:8])
    (tmp_path / "askurious-status").mkdir(exist_ok=True)
    (tmp_path / "askurious-status" / "releases.json").write_text(json.dumps(listing), encoding="utf-8")
    data = _package(tmp_path, migrations)
    manifests = {}
    for entry in listing["releases"]:
        if entry.get("offered"):
            manifests[entry["version"]] = {
                "format": 1, "version": entry["version"], "commit": entry["commit"],
                "package": f"askurious-{entry['version']}.tar.gz", "sha256": hashlib.sha256(data).hexdigest(),
                "migrations": [{"revision": "0002", "rolling": True}], "migration_head": migrations[-1][0],
                "postgres": [17, 18], "plugin_api": "1.0", "terms_version": entry["terms_version"],
                "whisper_image_changed": False}
    monkeypatch.setattr(svc, "fetch_manifest", lambda v: (manifests.get(v), {f"askurious-{v}.tar.gz": v}))
    monkeypatch.setattr(svc, "fetch", lambda url, limit: data)
    monkeypatch.setattr(svc, "compare", lambda base, head: "ahead")
    monkeypatch.setattr(svc, "database_version", lambda: db_version)
    monkeypatch.setattr(svc, "postgres_major", lambda: major)
    monkeypatch.setattr(svc, "jobs_running", lambda: 2)
    monkeypatch.setattr(svc, "refresh", lambda: None)
    monkeypatch.setattr(svc.shutil, "disk_usage", lambda p: type("U", (), {"free": 40 * 1024 ** 3})())
    return svc


def _items(out):
    return {i["key"]: i for i in out["items"]}


@needs_bash
def test_the_checks_pass_step_by_step_and_change_nothing(tmp_path, monkeypatch):
    svc = _server(tmp_path, monkeypatch)
    out = svc.check(version="2026.12.2")
    items = _items(out)
    assert out["ok"], out["items"]
    assert out["path"] == ["2026.12.1", "2026.12.2"]                              # every release on the way
    assert items["migrations"]["ok"] and items["migrations"]["detail"]["pending"] == 2
    assert items["space"]["detail"] == {"free_gb": 40.0, "need_gb": 5.0}
    assert items["jobs"]["ok"] is None and items["jobs"]["detail"]["n"] == 2
    assert items["terms"]["detail"]["version"] == "2099-01-01"                    # a new version of the terms
    assert sorted(os.listdir(tmp_path / "askurious-update")) == ["askurious-2026.12.1.tar.gz",
                                                                  "askurious-2026.12.2.tar.gz"]
    assert not (tmp_path / "askurious" / "deploy").exists()                       # the running code untouched


@needs_bash
def test_a_migration_that_does_not_roll_stops_the_check(tmp_path, monkeypatch):
    svc = _server(tmp_path, monkeypatch, migrations=(("0001", None, False), ("0002", "0001", False)))
    out = svc.check(version="2026.12.2")
    assert not out["ok"] and _items(out)["migrations"]["ok"] is False


def test_what_the_server_lacks_stops_the_check(tmp_path, monkeypatch):
    svc = _server(tmp_path, monkeypatch, major=16)
    monkeypatch.setattr(svc.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0})())
    (tmp_path / "askurious-env").mkdir(exist_ok=True)
    (tmp_path / "askurious-env" / "overlay-required").write_text("", encoding="utf-8")
    (tmp_path / "askurious-env" / "restart.lock").mkdir()
    items = _items(svc.check(version="2026.12.2"))
    assert items["postgres"]["ok"] is False and items["overlay"]["ok"] is False and items["lock"]["ok"] is False
    (tmp_path / "askurious-env" / "overlay" / "templates").mkdir(parents=True)
    assert _items(svc.check(version="2026.12.2"))["overlay"]["ok"]


def test_a_version_not_offered_or_a_package_with_another_sum_stops_at_once(tmp_path, monkeypatch):
    svc = _server(tmp_path, monkeypatch)
    out = svc.check(version="2026.12.3")                                          # listed, but not signed
    assert not out["ok"] and [i["key"] for i in out["items"]] == ["offered"]
    monkeypatch.setattr(svc, "fetch", lambda url, limit: b"something else")
    out = svc.check(version="2026.12.1")
    assert not out["ok"] and _items(out)["package"]["ok"] is False
    assert not os.listdir(tmp_path / "askurious-update")                          # nothing kept that does not match


def test_a_package_may_not_reach_outside_its_folder(tmp_path):
    svc = _service(tmp_path)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo("../evil")
        info.size = 0
        tar.addfile(info, io.BytesIO(b""))
    path = tmp_path / "p.tar.gz"
    path.write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        svc.unpack(str(path), str(tmp_path / "out"))
    assert not (tmp_path / "evil").exists()


def _wheel(path, api):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mymod-1.0.dist-info/entry_points.txt", "[askurious.plugins]\nmymod = mymod.plugin:setup\n")
        z.writestr("mymod/plugin.py", f"ASKURIOUS_API = {api!r}\n" if api else "x = 1\n")


def test_modules_must_fit_the_interface_and_their_sums(tmp_path):
    svc = _service(tmp_path)
    folder = tmp_path / "askurious-env" / "modules"
    folder.mkdir(parents=True)
    _wheel(folder / "mymod-1.0-py3-none-any.whl", "1.1")
    assert svc.modules_state("1.0") == ([{"name": "mymod", "api": "1.1", "ok": False}], False)
    digest = hashlib.sha256((folder / "mymod-1.0-py3-none-any.whl").read_bytes()).hexdigest()
    (folder / "requirements.txt").write_text(f"./modules/mymod-1.0-py3-none-any.whl --hash=sha256:{digest}\n",
                                             encoding="utf-8")
    assert svc.modules_state("1.2") == ([{"name": "mymod", "api": "1.1", "ok": True}], True)
    assert not svc.api_fits("2", "1.4") and svc.api_fits(1, "1.0") and not svc.api_fits("x", "1.0")


# --- the page -----------------------------------------------------------------------------------------------------

def test_check_needs_update_from_web_and_leaves_one_request(app, client, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "CONTAINER_STATS", _status(tmp_path, **_listing()))
    assert client.post("/admin/database/update/check").status_code == 403         # UPDATE_FROM_WEB not set
    monkeypatch.setitem(app.config, "UPDATE_FROM_WEB", True)
    client.post("/admin/database/update/check", data={"version": "2026.12.2"})
    with app.app_context():
        rows = db.session.scalars(db.select(UpdateRequest)).all()
        assert [(r.kind, r.version, r.state) for r in rows] == [("check", "2026.12.2", "open")]
    page = client.post("/admin/database/update/check", follow_redirects=True).get_data(as_text=True)
    assert "Ein Auftrag läuft schon" in page
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(UpdateRequest.id))) == 1
    section = page.split('id="aktualisierung"', 1)[1].split("</section>", 1)[0]
    assert "Auftrag wartet auf den Dienst" in section


def test_the_checks_stand_on_the_page(app, client, tmp_path, monkeypatch):
    stats = _status(tmp_path, **_listing())
    (tmp_path / "stamps" / "update.json").write_text(json.dumps({
        "kind": "check", "version": "2026.12.2", "state": "done", "ok": False, "time": "2026-12-02T09:00:00Z",
        "items": [{"key": "space", "ok": True, "detail": {"free_gb": 41, "need_gb": 5}},
                  {"key": "postgres", "ok": False, "detail": {"major": 16, "tested": [17, 18]}}]}), encoding="utf-8")
    monkeypatch.setitem(app.config, "CONTAINER_STATS", stats)
    page = client.get("/admin/database").get_data(as_text=True)
    section = page.split('id="aktualisierung"', 1)[1].split("</section>", 1)[0]
    assert "Prüfung nicht bestanden" in section and "Platz: 41 GB frei, nötig 5 GB" in section
    assert "PostgreSQL 16, vom Release getestet: 17, 18" in section
    assert "UPDATE_FROM_WEB=1 in der .env schaltet sie ein" in section and "<form" not in section
