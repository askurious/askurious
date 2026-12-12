"""Updates of this installation from Administration > Server, section "Aktualisierung": the service on the host.

update.sh runs this file every minute from the crontab of the server user (deploy-docker.sh puts the line there),
with the host's python3 and nothing but its standard library. The web app takes no part in it beyond reading what
this writes: it has no Docker socket, no writable folder of the host and no key. What this service writes goes to
~/askurious-status, the folder the researchers' container sees read-only (/stamps, as containers.json and
backups.json; app/updates.py reads it):

  releases.json   once a day (UPDATE_CHECK=0 in the .env switches it off): the releases of the platform on GitHub,
                  each with its signed manifest (tools/release_manifest.py, checked with `ssh-keygen -Y verify`
                  against ~/askurious-env/release-signers), what this server runs (app/deployed_at.txt: the commit
                  and, after a release, the line release=<version>) and which releases are newer than that and
                  contain it (GitHub's compare): only those are offered, never an older one.
  update.json     the state of the last request: for an update its steps (checks, backup, then per release the new
                  code folder, the rolling restart), for "Prüfen" and before every update the list of checks before an update (nothing changes):
                  signature and sha256 of each package on the way, a newer version that contains the running commit,
                  free disk space, restart.sh --check-migrations of the new code against the database's version, the
                  PostgreSQL major among those the release was tested with, add-on modules (~/askurious-env/modules)
                  against the release's interface, the installation's files (~/askurious-env/overlay) where
                  ~/askurious-env/overlay-required asks for them, no restart.lock, and the background work under way.

Requests come from the table update_request (a platform admin under Administration > Server, only with
UPDATE_FROM_WEB=1 in the .env), read with `docker compose exec -T db psql`. From a request the service takes only the
kind (check, update), a version that must be one of the offered releases with a signed manifest, the switch backup and
a time from a fixed list; nothing else.

Usage: python3 update_service.py tick           what the crontab runs: a request waiting, else the release list when
                                                it is a day old
       python3 update_service.py releases       the release list now
       python3 update_service.py check [<ver>]  the checks before an update to <ver> (default: the newest offered)

Nothing here comes from the database or from a page beyond a version that must be in a signed manifest: no path, no
command, no address. GitHub sees the server's IP address and these requests, nothing about people.
"""
import configparser
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone

VERSION = re.compile(r"^(\d{4})\.(\d{2})\.(\d+)$")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NAMESPACE = "askurious-release"          # tools/release_manifest.py signs with it
DEFAULT_REPO = "askurious/askurious"
API = "https://api.github.com"
REFRESH = 24 * 3600                      # the release list once a day
RETRY = 3600                             # after a failed one: an hour, not every minute (GitHub's limit is 60 an hour)
KEEP = 10                                # releases in the list, newest first
MAX_MANIFEST = 200_000
MAX_SIGNATURE = 8192
TIMEOUT = 20
AGENT = "askurious-update"
BASH = "bash"                            # a test names the bash it has
MAX_PACKAGE = 200_000_000
MIN_FREE_GB = 5                          # UPDATE_MIN_FREE_GB in the .env: an image build and the folders need room
KINDS = ("check", "update")
TIMINGS = ("now", "window")

HOME = os.environ.get("HOME") or os.path.expanduser("~")


def setup(home):
    """The folders of the server user (a test gives its own)."""
    global HOME, CODE, ENV_DIR, STATUS, SIGNERS, WORK
    HOME = home
    CODE = os.path.join(home, "askurious")
    ENV_DIR = os.path.join(home, "askurious-env")
    STATUS = os.path.join(home, "askurious-status")
    SIGNERS = os.path.join(ENV_DIR, "release-signers")
    WORK = os.path.join(home, "askurious-update")     # the packages fetched, only the server user reads them


setup(HOME)


def now():
    return datetime.now(timezone.utc)


