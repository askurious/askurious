"""Updates from Administration > Server, stage 3 (Ralf 2026-12-02): "Aktualisieren" now, rolling. The service
(deploy/docker/update_service.py) checks again, backs up when asked, then brings release after release in: unpacked
with the installation's files and modules, swap-code.sh (the same as deploy-docker.sh), askurious:previous kept,
restart.sh, the running commit checked. A stop before a migration rolls back (rollback.sh, the same as deploy-docker.sh
rollback); after one it halts and says so. Every run goes into update_run and ~/askurious-deploys.log."""
import io
import os
import subprocess
import tarfile

import pytest

from app.extensions import db
from app.models import UpdateRequest
from tests.platform.test_deploy_backup_logs import BASH, needs_bash
from tests.platform.test_updates import A, B, C, _deployed, _listing, _service, _status, _write

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _package(path, version):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ("deploy/docker/compose.yaml", "app/__init__.py", "instance_overlay/README.md"):
            data = f"# {version}\n".encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    path.write_bytes(buf.getvalue())
    return str(path)


class Server:
    """The service with stand-ins for what runs on the host: the checks, the scripts, docker, the database."""

    def __init__(self, tmp_path, monkeypatch, restart=0, migrate=False, back=0, backup=0, versions=("2026.12.1",)):
        self.home = tmp_path
        self.svc = svc = _service(tmp_path)
        _deployed(tmp_path, A, "2026.12.0")
        self.ran, self.sql, self.told = [], [], []
        self.db = "0132"
        self.manifests = []
        for i, v in enumerate(versions):
            commit = (B, C)[i % 2]
            pkg = _package(tmp_path / f"{v}.tar.gz", v)
            self.manifests.append(({"version": v, "commit": commit, "migrations": [{"revision": "0135"}]}, pkg))
        monkeypatch.setattr(svc, "preflight", lambda version: (True, [{"key": "space", "ok": True}], self.manifests))
        monkeypatch.setattr(svc, "alarm", self.told.append)
        monkeypatch.setattr(svc, "psql", lambda sql: self.sql.append(sql) or [])
        monkeypatch.setattr(svc, "database_version", lambda: self.db)
        self.current = None

        def script(path, *args, env=None, timeout=0):
            name = os.path.basename(path)
            self.ran.append(name)
            if name == "backup.sh":
                return backup
            if name == "swap-code.sh":
                new = tmp_path / "askurious.new"
                old = tmp_path / "askurious.old"
                if old.exists():
                    import shutil
                    shutil.rmtree(old)
                (tmp_path / "askurious").rename(old)
                new.rename(tmp_path / "askurious")
                return 0
            if name == "restart.sh":
                if migrate:
                    self.db = "0135"
                if restart == 0:
                    self.current = (tmp_path / "askurious" / "app" / "deployed_at.txt").read_text().split()[1]
                return restart
            if name == "rollback.sh":
                return back
            return 0

        monkeypatch.setattr(svc, "script", script)
        monkeypatch.setattr(svc, "swap", lambda: script("swap-code.sh"))
        monkeypatch.setattr(svc, "running_commit", lambda: self.current or "")
        real_run = subprocess.run
        monkeypatch.setattr(svc.subprocess, "run", lambda args, **kw: self.ran.append(" ".join(args)) or
                            type("R", (), {"returncode": 0})() if args and args[0] == "docker" else real_run(args, **kw))

    def request(self, **extra):
        r = {"id": 4, "kind": "update", "version": self.manifests[-1][0]["version"], "backup": True, "timing": "now",
             "user": 3}
        r.update(extra)
        return r

    def runs(self):
        return [s for s in self.sql if s.startswith("INSERT INTO update_run")]

    def log(self):
        p = self.home / "askurious-deploys.log"
        return p.read_text(encoding="utf-8") if p.exists() else ""


def test_an_update_runs_step_by_step_and_writes_its_protocol(tmp_path, monkeypatch):
    s = Server(tmp_path, monkeypatch, versions=("2026.12.1", "2026.12.2"))
    _write(str(tmp_path / "askurious-env" / "overlay" / "templates" / "public" / "_owner.html"), "owner\n")
    _write(str(tmp_path / "askurious-env" / "modules" / "m-1.0-py3-none-any.whl"), "wheel")
    assert s.svc.run_update(s.request()) == "ok"
    assert s.ran.count("restart.sh") == 2 and s.ran.index("backup.sh") < s.ran.index("swap-code.sh")
    assert "docker tag askurious:latest askurious:previous" in s.ran
    assert (tmp_path / "askurious" / "app" / "deployed_at.txt").read_text().split()[1:] == [C[:8], "release=2026.12.2"]
    assert (tmp_path / "askurious" / "instance_overlay" / "templates" / "public" / "_owner.html").exists()
    assert (tmp_path / "askurious" / "modules" / "m-1.0-py3-none-any.whl").exists()
    runs = s.runs()
    assert len(runs) == 2 and "'2026.12.0', '2026.12.1', true, 'ok'" in runs[0] and "'2026.12.1', '2026.12.2'" in runs[1]
    assert "(4, 3, " in runs[0]
    assert "update 2026.12.1 -> 2026.12.2 account=3 backup=yes result=ok" in s.log()
    assert not (tmp_path / "askurious-env" / "restart.lock").exists()
    assert s.told == ["Update to 2026.12.2 done"]


def test_a_stop_before_the_migration_rolls_back(tmp_path, monkeypatch):
    s = Server(tmp_path, monkeypatch, restart=1)
    assert s.svc.run_update(s.request(backup=False)) == "rolled_back"
    assert "backup.sh" not in s.ran and s.ran[-1] == "rollback.sh"
    assert "'rolled_back'" in s.runs()[0] and "rolled back" in s.told[0]


