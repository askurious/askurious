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

Usage: python3 update_service.py tick       what the crontab runs: the release list when it is a day old
       python3 update_service.py releases   the release list now

Nothing here comes from the database or from a page beyond a version that must be in a signed manifest: no path, no
command, no address. GitHub sees the server's IP address and these requests, nothing about people.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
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

HOME = os.environ.get("HOME") or os.path.expanduser("~")


def setup(home):
    """The folders of the server user (a test gives its own)."""
    global HOME, CODE, ENV_DIR, STATUS, SIGNERS
    HOME = home
    CODE = os.path.join(home, "askurious")
    ENV_DIR = os.path.join(home, "askurious-env")
    STATUS = os.path.join(home, "askurious-status")
    SIGNERS = os.path.join(ENV_DIR, "release-signers")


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


def fetch(url, limit):
    """The body of `url` (https only), at most `limit` bytes."""
    if not url.startswith("https://"):
        raise Unreachable("not_https")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - https only, checked above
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
        "whisper_image_changed": bool(manifest.get("whisper_image_changed")),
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
        subprocess.run(["bash", script, text], timeout=30, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass


def tick():
    """What the crontab runs every minute: the release list when it is a day old (an hour after a failure)."""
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
    else:
        print("usage: update_service.py tick|releases", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