def stamp(t=None):
    return (t or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text):
    try:
        return datetime.strptime(text or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def version_key(version):
    m = VERSION.match(version or "")
    return tuple(int(x) for x in m.groups()) if m else None


def env_value(name):
    """A setting of the .env as compose sees it: the environment first, then the last line (as compose-env.sh)."""
    value = os.environ.get(name, "")
    if not value:
        try:
            with open(os.path.join(ENV_DIR, ".env"), encoding="utf-8") as f:
                for line in f:
                    if line.startswith(name + "="):
                        value = line[len(name) + 1:].strip()
        except OSError:
            pass
    return value.strip().strip("\"'")


def check_on():
    return env_value("UPDATE_CHECK") != "0"


def repo():
    value = env_value("UPDATE_REPO") or DEFAULT_REPO
    return value if REPO_NAME.match(value) else DEFAULT_REPO


def deployed():
    """What app/deployed_at.txt of the running code folder says: {"at", "commit", "release"}."""
    try:
        with open(os.path.join(CODE, "app", "deployed_at.txt"), encoding="utf-8") as f:
            lines = f.read().split()
    except OSError:
        lines = []
    commit = lines[1] if len(lines) > 1 and COMMIT.match(lines[1]) else ""
    release = next((line[len("release="):] for line in lines[2:] if line.startswith("release=")
                    and version_key(line[len("release="):])), None)
    return {"at": lines[0] if lines else None, "commit": commit, "release": release}


# --- GitHub ---------------------------------------------------------------------------------------------------------

class Unreachable(Exception):
    """GitHub did not answer as it should; the message is a short code for the page."""


class _HttpsRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to another https address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not str(newurl).startswith("https://"):
            raise urllib.error.HTTPError(newurl, code, "redirect away from https", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_https_only = urllib.request.build_opener(_HttpsRedirects)


def fetch(url, limit):
    """The body of `url` (https only), at most `limit` bytes."""
    if not url.startswith("https://"):
        raise Unreachable("not_https")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with _https_only.open(req, timeout=TIMEOUT) as r:  # noqa: S310 - https only, checked above and per redirect
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise Unreachable(f"http_{e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise Unreachable("unreachable") from e
    if len(data) > limit:
        raise Unreachable("too_large")
    return data


def fetch_json(url, limit=2_000_000):
    try:
        return json.loads(fetch(url, limit).decode("utf-8"))
    except ValueError as e:
        raise Unreachable("not_json") from e


def compare(base, head):
    """GitHub's word for head against base: "ahead" (head contains base and more), "identical", "behind",
    "diverged"; None when GitHub does not know one of them (a commit that never went to GitHub)."""
    if not (COMMIT.match(base or "") and COMMIT.match(head or "")):
        return None
    try:
        data = fetch_json(f"{API}/repos/{repo()}/compare/{base}...{head}?per_page=1", 5_000_000)
    except Unreachable as e:
        if str(e) in ("http_404", "http_422"):
            return None
        raise
    status = data.get("status") if isinstance(data, dict) else None
    return status if status in ("ahead", "identical", "behind", "diverged") else None


def verify(data, signature):
    """True when `signature` (ssh-keygen -Y sign) holds for `data` against the signers' file."""
    if not os.path.isfile(SIGNERS) or not signature:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        sig = os.path.join(tmp, "manifest.sig")
        with open(sig, "wb") as f:
            f.write(signature)
        try:
            out = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", SIGNERS, "-I", NAMESPACE, "-n", NAMESPACE,
                                  "-s", sig], input=data, capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return False
    return out.returncode == 0


def manifest_problems(manifest, version):
    """What makes a manifest unusable for `version`; [] when it holds."""
    if not isinstance(manifest, dict) or manifest.get("format") != 1:
        return ["format"]
    problems = []
    if manifest.get("version") != version:
        problems.append("version")
    if not COMMIT.match(str(manifest.get("commit") or "")) or len(manifest.get("commit") or "") != 40:
        problems.append("commit")
    if not re.match(r"^[0-9a-f]{64}$", str(manifest.get("sha256") or "")):
        problems.append("sha256")
    if manifest.get("package") != f"askurious-{version}.tar.gz":
        problems.append("package")
    return problems


def read_release(rel):
    """One release of GitHub's list as an entry of releases.json; None for what is no platform release."""
    version = rel.get("tag_name") or ""
    if rel.get("draft") or rel.get("prerelease") or not version_key(version):
        return None
    assets = {a.get("name"): a.get("browser_download_url") or "" for a in rel.get("assets") or []}
    entry = {"version": version, "published": rel.get("published_at"), "commit": None, "verified": False,
             "problem": None, "notes_url": f"https://github.com/{repo()}/releases/tag/{version}"}
    name = f"askurious-{version}.manifest.json"
    if name not in assets:
        entry["problem"] = "no_manifest"
        return entry
    if name + ".sig" not in assets:
        entry["problem"] = "unsigned"
        return entry
    data = fetch(assets[name], MAX_MANIFEST)
    signature = fetch(assets[name + ".sig"], MAX_SIGNATURE)
    if not os.path.isfile(SIGNERS):
        entry["problem"] = "no_signers"
        return entry
    if not verify(data, signature):
        entry["problem"] = "bad_signature"
        return entry
    try:
        manifest = json.loads(data.decode("utf-8"))
    except ValueError:
        manifest = None
    if manifest_problems(manifest, version):
        entry["problem"] = "bad_manifest"
        return entry
    migrations = [m for m in manifest.get("migrations") or [] if isinstance(m, dict)]
    entry.update({
        "verified": True, "commit": manifest["commit"], "sha256": manifest["sha256"], "size": manifest.get("size"),
        "migration_head": manifest.get("migration_head"), "migrations": len(migrations),
        "not_rolling": [str(m.get("revision")) for m in migrations if not m.get("rolling")],
        "previous": manifest.get("previous"), "plugin_api": manifest.get("plugin_api"),
        "postgres": [int(p) for p in manifest.get("postgres") or [] if str(p).isdigit()],
        "terms_version": manifest.get("terms_version"),
        "transcribe_image_changed": bool(manifest.get("transcribe_image_changed") or manifest.get("whisper_image_changed")),
        "notes_url": manifest.get("notes_url") if str(manifest.get("notes_url") or "").startswith(
            f"https://github.com/{repo()}/") else entry["notes_url"],
    })
    return entry


def place(entries, running):
    """Where the running code stands among the verified releases, and which are offered: {"after": version or None,
    "exact": bool, "known": bool}; sets "offered" on each entry. Only a release newer than the newest one the running
    commit contains, and that itself contains the running commit, is offered: never an older one, never one beside
    it (a hotfix that is not in it)."""
    commit = running.get("commit") or ""
    good = sorted((e for e in entries if e["verified"]), key=lambda e: version_key(e["version"]), reverse=True)
    for e in entries:
        e["offered"] = False
    where = {"after": None, "exact": False, "known": bool(commit)}
    if not commit:
        return where
    for e in good:
        if e["commit"].startswith(commit):  # the line release= says the same; the commit decides
            where.update(after=e["version"], exact=True)
            break
        status = compare(e["commit"], commit)
        if status is None:
            where["known"] = False  # GitHub does not know the running commit: nothing can be offered safely
            return where
        if status in ("ahead", "identical"):
            where.update(after=e["version"], exact=status == "identical")
            break
    floor = version_key(where["after"]) if where["after"] else None
    for e in good:
        if floor is not None and version_key(e["version"]) <= floor:
            continue
        status = compare(commit, e["commit"])
        if status == "ahead":
            e["offered"] = True
        elif status is None:
            e["problem"] = "unknown_commit"
        else:
            e["problem"] = "not_after_running"
    return where


def write_status(name, data):
    """A file of ~/askurious-status, written whole and then renamed, readable for the app's container."""
    os.makedirs(STATUS, exist_ok=True)
    path = os.path.join(STATUS, name)
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.chmod(part, 0o644)
    os.replace(part, path)


def read_status(name):
    try:
        with open(os.path.join(STATUS, name), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def refresh():
    """The release list now, into releases.json. A failure keeps the list of before and says why."""
    before = read_status("releases.json")
    out = {"check": True, "repo": repo(), "tried": stamp(), "time": before.get("time"), "error": None,
           "signers": os.path.isfile(SIGNERS), "running": before.get("running"),
           "releases": before.get("releases") or []}
    running = deployed()
    try:
        listed = fetch_json(f"{API}/repos/{repo()}/releases?per_page=30")
        if not isinstance(listed, list):
            raise Unreachable("not_a_list")
        entries = [e for e in (read_release(r) for r in listed if isinstance(r, dict)) if e]
        entries.sort(key=lambda e: version_key(e["version"]), reverse=True)
        entries = entries[:KEEP]
        where = place(entries, running)
    except Unreachable as e:
        out["error"] = str(e)
        write_status("releases.json", out)
        return out
    where.update(commit=running["commit"], release=running["release"])
    out.update(time=out["tried"], running=where, releases=entries)
    write_status("releases.json", out)
    # a new release says so once in the operators' Slack channel, nowhere else (no banner, nothing installed)
    told = {e["version"] for e in before.get("releases") or [] if e.get("offered")}
    fresh = [e["version"] for e in entries if e.get("offered") and e["version"] not in told]
    if fresh:
        alarm(f"New release {max(fresh, key=version_key)} of Askurious: Administration > Server, section Aktualisierung")
    return out


def alarm(text):
    """A line to the operators' Slack channel (alarm.sh next to this file); never stops anything."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "alarm.sh")
    try:
        subprocess.run([BASH, script, text], timeout=30, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def tick():
    """What the crontab runs every minute: a request waiting in the database first; else the release list when it
    is a day old (an hour after a failure)."""
    if serve():
        return
    if not check_on():
        if read_status("releases.json").get("check") is not False:
            write_status("releases.json", {"check": False, "tried": stamp()})
        return
    before = read_status("releases.json")
    last = parse_time(before.get("time")) if before.get("check") else None
    tried = parse_time(before.get("tried")) if before.get("check") else None
    t = time.time()
    # a day old, or the code changed since (a deploy): the offers were worked out for another commit
    moved = (before.get("running") or {}).get("commit") != deployed()["commit"]
    due = last is None or t - last.timestamp() >= REFRESH or moved
    failed_lately = tried is not None and (last is None or tried > last) and t - tried.timestamp() < RETRY
    if due and not failed_lately:
        refresh()


# --- the database: requests and the protocol ------------------------------------------------------------------------

class NoDatabase(Exception):
    """psql did not answer; the request waits for the next minute."""


def psql(sql):
    """One statement against the platform's database, as restart.sh asks it (`docker compose exec -T db psql`); the
    rows as lists of fields. The statement is built here from fixed words and checked numbers only."""
    folder = os.path.join(CODE, "deploy", "docker")
    try:
        out = subprocess.run(
            [BASH, "-c", '. ./compose-env.sh >/dev/null && exec docker compose exec -T db psql -U askurious '
                           '-d askurious -AtX -F "|" -v ON_ERROR_STOP=1 -c "$1"', "psql", sql],
            cwd=folder, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NoDatabase(str(e)) from e
    if out.returncode != 0:
        raise NoDatabase(out.stderr.strip()[-300:])
    return [line.split("|") for line in out.stdout.splitlines() if line.strip()]


def take_request():
    """The oldest open request, taken (state "taken"): {"id", "kind", "version", "backup", "timing", "user"}; None
    when none waits. A row that does not fit the fixed words is refused, never read further."""
    rows = psql("SELECT id, kind, coalesce(version, ''), backup, timing, coalesce(user_id, 0) FROM update_request "
                "WHERE state = 'open' ORDER BY id LIMIT 1")
    if not rows:
        return None
    rid, kind, version, backup, timing, user = (rows[0] + [""] * 6)[:6]
    if not rid.isdigit():
        return None
    good = (kind in KINDS and timing in TIMINGS and backup in ("t", "f") and user.isdigit()
            and (version == "" or version_key(version)))
    state = "taken" if good else "refused"
    ends = "" if good else ", finished_at = timezone('utc', now())"
    taken = psql(f"UPDATE update_request SET state = '{state}', taken_at = timezone('utc', now()){ends} "
                 f"WHERE id = {int(rid)} AND state = 'open' RETURNING id")
    if not taken or not good:
        return None
    return {"id": int(rid), "kind": kind, "version": version or None, "backup": backup == "t", "timing": timing,
            "user": int(user) or None}


def finish_request(rid, state):
    if state not in ("done", "failed", "refused"):
        raise ValueError(state)
    psql(f"UPDATE update_request SET state = '{state}', finished_at = timezone('utc', now()) WHERE id = {int(rid)}")


def database_version():
    rows = psql("SELECT version_num FROM alembic_version")
    version = rows[0][0].strip() if rows else ""
    return version if re.match(r"^[0-9A-Za-z_]{1,40}$", version) else ""


def postgres_major():
    rows = psql("SHOW server_version_num")
    value = rows[0][0].strip() if rows else ""
    return int(value) // 10000 if value.isdigit() else None


def jobs_running():
    rows = psql("SELECT count(*) FROM background_job WHERE state = 'running'")
    value = rows[0][0].strip() if rows else ""
    return int(value) if value.isdigit() else 0


# --- the checks before an update ------------------------------------------------------------------------------------

def from_web():
    """UPDATE_FROM_WEB=1 in the .env: requests from the page count. Without it every request is refused here too,
    whatever the database holds."""
    return env_value("UPDATE_FROM_WEB") == "1"


def steps_to(version):
    """The offered releases from the running state up to `version`, oldest first, from releases.json (verified and
    offered only); [] when `version` is not offered."""
    listing = read_status("releases.json")
    offered = sorted((e for e in listing.get("releases") or [] if e.get("offered") and e.get("verified")),
                     key=lambda e: version_key(e["version"]))
    if version is None and offered:
        version = offered[-1]["version"]
    if version not in [e["version"] for e in offered]:
        return []
    return [e for e in offered if version_key(e["version"]) <= version_key(version)]


def fetch_manifest(version):
    """The signed manifest of `version` (fetched and checked again: releases.json is only a list)."""
    rel = fetch_json(f"{API}/repos/{repo()}/releases/tags/{version}")
    assets = {a.get("name"): a.get("browser_download_url") or "" for a in (rel or {}).get("assets") or []}
    name = f"askurious-{version}.manifest.json"
    if name not in assets or name + ".sig" not in assets or f"askurious-{version}.tar.gz" not in assets:
        return None, assets
    data = fetch(assets[name], MAX_MANIFEST)
    if not verify(data, fetch(assets[name + ".sig"], MAX_SIGNATURE)):
        return None, assets
    try:
        manifest = json.loads(data.decode("utf-8"))
    except ValueError:
        return None, assets
    return (None if manifest_problems(manifest, version) else manifest), assets


def fetch_package(manifest, assets):
    """The package of a manifest into ~/askurious-update, kept only when its sha256 is the signed one: the path."""
    os.makedirs(WORK, mode=0o700, exist_ok=True)
    path = os.path.join(WORK, manifest["package"])
    if os.path.isfile(path) and sha256_of(path) == manifest["sha256"]:
        return path
    data = fetch(assets.get(manifest["package"]) or "", MAX_PACKAGE)
    if hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        return None
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return path


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_members(tar):
    """The members of a package that stay inside the folder: no absolute path, no "..", no device; links only to
    a place inside."""
    for m in tar.getmembers():
        name = m.name
        if name.startswith("/") or ".." in name.split("/") or m.isdev():
            raise ValueError(f"unsafe member {name}")
        if (m.issym() or m.islnk()) and (m.linkname.startswith("/") or ".." in m.linkname.split("/")):
            raise ValueError(f"unsafe link {name}")
        yield m


def unpack(package, folder):
    os.makedirs(folder, exist_ok=True)
    with tarfile.open(package, "r:gz") as tar:
        # members checked above; the "data" filter of Python 3.12 and later also drops set-user-ID bits and modes
        # a package never needs
        extra = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        tar.extractall(folder, members=list(safe_members(tar)), **extra)  # noqa: S202


def api_fits(stated, offered):
    """As app/plugins.py fits: a module written for `stated` works with the interface `offered` ("1.0")."""
    def parts(text):
        bits = str(text or "").strip().split(".")
        if not 1 <= len(bits) <= 2 or not all(b.isdigit() for b in bits):
            return None
        return int(bits[0]), int(bits[1]) if len(bits) == 2 else 0
    need, have = parts(stated), parts(offered)
    return need is not None and have is not None and need[0] == have[0] and need[1] <= have[1]


def module_api(wheel):
    """(name, ASKURIOUS_API) of an add-on module's wheel: its entry point of askurious.plugins and the line in that
    module; (name, None) when it names none."""
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
        points = next((n for n in names if n.endswith(".dist-info/entry_points.txt")), None)
        if not points:
            return os.path.basename(wheel), None
        cp = configparser.ConfigParser()
        cp.read_string(z.read(points).decode("utf-8"))
        if not cp.has_section("askurious.plugins"):
            return os.path.basename(wheel), None
        name, target = next(iter(cp.items("askurious.plugins")))
        module = target.split(":")[0].strip().replace(".", "/")
        for candidate in (module + ".py", module + "/__init__.py"):
            if candidate in names:
                m = re.search(r"""^ASKURIOUS_API\s*=\s*['"]?([0-9.]+)""", z.read(candidate).decode("utf-8"), re.M)
                return name, m.group(1) if m else None
    return name, None


def modules_state(plugin_api):
    """The add-on modules waiting in ~/askurious-env/modules (wheels with requirements.txt and their sha256, as
    deploy-docker.sh builds them): [{"name", "api", "ok"}], and whether every wheel has its hash."""
    folder = os.path.join(ENV_DIR, "modules")
    wheels = sorted(f for f in os.listdir(folder) if f.endswith(".whl")) if os.path.isdir(folder) else []
    hashes = {}
    try:
        with open(os.path.join(folder, "requirements.txt"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\./modules/(\S+\.whl) --hash=sha256:([0-9a-f]{64})\s*$", line.strip())
                if m:
                    hashes[m.group(1)] = m.group(2)
    except OSError:
        pass
    found, hashed = [], True
    for w in wheels:
        path = os.path.join(folder, w)
        if hashes.get(w) != sha256_of(path):
            hashed = False
        name, api = module_api(path)
        found.append({"name": name, "api": api, "ok": api is None or api_fits(api, plugin_api)})
    return found, hashed


def overlay_state():
    """(needed, there): ~/askurious-env/overlay-required asks for the installation's files in ~/askurious-env/overlay
    (templates/ at least, as deploy-docker.sh's INSTANCE_OVERLAY_SRC)."""
    needed = os.path.isfile(os.path.join(ENV_DIR, "overlay-required"))
    return needed, os.path.isdir(os.path.join(ENV_DIR, "overlay", "templates"))


def running_terms():
    try:
        with open(os.path.join(CODE, "licence.md"), encoding="utf-8") as f:
            m = re.search(r"^Version:\s*(\S+)", f.read(), re.M)
    except OSError:
        return None
    return m.group(1) if m else None


def preflight(version):
    """The checks before an update to `version`, step by step from the running state; nothing changes. (ok, items,
    steps with their manifests and packages)."""
    items = []

    def item(key, ok, **detail):
        items.append({"key": key, "ok": ok, "detail": detail})
        return ok

    steps = steps_to(version)
    if not item("offered", bool(steps), version=version or ""):
        return False, items, []
    manifests = []
    for step in steps:
        manifest, assets = fetch_manifest(step["version"])
        package = fetch_package(manifest, assets) if manifest and manifest["commit"] == step["commit"] else None
        manifests.append((manifest, package))
        if not item("package", bool(package), version=step["version"]):
            return False, items, []
    final = manifests[-1][0]
    running = deployed()["commit"]
    item("newer", compare(running, final["commit"]) == "ahead", version=final["version"], running=running)
    need = max(int(env_value("UPDATE_MIN_FREE_GB") or MIN_FREE_GB), 1) * 1024 ** 3
    free = shutil.disk_usage(HOME).free
    item("space", free >= need, free_gb=round(free / 1024 ** 3, 1), need_gb=round(need / 1024 ** 3, 1))
    current = database_version()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        unpack(manifests[-1][1], tmp)
        out = subprocess.run([BASH, os.path.join(tmp, "deploy", "docker", "restart.sh"), "--check-migrations",
                              current], capture_output=True, text=True, timeout=120, cwd=tmp)
    pending = sum(len(m.get("migrations") or []) for m, _ in manifests)
    item("migrations", bool(current) and out.returncode == 0, current=current, pending=pending,
         head=final.get("migration_head") or "")
    major = postgres_major()
    tested = [int(p) for p in final.get("postgres") or [] if str(p).isdigit()]
    item("postgres", major in tested, major=major, tested=tested)
    modules, hashed = modules_state(final.get("plugin_api"))
    item("modules", hashed and all(m["ok"] for m in modules), modules=modules, hashed=hashed,
         api=final.get("plugin_api") or "")
    needed, there = overlay_state()
    item("overlay", there or not needed, needed=needed)
    item("lock", not os.path.isdir(os.path.join(ENV_DIR, "restart.lock")))
    item("jobs", None, n=jobs_running())
    terms = final.get("terms_version")
    if terms and terms != running_terms():
        item("terms", None, version=terms)
    # "whisper_image_changed": the key of the manifests until 2026-12
    if any(m.get("transcribe_image_changed") or m.get("whisper_image_changed") for m, _ in manifests):
        item("transcribe", None)
    ok = all(i["ok"] is not False for i in items)
    return ok, items, manifests


def check(request=None, version=None):
    """A request "check": the release list now, then the checks, into update.json."""
    started = stamp()
    rid = request["id"] if request else None
    target = request["version"] if request else version
    write_status("update.json", {"kind": "check", "request": rid, "version": target, "started": started,
                                 "state": "running", "items": []})
    try:
        if check_on():
            refresh()
        ok, items, manifests = preflight(target)
    except (Unreachable, NoDatabase, OSError, ValueError, subprocess.SubprocessError, tarfile.TarError,
            zipfile.BadZipFile) as e:
        ok, items, manifests = False, [{"key": "error", "ok": False, "detail": {"what": type(e).__name__}}], []
    target = manifests[-1][0]["version"] if manifests else target
    out = {"kind": "check", "request": rid, "version": target, "started": started, "time": stamp(),
           "state": "done", "ok": ok, "items": items, "path": [m["version"] for m, _ in manifests]}
    write_status("update.json", out)
    return out


# --- bringing a release in ------------------------------------------------------------------------------------------

def compose(*args, timeout=600):
    """`docker compose <args>` in the running code folder, as restart.sh calls it; (returncode, stdout)."""
    folder = os.path.join(CODE, "deploy", "docker")
    try:
        out = subprocess.run([BASH, "-c", '. ./compose-env.sh >/dev/null && exec docker compose "$@"', "compose",
                              *args], cwd=folder, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return out.returncode, out.stdout


def script(path, *args, env=None, timeout=3600):
    """A script of the code folder; its output goes into this run's log (the crontab's ~/askurious-update.log)."""
    sys.stdout.flush()
    try:
        return subprocess.run([BASH, path, *args], cwd=os.path.dirname(path), timeout=timeout,
                              env=dict(os.environ, HOME=HOME, **(env or {}))).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def swap():
    """swap-code.sh of the new code folder, read whole first: no open file holds the folder while it is renamed."""
    with open(os.path.join(HOME, "askurious.new", "deploy", "docker", "swap-code.sh"), encoding="utf-8") as f:
        text = f.read()
    sys.stdout.flush()
    try:
        return subprocess.run([BASH, "-c", text], cwd=HOME, timeout=600, env=dict(os.environ, HOME=HOME)).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def prepare(manifest, package):
    """~/askurious.new from a checked package, with the installation's files and add-on modules of ~/askurious-env
    (as deploy-docker.sh adds them from INSTANCE_OVERLAY_SRC and MODULES_SRC) and app/deployed_at.txt."""
    new = os.path.join(HOME, "askurious.new")
    shutil.rmtree(new, ignore_errors=True)
    unpack(package, new)
    if not os.path.isfile(os.path.join(new, "deploy", "docker", "compose.yaml")):
        raise ValueError("package without compose.yaml")
    overlay = os.path.join(ENV_DIR, "overlay")
    for part in ("templates", "protected_nets.txt", "privacy_concept.json", "instruments.json", "wordings", "static",
                 "status_dot.json"):
        source, target = os.path.join(overlay, part), os.path.join(new, "instance_overlay", part)
        if os.path.isdir(source):
            shutil.copytree(source, target, dirs_exist_ok=True)
        elif os.path.isfile(source):
            shutil.copy2(source, target)
    modules = os.path.join(ENV_DIR, "modules")
    if os.path.isdir(modules):
        os.makedirs(os.path.join(new, "modules"), exist_ok=True)
        for name in os.listdir(modules):
            if name.endswith(".whl") or name == "requirements.txt":
                shutil.copy2(os.path.join(modules, name), os.path.join(new, "modules", name))
    with open(os.path.join(new, "app", "deployed_at.txt"), "w", encoding="utf-8") as f:
        f.write(f"{stamp()}\n{manifest['commit'][:8]}\nrelease={manifest['version']}\n")


def running_commit():
    """The commit the researchers' container runs (its app/deployed_at.txt): the health check after a restart."""
    rc, out = compose("exec", "-T", "researcher", "cat", "/app/app/deployed_at.txt", timeout=60)
    lines = out.split() if rc == 0 else []
    return lines[1] if len(lines) > 1 else ""


def protocol(request, started, label_from, label_to, backup, result, seconds):
    """One row of update_run and one line of ~/askurious-deploys.log; only checked numbers and fixed words."""
    good = re.compile(r"^[0-9a-f]{7,40}$|^\d{4}\.\d{2}\.\d+$")
    label_from = label_from if good.match(label_from or "") else ""
    label_to = label_to if good.match(label_to or "") else ""
    if result not in ("ok", "refused", "failed", "rolled_back", "halted"):
        raise ValueError(result)
    user = f"{int(request['user'])}" if request.get("user") else "NULL"
    begun = started.strftime("%Y-%m-%d %H:%M:%S")
    try:
        psql("INSERT INTO update_run (request_id, user_id, started_at, finished_at, from_version, to_version, backup, "
             f"result, seconds) VALUES ({int(request['id'])}, {user}, '{begun}', timezone('utc', now()), "
             f"'{label_from}', '{label_to}', {'true' if backup else 'false'}, '{result}', {int(seconds)})")
    except NoDatabase:
        pass  # the line of the log below still says it
    with open(os.path.join(HOME, "askurious-deploys.log"), "a", encoding="utf-8") as f:
        f.write(f"{stamp()} update {label_from} -> {label_to} account={request.get('user') or '-'} "
                f"backup={'yes' if backup else 'no'} result={result} seconds={int(seconds)}\n")


def run_update(request):
    """A request "update", now: the checks again, a backup when asked, then release after release: unpack,
    swap-code.sh, askurious:latest kept as askurious:previous, restart.sh (rolling, migrations in the researchers'
    container), and the running commit checked. A stop before a migration rolls back by itself (rollback.sh); after a
    migration ran, the service halts, says so in Slack and names the dump before it: nothing is restored by a button.
    Holds restart.lock while it works itself, as maintenance.sh and pg-major.sh do, and gives it to restart.sh for the
    restart."""
    begun_at, t0 = now(), time.time()
    state = {"kind": "update", "request": request["id"], "version": request["version"], "started": stamp(begun_at),
             "state": "running", "backup": request["backup"], "items": [], "steps": []}

    def step(key, status, **detail):
        for s in state["steps"]:
            if s["key"] == key and s.get("version") == detail.get("version"):
                s.update(status=status, time=stamp(), **detail)
                break
        else:
            state["steps"].append(dict(key=key, status=status, time=stamp(), **detail))
        write_status("update.json", state)

    def end(result, ok=False):
        state.update(state="done", ok=ok, result=result, time=stamp())
        write_status("update.json", state)
        return result

    before = deployed()
    label_from = before["release"] or before["commit"]
    if request["timing"] != "now":
        step("checks", "failed", why="timing")
        protocol(request, begun_at, label_from, request["version"] or "", False, "refused", time.time() - t0)
        return end("refused")
    step("checks", "running")
    ok, items, manifests = preflight(request["version"])
    state["items"] = items
    if not ok:
        step("checks", "failed")
        protocol(request, begun_at, label_from, request["version"] or "", False, "refused", time.time() - t0)
        return end("refused")
    step("checks", "done", path=[m["version"] for m, _ in manifests])
    lock = os.path.join(ENV_DIR, "restart.lock")
    os.makedirs(ENV_DIR, exist_ok=True)
    try:
        os.mkdir(lock)
    except FileExistsError:
        step("lock", "failed")
        protocol(request, begun_at, label_from, manifests[-1][0]["version"], False, "refused", time.time() - t0)
        return end("refused")
    held = True
    docker = os.path.join(CODE, "deploy", "docker")
    try:
        if request["backup"]:
            step("backup", "running")
            if script(os.path.join(docker, "backup.sh")) != 0:
                step("backup", "failed")
                alarm("Update stopped before anything changed: the backup failed (~/askurious-backup.log)")
                protocol(request, begun_at, label_from, manifests[-1][0]["version"], True, "failed", time.time() - t0)
                return end("failed")
            step("backup", "done")
        for manifest, package in manifests:
            version, s0 = manifest["version"], time.time()
            step("prepare", "running", version=version)
            prepare(manifest, package)
            step("prepare", "done", version=version)
            db_before = database_version()
            if swap() != 0:
                step("prepare", "failed", version=version)
                protocol(request, begun_at, label_from, version, request["backup"], "failed", time.time() - s0)
                return end("failed")
            subprocess.run(["docker", "tag", "askurious:latest", "askurious:previous"], capture_output=True, timeout=60)
            os.rmdir(lock)
            held = False
            step("restart", "running", version=version, migrations=len(manifest.get("migrations") or []))
            code = script(os.path.join(CODE, "deploy", "docker", "restart.sh"))
            healthy = code == 0 and running_commit() == manifest["commit"][:8]
            if not healthy:
                db_after = database_version()
                if db_after and db_after == db_before:
                    step("restart", "failed", version=version)
                    step("rollback", "running", version=version)
                    back = script(os.path.join(CODE, "deploy", "docker", "rollback.sh"))
                    step("rollback", "done" if back == 0 else "failed", version=version)
                    alarm(f"Update to {version} failed before its migrations and was rolled back"
                          + ("" if back == 0 else " (the rollback failed too: deploy-docker.sh rollback)"))
                    protocol(request, begun_at, label_from, version, request["backup"], "rolled_back",
                             time.time() - s0)
                    return end("rolled_back")
                step("restart", "halted", version=version, database=db_after)
                alarm(f"Update to {version} stopped after the database migrated to {db_after or '?'}: halted, nothing "
                      "rolled back. Way back: the dump before it (~/backups/askurious-before-deploy-*), BETRIEB.md")
                protocol(request, begun_at, label_from, version, request["backup"], "halted", time.time() - s0)
                return end("halted")
            step("restart", "done", version=version)
            protocol(request, begun_at, label_from, version, request["backup"], "ok", time.time() - s0)
            label_from = version
            try:
                os.mkdir(lock)
                held = True
            except FileExistsError:
                if manifest is not manifests[-1][0]:
                    step("lock", "failed")
                    return end("failed")
        subprocess.run(["docker", "image", "prune", "-f"], capture_output=True, timeout=600)
        alarm(f"Update to {manifests[-1][0]['version']} done")
        return end("ok", ok=True)
    finally:
        if held:
            try:
                os.rmdir(lock)
            except OSError:
                pass


def serve():
    """A request waiting in the database: taken, carried out, finished. False when none waited."""
    try:
        request = take_request()
    except NoDatabase:
        return False
    if request is None:
        return False
    if not from_web():
        finish_request(request["id"], "refused")
        write_status("update.json", {"kind": request["kind"], "request": request["id"], "state": "done", "ok": False,
                                     "time": stamp(), "items": [{"key": "from_web", "ok": False, "detail": {}}]})
        return True
    if request["kind"] == "check":
        out = check(request)
        finish_request(request["id"], "done" if out["state"] == "done" else "failed")
    else:
        result = run_update(request)
        finish_request(request["id"], {"ok": "done", "refused": "refused"}.get(result, "failed"))
    return True


def main(argv):
    command = argv[1] if len(argv) > 1 else ""
    if command == "tick":
        tick()
    elif command == "releases":
        if not check_on():
            print("UPDATE_CHECK=0: the release list is switched off", file=sys.stderr)
            return 1
        out = refresh()
        print(json.dumps({"error": out["error"], "running": out["running"],
                          "offered": [e["version"] for e in out["releases"] if e.get("offered")]}))
    elif command == "check":
        out = check(version=argv[2] if len(argv) > 2 else None)
        print(json.dumps({"ok": out["ok"], "path": out["path"], "items": out["items"]}, indent=1))
        return 0 if out["ok"] else 1
    else:
        print("usage: update_service.py tick|releases|check [version]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
