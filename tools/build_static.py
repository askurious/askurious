"""Deterministic static assets for both app/nginx images (SP13 PF-13/PF-17e).

Beside each text file its packed forms: <name>.gz for nginx's gzip_static, and Brotli (about a sixth smaller) as
<name>.<hash of the file>.br, written where the package brotli is there (the build of the app image,
deploy/docker/requirements-static.lock). nginx has no Brotli module on purpose (no code of others in the server at
the door): it only hands out files. For that every release gets a folder "br" beside "static" that holds the Brotli
bytes under the plain names (br/static/app.css), so nginx names the right Content-Type by itself
(deploy/docker/nginx/locations/static.conf). The hash in the name of a .br ties it to the bytes it was made from: a
file changed afterwards has none and goes out as gzip."""
import gzip
import hashlib
import shutil
import sys
from pathlib import Path

PACKED = (".js", ".css", ".svg", ".json", ".txt")


def _brotli(path, data, digest, target):
    """The Brotli form of `path` (bytes `data`): written beside it where the package is there, and put into the
    release's folder of Brotli files under the plain name (`target`), from the file beside it."""
    beside = path.with_name(f"{path.name}.{digest}.br")
    for old in path.parent.glob(path.name + ".*.br"):
        if old != beside:
            old.unlink()  # of bytes this file no longer has
    if not beside.exists():
        try:
            import brotli
        except ImportError:
            return  # no package here (restart.sh publishes with the app image as it is): what the build made counts
        beside.write_bytes(brotli.compress(data, quality=11))
    if target is not None and beside.stat().st_size < len(data):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(beside, target)


def build(root, prefix="/static", minify=True, packed=None):
    """packed: the folder for the Brotli files of this tree under their plain names, for a release nginx serves;
    without it (the build of the app image) they are only written beside the files."""
    hashes = []
    if packed is not None and packed.exists():
        shutil.rmtree(packed)
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix in (".gz", ".br") or path.name == ".keep":
            continue
        relative = path.relative_to(root).as_posix()
        if minify and path.suffix in (".js", ".css") and not relative.startswith("vendor/"):
            # only here: the release restart.sh publishes from the app image is minified already (--built), and the
            # app image runs this file without the two packages
            from rcssmin import cssmin
            from rjsmin import jsmin

            source = path.read_text(encoding="utf-8")
            value = jsmin(source, keep_bang_comments=True) if path.suffix == ".js" else cssmin(source, keep_bang_comments=True)
            path.write_text(value + "\n", encoding="utf-8", newline="\n")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()[:12]
        hashes.append(f'"{prefix}/{relative}" "{digest}";')
        if path.suffix in PACKED:
            path.with_name(path.name + ".gz").write_bytes(gzip.compress(data, compresslevel=6, mtime=0))
            _brotli(path, data, digest, packed / relative if packed is not None else None)
    (root.parent / "static-hashes.conf").write_text("\n".join(hashes) + "\n", encoding="utf-8")


def with_previous(root, previous, minify=True):
    """Keep last release's exact bytes: old HTML still names its hashes during a sequential deployment.
    minify=False (--built): root holds the app image's static files, minified when that image was built
    (deploy/docker/restart.sh, publish_static)."""
    # both trees of Brotli files under one folder, by the paths nginx asks for: br/static and br/previous/static
    build(previous, prefix="/previous/static", minify=False, packed=root.parent / "br" / "previous" / "static")
    build(root, minify=minify, packed=root.parent / "br" / "static")
    current_map = root.parent / "static-hashes.conf"
    current_map.write_text(current_map.read_text(encoding="utf-8") +
                           (previous.parent / "static-hashes.conf").read_text(encoding="utf-8"), encoding="utf-8")
    versions = {}
    for folder, prefix in ((previous, "/previous/static"), (root, "/static")):
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path.suffix in (".gz", ".br") or path.name == ".keep":
                continue
            relative = path.relative_to(folder).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
            versions[f"/static/{relative}:{digest}"] = f"{prefix}/{relative}"
    (root.parent / "static-versions.conf").write_text(
        "\n".join(f'"{key}" "{value}";' for key, value in sorted(versions.items())) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) in (4, 5) and sys.argv[2] == "--previous" and sys.argv[4:] in ([], ["--built"]):
        with_previous(Path(sys.argv[1]), Path(sys.argv[3]), minify=sys.argv[4:] != ["--built"])
    else:
        build(Path(sys.argv[1]))
