"""The signed manifest of a platform release, for updates from Administration > Server (deploy/docker/update.sh).

    python tools/release_manifest.py 2026.12.1 [--commit <rev>] [--previous 2026.12.0] [--postgres 17,18]
                                     [--key ~/.ssh/askurious-release] [--out dist]

writes into --out (default: dist/):
  askurious-<version>.tar.gz             the source package: `git archive` of the commit with the same files as
                                         deploy-docker.sh puts in its archive (read from that script at the commit),
                                         gzip without a time stamp
  askurious-<version>.manifest.json      what a server needs to decide on the update before it fetches the package:
                                         version, commit, sha256 of the package, the newest migration and each
                                         migration since the previous release with ROLLING and DROPS_UNUSED_SINCE, the
                                         previous release, the interface of add-on modules (app/plugins.py API), the
                                         tested PostgreSQL majors, the version of the terms of use (licence.md),
                                         whether the transcription image changed, the address of the notes
  askurious-<version>.manifest.json.sig  with --key: `ssh-keygen -Y sign -n askurious-release` of the manifest

The three files go to the GitHub release as its assets (docs/releases.md). A server takes a release only when the
signature holds against ~/askurious-env/release-signers (`ssh-keygen -Y verify`) and the package has that sha256.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = re.compile(r"^(\d{4})\.(\d{2})\.(\d+)$")
NAMESPACE = "askurious-release"
REPO = "askurious/askurious"
# the majors of PostgreSQL the test suite ran against for a release (tools/pg_suite.py with the server's image, and
# new servers start on 18): a server on another major is told before it updates
TESTED_POSTGRES = (17, 18)
REVISION = re.compile(r"""^revision = ['"]([^'"]+)['"]""", re.M)
DOWN = re.compile(r"""^down_revision = ['"]([^'"]+)['"]""", re.M)
SINCE = re.compile(r"""^DROPS_UNUSED_SINCE = ['"]([^'"]+)['"]""", re.M)


def key(version):
    m = VERSION.match(version or "")
    return tuple(int(x) for x in m.groups()) if m else None


def git(*args, repo=HERE, binary=False):
    out = subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)
    return out.stdout if binary else out.stdout.decode("utf-8")


def show(commit, path, repo=HERE):
    try:
        return git("show", f"{commit}:{path}", repo=repo)
    except subprocess.CalledProcessError:
        return ""


def archived_files(commit, repo=HERE):
    """The paths of deploy-docker.sh's `git archive` line at `commit` (tests/platform/test_deploy_archive.py reads
    the same line), plus modules/ where the commit has it, as that script does."""
    script = show(commit, "deploy/docker/deploy-docker.sh", repo)
    m = re.search(r'git -C "\$HERE" archive --format=tar HEAD (.*?)>', script, re.S)
    if not m:
        raise SystemExit("deploy-docker.sh at this commit has no git archive line")
    files = [t for t in m.group(1).replace("\\\n", " ").split() if not t.startswith('"') and t != "\\"]
    if show(commit, "modules/README.md", repo):
        files.append("modules")
    return files


def package(commit, repo=HERE):
    """The source package as bytes: the tar of `git archive`, gzipped without name and time (the same bytes for the
    same commit and git)."""
    tar = git("archive", "--format=tar", commit, *archived_files(commit, repo), repo=repo, binary=True)
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(tar)
    return buf.getvalue()


def migrations(commit, repo=HERE):
    """{revision: {"down", "rolling", "drops_unused_since", "file"}} of migrations/versions at `commit`."""
    found = {}
    names = git("ls-tree", "--name-only", f"{commit}:migrations/versions", repo=repo).split()
    for name in names:
        if not name.endswith(".py"):
            continue
        text = show(commit, f"migrations/versions/{name}", repo)
        rev = REVISION.search(text)
        if not rev:
            continue
        down, since = DOWN.search(text), SINCE.search(text)
        found[rev.group(1)] = {"down": down.group(1) if down else None,
                               "rolling": bool(re.search(r"^ROLLING = True", text, re.M)),
                               "drops_unused_since": since.group(1) if since else None, "file": name}
    return found


def head(found):
    """The newest revision: the one no other names as its predecessor (as restart.sh)."""
    downs = {m["down"] for m in found.values()}
    heads = sorted(r for r in found if r not in downs)
    return heads[-1] if heads else None


def since(found, newest, older):
    """The migrations from `newest` back to (without) `older`, oldest first."""
    chain, r = [], newest
    while r and r != older and r in found:
        chain.append(r)
        r = found[r]["down"]
    return list(reversed(chain))


def previous_release(version, repo=HERE):
    """The highest release tag below `version`."""
    tags = [t for t in git("tag", "--list", repo=repo).split() if key(t) and key(t) < key(version)]
    return max(tags, key=key) if tags else None


def terms_version(commit, repo=HERE):
    m = re.search(r"^Version:\s*(\S+)", show(commit, "licence.md", repo), re.M)
    return m.group(1) if m else None


def plugin_api(commit, repo=HERE):
    m = re.search(r"^API = \((\d+), (\d+)\)", show(commit, "app/plugins.py", repo), re.M)
    return f"{m.group(1)}.{m.group(2)}" if m else None


def build(version, commit=None, previous=None, postgres=TESTED_POSTGRES, repo=HERE):
    """(manifest dict, package bytes)."""
    if not key(version):
        raise SystemExit(f"{version}: a version is YYYY.MM.N (docs/releases.md)")
    rev = commit or (version if version in git("tag", "--list", repo=repo).split() else "HEAD")
    full = git("rev-parse", f"{rev}^{{commit}}", repo=repo).strip()
    previous = previous or previous_release(version, repo)
    if previous and not key(previous):
        raise SystemExit(f"{previous}: not a version")
    previous_commit = git("rev-parse", f"{previous}^{{commit}}", repo=repo).strip() if previous else None
    found = migrations(full, repo)
    newest = head(found)
    older = head(migrations(previous_commit, repo)) if previous_commit else None
    data = package(full, repo)
    transcribe = True
    if previous_commit:  # the folder was deploy/docker/whisper until 2026-12
        transcribe = subprocess.run(["git", "-C", repo, "diff", "--quiet", previous_commit, full, "--",
                                     "deploy/docker/transcribe", "deploy/docker/whisper"]).returncode != 0
    manifest = {
        "format": 1,
        "version": version,
        "commit": full,
        "package": f"askurious-{version}.tar.gz",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "migration_head": newest,
        "migrations": [{"revision": r, "rolling": found[r]["rolling"],
                        "drops_unused_since": found[r]["drops_unused_since"]} for r in since(found, newest, older)],
        "previous": previous,
        "plugin_api": plugin_api(full, repo),
        "postgres": sorted(int(p) for p in postgres),
        "terms_version": terms_version(full, repo),
        "transcribe_image_changed": transcribe,
        "whisper_image_changed": transcribe,  # its key until 2026-12, for the update service of an older server
        "notes_url": f"https://github.com/{REPO}/releases/tag/{version}",
    }
    return manifest, data


def write(manifest, data, out, signing_key=None):
    """The three files into `out`; returns their paths."""
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, f"askurious-{manifest['version']}")
    with open(base + ".tar.gz", "wb") as f:
        f.write(data)
    with open(base + ".manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
        f.write("\n")
    paths = [base + ".tar.gz", base + ".manifest.json"]
    if signing_key:
        if os.path.exists(base + ".manifest.json.sig"):
            os.remove(base + ".manifest.json.sig")
        subprocess.run(["ssh-keygen", "-Y", "sign", "-f", signing_key, "-n", NAMESPACE, base + ".manifest.json"],
                       check=True)
        paths.append(base + ".manifest.json.sig")
    return paths


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("version")
    p.add_argument("--commit", help="the commit of the release (default: the tag, else HEAD)")
    p.add_argument("--previous", help="the release before (default: the highest tag below)")
    p.add_argument("--postgres", default=",".join(str(x) for x in TESTED_POSTGRES),
                   help="the tested PostgreSQL majors, comma-separated")
    p.add_argument("--key", help="the private SSH key that signs (ssh-keygen -Y sign); without it: no .sig")
    p.add_argument("--out", default=os.path.join(HERE, "dist"))
    a = p.parse_args(argv)
    postgres = [int(x) for x in a.postgres.split(",") if x.strip()]
    manifest, data = build(a.version, a.commit, a.previous, postgres)
    paths = write(manifest, data, a.out, a.key)
    print(json.dumps({k: manifest[k] for k in ("version", "commit", "migration_head", "previous", "sha256")}, indent=1))
    print("upload: gh release upload " + a.version + " " + " ".join(paths))
    if not a.key:
        print("not signed (--key): a server takes no release without its .sig", file=sys.stderr)


if __name__ == "__main__":
    main()
