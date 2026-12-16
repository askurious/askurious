"""Write app/data/THIRD_PARTY_LICENSES.txt: every Python package the lock files install, with its version and licence.

    python tools/third_party_licences.py

Reads the lock files (requirements.lock, deploy/docker/requirements-docker.lock, for building the images
deploy/docker/requirements-static.lock and, for the transcription service, deploy/docker/transcribe/requirements*.txt)
and asks PyPI for the licence of each locked version (its
license_expression, else its license field, else its classifiers). Needs the network; run it again after changing a
lock file (tests/platform/test_sources_page.py, test_third_party_list_has_every_locked_package, fails while a locked
package is missing from the file). Notes on the C libraries inside wheels go into HEAD below.
The page /sources links the file (copyright audit 2026-10-16, U21). The licence texts themselves come with most
packages (HEAD names the exceptions); the platform passes none of them on (it runs as a web service), see the note at the top of the file.
"""
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "app", "data", "THIRD_PARTY_LICENSES.txt")
GROUPS = (
    ("Web-App / web app", ("requirements.lock", "deploy/docker/requirements-docker.lock")),
    ("Transkriptionsdienst, falls eingerichtet / transcription service, if set up",
     ("deploy/docker/transcribe/requirements.txt", "deploy/docker/transcribe/requirements-cpu.txt")),
    ("Nur beim Bauen der Images / only when building the images", ("deploy/docker/requirements-static.lock",)),
)
# packages whose PyPI metadata names no licence: the licence file of their repository (checked 2026-10-16)
KNOWN = {"pyannote-audio": "MIT", "pyannote-core": "MIT", "pyannote-database": "MIT", "pyannote-metrics": "MIT",
         "pyannote-pipeline": "MIT", "pyannoteai-sdk": "MIT", "fsspec": "BSD-3-Clause", "torchcodec": "BSD-3-Clause"}
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)", re.M)

HEAD = """Third-party software of Askurious
==================================

The Python packages the lock files of the repository install, with version and licence as PyPI states them
(written by tools/third_party_licences.py; do not edit by hand). Most wheels bring their licence texts;
primepy 1.3 ships no licence file; the text of its repository is in deploy/docker/transcribe/licenses/ and in the image
of the transcription service.
Askurious runs them as a web service and passes none of them on; whoever passes on an image or a copy of the
installed packages adds their licence texts and NOTICE files.

Not listed below, also part of a server: CPython (PSF License), the Docker base images python:3.14-slim (Debian),
nginx:alpine, postgres and certbot with their system packages, and the C libraries inside the wheels (e.g.
OpenBLAS in NumPy, libjpeg/libpng/FreeType in Pillow, OpenSSL in cryptography, libpq in psycopg-binary, libxml2 in
lxml, RE2/Abseil in google-re2), each under its own licence.
FreeType, inside the wheels of Pillow and matplotlib: Portions of this software are copyright © The FreeType
Project (www.freetype.org). All rights reserved.
The fonts of the PDFs and PNG figures the server makes (app/pdf_fonts.py, app/svg_png.py): Noto Sans in
app/data/fonts and, in the Docker image (tools/fetch_pdf_fonts.py), Noto Sans Arabic and Noto Sans SC, all under the
SIL Open Font License 1.1 (texts next to the files); subsets of them are embedded in the PDFs.
python-bidi (LGPL-3.0) is used unchanged as an installed library.
In the browser: Leaflet, Leaflet.heat with simpleheat, PDF.js with OpenJPEG and core-js, the font Atkinson
Hyperlegible Next and the icons, see /sources. The PDF.js bundles include core-js 3.39.0 (MIT, Copyright (c) 2014-2024 Denis Pushkarev).
Its unchanged licence is app/static/vendor/pdfjs/LICENSE_CORE_JS, from
https://raw.githubusercontent.com/zloirock/core-js/v3.39.0/LICENSE.
Icons (app/templates/_icons.html, the sun and moon in base.html, the restart arrow in live/screen.html): all drawn
for Askurious. The ORCID iD icons
(app/static/img/orcid) are the official files of the ORCID brand library, used as the ORCID Brand Guidelines allow;
ORCID and the iD logo are trademarks of ORCID, Inc.
Data (maps, postcodes, federal states, IP ranges, population figures, handwritten digits, the password block
list): source and licence of each file in app/data/README.md and on /sources.

Transcription service, if set up (deploy/docker/transcribe): CrispASR (MIT) with its ggml (MIT),
built from source at a pinned commit in the image; its LICENSE, THIRD_PARTY_NOTICES.txt (llamafile/sgemm and the
other parts it contains) and the LICENSE of its ggml are in the image under /opt/crispasr/licenses. Models converted
once by prepare.py from the pinned published weights, each under its own licence: Cohere Transcribe 2
(CohereLabs/cohere-transcribe-2.0 and cohere-transcribe-2.0-nano) Apache 2.0, converted and quantised to GGUF (a
modified form; the server keeps the licence and names the change in its manifest.json); pyannote/speaker-diarization-
community-1 CC BY 4.0 (pyannoteAI). ffmpeg from Debian (GPL build) runs as a separate program.
Works inside other wheels, each under its own licence, not only that of the package: setuptools 84.2.1
vendors autocommand 2.2.2 (LGPL-3.0) and parts under MPL-2.0; pyannote-audio 4.2.0 contains code from WeSpeaker
(Apache-2.0).
"""



def pins(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return [(m.group(1).lower().replace("_", "-"), m.group(2)) for m in PIN.finditer(f.read())]


def licence(name, version):
    if name in KNOWN:
        return KNOWN[name] + " (repository)"
    public = version.split("+")[0]  # torch==2.8.0+cpu: the licence of its public release
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{public}/json", timeout=30) as r:
        info = json.load(r)["info"]
    expr = (info.get("license_expression") or "").strip()
    if expr:
        return expr
    text = (info.get("license") or "").strip()
    if text and len(text) <= 80 and "\n" not in text:
        return text
    found = [c.split(" :: ")[-1] for c in info.get("classifiers") or () if c.startswith("License :: ")]
    return "; ".join(found) or "see the package"


def main():
    lines = [HEAD]
    for title, files in GROUPS:
        lines.append(f"\n{title}\n{'-' * len(title)}\n")
        seen = {}
        for path in files:
            for name, version in pins(path):
                seen.setdefault(name, version)
        for name in sorted(seen):
            lines.append(f"{name}=={seen[name]}  {licence(name, seen[name])}\n")
            print(name, file=sys.stderr)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(lines))


if __name__ == "__main__":
    main()