def test_a_stop_after_the_migration_halts_and_names_the_dump(tmp_path, monkeypatch):
    s = Server(tmp_path, monkeypatch, restart=1, migrate=True)
    assert s.svc.run_update(s.request()) == "halted"
    assert "rollback.sh" not in s.ran
    assert "'halted'" in s.runs()[0] and "askurious-before-deploy" in s.told[0] and "0135" in s.told[0]


def test_nothing_changes_when_the_backup_fails_or_another_restart_runs(tmp_path, monkeypatch):
    s = Server(tmp_path, monkeypatch, backup=1)
    assert s.svc.run_update(s.request()) == "failed"
    assert "swap-code.sh" not in s.ran and "restart.sh" not in s.ran
    s = Server(tmp_path / "b", monkeypatch)
    (tmp_path / "b" / "askurious-env").mkdir(parents=True)
    (tmp_path / "b" / "askurious-env" / "restart.lock").mkdir()
    assert s.svc.run_update(s.request()) == "refused"
    assert s.ran == [] and (tmp_path / "b" / "askurious-env" / "restart.lock").exists()   # not ours: left alone
    assert s.svc.run_update(s.request(timing="window")) == "refused"


def test_failed_checks_refuse_before_anything(tmp_path, monkeypatch):
    s = Server(tmp_path, monkeypatch)
    monkeypatch.setattr(s.svc, "preflight", lambda version: (False, [{"key": "postgres", "ok": False}], []))
    assert s.svc.run_update(s.request()) == "refused" and s.ran == []
    assert "'refused'" in s.runs()[0]


@needs_bash
def test_swap_code_links_the_env_and_keeps_the_folder_before(tmp_path):
    home = tmp_path / "home"
    _write(str(home / "askurious" / "app" / "deployed_at.txt"), "old\n")
    _write(str(home / "askurious.new" / "deploy" / "docker" / "compose.yaml"), "services: {}\n")
    _write(str(home / "askurious.new" / "deploy" / "docker" / "nginx" / "askurious.conf.template"), "x\n")
    _write(str(home / "askurious-env" / ".env"), "SECRET_KEY=x\n")
    script = os.path.join(HERE, "deploy", "docker", "swap-code.sh")
    wrap = ('p() { if command -v cygpath >/dev/null; then cygpath -u "$1"; else echo "$1"; fi; }; '
            'export HOME="$(p "$H")"; exec bash "$(p "$S")"')
    out = subprocess.run([BASH, "-c", wrap], env=dict(os.environ, H=str(home), S=script), capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert (home / "askurious.old" / "app" / "deployed_at.txt").read_text() == "old\n"
    assert (home / "askurious" / "deploy" / "docker" / "compose.yaml").exists() and not (home / "askurious.new").exists()
    assert (home / "askurious-env" / "nginx" / "askurious.conf.template").exists()
    deploy = open(os.path.join(HERE, "deploy", "docker", "deploy-docker.sh"), encoding="utf-8").read()
    assert "cat $DIR.new/deploy/docker/swap-code.sh" in deploy and 'rollback.sh"' in deploy


def test_update_start_takes_only_an_offered_version(app, client, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "CONTAINER_STATS", _status(tmp_path, **_listing()))
    monkeypatch.setitem(app.config, "UPDATE_FROM_WEB", True)
    monkeypatch.setattr("app._deployed_at", lambda path=None: {"id": "0bdef88f", "release": "2026.12.0", "at": None,
                                                               "skipped": []})
    page = client.post("/admin/database/update/start", data={"version": "2026.12.3"},
                       follow_redirects=True).get_data(as_text=True)
    assert "Diese Version wird nicht angeboten" in page
    client.post("/admin/database/update/start", data={"version": "2026.12.2"})
    with app.app_context():
        rows = db.session.scalars(db.select(UpdateRequest)).all()
        assert [(r.kind, r.version, r.backup, r.timing) for r in rows] == [("update", "2026.12.2", False, "now")]


def test_the_update_button_comes_after_a_passed_check_with_its_summary(app, client, tmp_path, monkeypatch):
    import json

    stats = _status(tmp_path, **_listing())
    (tmp_path / "stamps" / "update.json").write_text(json.dumps({
        "kind": "check", "version": "2026.12.2", "state": "done", "ok": True, "time": "2026-12-02T09:00:00Z",
        "items": [{"key": "space", "ok": True, "detail": {"free_gb": 41, "need_gb": 5}}]}), encoding="utf-8")
    monkeypatch.setitem(app.config, "CONTAINER_STATS", stats)
    monkeypatch.setitem(app.config, "UPDATE_FROM_WEB", True)
    monkeypatch.setattr("app._deployed_at", lambda path=None: {"id": "0bdef88f", "release": "2026.12.0", "at": None,
                                                               "skipped": []})
    page = client.get("/admin/database").get_data(as_text=True)
    section = page.split('id="aktualisierung"', 1)[1].split("</section>", 1)[0]
    assert "Auf 2026.12.2 aktualisieren?" in section and "data-confirm-danger" in section
    assert 'name="backup" value="1" checked' in section and "Neue Nutzungsbedingungen: ja." in section
    (tmp_path / "stamps" / "update.json").write_text(json.dumps({
        "kind": "update", "version": "2026.12.2", "state": "running", "steps": [
            {"key": "checks", "status": "done"}, {"key": "backup", "status": "running"}]}), encoding="utf-8")
    section = client.get("/admin/database").get_data(as_text=True).split('id="aktualisierung"', 1)[1]
    section = section.split("</section>", 1)[0]
    assert "Aktualisierung läuft" in section and "Sicherung von Datenbank und Uploads" in section
    assert "Auf 2026.12.2 aktualisieren?" not in section
