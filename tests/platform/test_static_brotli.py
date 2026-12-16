"""Static files packed with Brotli (performance 2026-12-16): the build of the app image packs them
(tools/build_static.py), a release holds them under their plain names, and nginx hands them out without a Brotli
module (deploy/docker/nginx/locations/static-br.conf)."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NGINX = ROOT / "deploy" / "docker" / "nginx"


@pytest.fixture
def builder():
    spec = importlib.util.spec_from_file_location("build_static_br", ROOT / "tools" / "build_static.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path):
    static = tmp_path / "static"
    (static / "css").mkdir(parents=True)
    (static / "app.js").write_text("var a = 1;\n" * 400, encoding="utf-8")
    (static / "css" / "x.css").write_text(".a { color: red; }\n" * 400, encoding="utf-8")
    (static / "logo.png").write_bytes(b"\x89PNG" + bytes(range(256)) * 4)
    return static


def test_the_build_packs_beside_the_files_and_a_release_holds_them_under_their_names(tmp_path, builder, monkeypatch):
    brotli = pytest.importorskip("brotli")
    image = _tree(tmp_path / "image")
    builder.build(image, minify=False)  # the build of the app image
    beside = sorted(p.name for p in image.rglob("*.br"))
    assert len(beside) == 2 and all(re.fullmatch(r"(app\.js|x\.css)\.[0-9a-f]{12}\.br", n) for n in beside)
    assert not (image.parent / "br").exists()  # no second tree in the image
    # restart.sh publishes with the app image as it is: without the package, from the files beside
    monkeypatch.setitem(sys.modules, "brotli", None)
    release = tmp_path / "release"
    (release / "previous" / "static").mkdir(parents=True)
    import shutil

    shutil.copytree(image, release / "static")
    builder.with_previous(release / "static", release / "previous" / "static", minify=False)
    packed = release / "br" / "static"
    assert sorted(p.relative_to(packed).as_posix() for p in packed.rglob("*") if p.is_file()) == ["app.js", "css/x.css"]
    assert brotli.decompress((packed / "app.js").read_bytes()) == (release / "static" / "app.js").read_bytes()
    assert len((packed / "app.js").read_bytes()) < len((release / "static" / "app.js.gz").read_bytes())
    # the lists nginx reads name no packed file
    for name in ("static-hashes.conf", "static-versions.conf"):
        assert ".br" not in (release / name).read_text(encoding="utf-8")


def test_a_file_changed_after_the_build_goes_out_without_its_old_brotli_form(tmp_path, builder, monkeypatch):
    pytest.importorskip("brotli")
    image = _tree(tmp_path / "image")
    builder.build(image, minify=False)
    (image / "app.js").write_text("var changed = true;\n" * 300, encoding="utf-8")
    monkeypatch.setitem(sys.modules, "brotli", None)
    (tmp_path / "previous" / "static").mkdir(parents=True)
    builder.with_previous(image, tmp_path / "previous" / "static", minify=False)
    assert not (tmp_path / "image" / "br" / "static" / "app.js").exists()
    assert (tmp_path / "image" / "br" / "static" / "css" / "x.css").exists()
    assert not list(image.glob("app.js.*.br"))  # the form of the bytes of before is gone


def test_the_release_before_keeps_its_brotli_forms_under_previous(tmp_path, builder):
    pytest.importorskip("brotli")
    old = _tree(tmp_path / "old")
    builder.build(old, minify=False)
    new = _tree(tmp_path / "release")
    (new / "app.js").write_text("var b = 2;\n" * 400, encoding="utf-8")
    import shutil

    shutil.copytree(old, tmp_path / "release" / "previous" / "static")
    builder.with_previous(new, tmp_path / "release" / "previous" / "static", minify=False)
    assert (tmp_path / "release" / "br" / "previous" / "static" / "app.js").is_file()
    assert (tmp_path / "release" / "br" / "static" / "app.js").is_file()


def _map():
    text = (NGINX / "askurious.conf.template").read_text(encoding="utf-8")
    kind = re.search(r'map \$uri \$static_br_kind \{ default ""; "~([^"]+)" 1; \}', text).group(1)
    accept = re.search(r'map "\$static_br_kind:\$http_accept_encoding" \$static_br \{\s*default "";\s*"~([^"]+)" 1;', text).group(1)
    return re.compile(kind), re.compile(accept)


@pytest.mark.parametrize("header,takes", [
    ("gzip, deflate, br, zstd", True), ("br", True), ("gzip,br", True), ("br;q=1.0, gzip;q=0.8", True),
    ("gzip, br;q=0.5", True), ("gzip, deflate", False), ("", False), ("br;q=0, gzip", False), ("gzip, br;q=0.0", False),
    ("identity", False), ("xbr, gzip", False), ("brx", False),
])
def test_only_a_browser_that_names_brotli_gets_it(header, takes):
    kind, accept = _map()
    assert bool(accept.search("1:" + header)) is takes
    assert not accept.search(":" + header)  # not a text file: never


def test_only_text_files_take_the_way():
    kind, _ = _map()
    for uri in ("/static/app.css", "/static/app.js", "/static/icons.svg", "/static/geo/x.json", "/static/a.txt"):
        assert kind.search(uri), uri
    for uri in ("/static/favicon.ico", "/static/img/a.webp", "/static/vendor/pdfjs/LICENSE", "/static/fonts/a.woff2"):
        assert not kind.search(uri), uri


def test_every_side_hands_out_the_packed_files_and_nginx_needs_no_module():
    shared = (NGINX / "locations" / "static-br.conf").read_text(encoding="utf-8")
    active = "\n".join(line.split("#")[0] for line in shared.splitlines())
    packed = active[active.index("location @static_br {"):active.index("location @static_plain {")]
    plain = active[active.index("location @static_plain {"):]
    assert "root /srv/assets/releases/$static_release/br;" in packed
    assert "try_files $versioned_static_file $uri @static_plain;" in packed
    assert "add_header Content-Encoding br always;" in packed and "add_header Vary Accept-Encoding always;" in packed
    assert "gzip off;" in packed and "gzip_static off;" in packed  # never packed twice
    assert "try_files $versioned_static_file $uri =404;" in plain and "gzip_static on;" in plain
    for block in (packed, plain):  # add_header is not inherited: the protective headers of /static/ again
        for header in ("Cache-Control $static_cache_policy", "Strict-Transport-Security $askurious_hsts",
                       "X-Content-Type-Options nosniff", "X-Frame-Options $own_frame_options", "Referrer-Policy no-referrer"):
            assert f"add_header {header} always;" in block, header
    for side in ("researcher", "participant", "interviewer"):
        conf = (NGINX / "locations" / f"{side}.conf").read_text(encoding="utf-8")
        assert conf.count("include /etc/nginx/locations/static-br.conf;") == 1, side
        block = conf[conf.index("location ^~ /static/ {"):]
        block = block[:block.index("location ~ /LICENSE")]
        assert "error_page 418 = @static_br;" in block and "if ($static_br) { return 418; }" in block, side
    # nginx as it comes: no directive of a Brotli module anywhere, and none loaded in its image
    for path in [*NGINX.rglob("*.conf"), *NGINX.rglob("*.template"), ROOT / "deploy/docker/nginx-image/Dockerfile"]:
        text = "\n".join(line.split("#")[0] for line in path.read_text(encoding="utf-8").splitlines())
        assert not re.search(r"\bbrotli(_\w+)?\s+\w|load_module|ngx_brotli", text), path


def test_the_packer_is_pinned_with_hashes_for_the_build_only():
    lock = (ROOT / "deploy/docker/requirements-static.lock").read_text(encoding="utf-8")
    assert re.search(r"^brotli==\d+\.\d+\.\d+ \\\n(    --hash=sha256:[0-9a-f]{64}( \\)?\n)+", lock, re.M)
    for name in ("requirements.lock", "deploy/docker/requirements-docker.lock"):
        assert not re.search(r"^brotli==", (ROOT / name).read_text(encoding="utf-8"), re.M | re.I), name
