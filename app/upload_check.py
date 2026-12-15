"""Files participants send with the element "Datei hochladen" (app/items/file_upload.py): what they are and whether
they may be kept. No Flask, no database: the bytes come in, an answer goes out.

Images (JPEG, PNG, WebP; HEIC only where Pillow can read it) are read and written anew (rewrite): what is kept is a
JPEG, or a PNG where the image has transparency, at most MAX_SIDE pixels on its longer side, turned as the camera said
and without any metadata (no EXIF, no GPS position, no camera, no colour profile). The browser makes them smaller
before sending (participant-files.js); a page sent without the script is read the same way.

PDFs are kept as they came, but only after a look into them (pdf_problem): a file with JavaScript, embedded files,
actions that open programs or send forms, or one that is encrypted (and so cannot be looked into) is refused. The
look also reads the compressed streams, where such entries can hide, and names written with #xx escapes. It is not a
virus scanner; researchers only download such a file, the pages never show it embedded.
"""
from __future__ import annotations

import io
import re
import threading
import zlib

MAX_SIDE = 2560  # the longer side of a kept image
# a small file can unpack to a huge image; the size is read from the header before anything is decoded. 36
# megapixels hold the photos of today's phones (12, 24 and 36 MP) sent without the script that makes them smaller
MAX_PIXELS = 36_000_000
DECODES_AT_ONCE = 2  # images decoded at a time per process; a further one waits up to DECODE_WAIT seconds
DECODE_WAIT = 10
JPEG_QUALITY = 85
_decoding = threading.BoundedSemaphore(DECODES_AT_ONCE)

# names in a PDF that run something, carry other files or send something away
ACTIVE_NAMES = frozenset({b"JavaScript", b"JS", b"EmbeddedFile", b"EmbeddedFiles", b"Launch", b"SubmitForm",
                          b"ImportData", b"RichMedia", b"XFA", b"GoToE"})
MAX_INFLATED = 64 * 1024 * 1024  # what the streams of one PDF may unpack to in all while they are looked into
MAX_STREAMS = 20_000
_NAME_RE = re.compile(rb"/([^\s/<>\[\]()%{}]+)")
_HEX_RE = re.compile(rb"#([0-9A-Fa-f]{2})")
_STREAM_RE = re.compile(rb"stream\r?\n")


class Refused(ValueError):
    """A file that is not kept; `reason` is one of REASONS."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


REASONS = ("type", "image", "large", "busy", "active", "encrypted", "pdf")


def sniff(head: bytes) -> str | None:
    """The kind of a file from its first bytes ("jpeg", "png", "webp", "heic", "pdf"), or None: what the browser
    declares is not trusted."""
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return "heic"
    if b"%PDF-" in head[:1024]:
        return "pdf"
    return None


def _heif_opener() -> bool:
    """Whether Pillow can read HEIC here (the optional package pillow-heif); without it a HEIC is refused."""
    try:
        import pillow_heif  # type: ignore[import-not-found]
    except ImportError:
        return False
    pillow_heif.register_heif_opener()
    return True


def rewrite(data: bytes) -> tuple[bytes, str]:
    """An image read and written anew: (bytes, "image/jpeg" | "image/png"). Refused when it is no image Pillow
    reads, too large to decode, or while DECODES_AT_ONCE images are being read in this process."""
    from PIL import Image, ImageOps

    if sniff(data[:12]) == "heic" and not _heif_opener():
        raise Refused("type")
    if not _decoding.acquire(timeout=DECODE_WAIT):
        raise Refused("busy")
    try:
        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.width * img.height > MAX_PIXELS:
                    raise Refused("large")
                if img.format == "JPEG":
                    img.draft("RGB", (MAX_SIDE, MAX_SIDE))  # decode a large photo at a fraction of its size
                img.load()
                turned = ImageOps.exif_transpose(img) or img
                return _written(turned)
        except Refused:
            raise
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
            raise Refused("image") from e
    finally:
        _decoding.release()


def _written(img: object) -> tuple[bytes, str]:
    """The image smaller than MAX_SIDE, as PNG where it is transparent, else as JPEG; no metadata goes along."""
    from PIL import Image

    assert isinstance(img, Image.Image)
    alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
    out = img.convert("RGBA" if alpha else "RGB")
    out.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    if alpha:
        out.save(buf, "PNG", optimize=True)
        return buf.getvalue(), "image/png"
    out.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
    return buf.getvalue(), "image/jpeg"


def _names(chunk: bytes) -> set[bytes]:
    return {_HEX_RE.sub(lambda m: bytes([int(m.group(1), 16)]), n) for n in _NAME_RE.findall(chunk)}


def _streams(data: bytes) -> tuple[bytes, list[bytes], bool]:
    """A PDF taken apart: what lies outside its streams; the streams unpacked where they are compressed with Flate
    (images and the like stay out); and whether an object stream, which holds dictionaries, could not be unpacked
    or there were more streams than are looked into."""
    outside: list[bytes] = []
    found: list[bytes] = []
    total, hidden, last = 0, False, 0
    for count, m in enumerate(_STREAM_RE.finditer(data)):
        if m.start() < last:
            continue  # the word inside a stream already passed
        if count >= MAX_STREAMS or total >= MAX_INFLATED:
            hidden = True
            break
        head = data[max(0, m.start() - 600):m.start()]
        holds_objects = b"/ObjStm" in head[max(0, head.rfind(b" obj")):]
        end = data.find(b"endstream", m.end())
        end = end if end >= 0 else len(data)
        outside.append(data[last:m.start()])
        last = end
        try:
            inflated = zlib.decompressobj().decompress(data[m.end():end], MAX_INFLATED - total)
        except zlib.error:
            hidden = hidden or holds_objects
            continue
        total += len(inflated)
        found.append(inflated)
    outside.append(data[last:])
    return b"".join(outside), found, hidden


def pdf_problem(data: bytes) -> str | None:
    """Why a PDF is not kept ("active": JavaScript, embedded files, actions; "encrypted"; "pdf": no PDF or a part that
    cannot be looked into), or None when nothing was found."""
    if sniff(data[:1024]) != "pdf" or b"%%EOF" not in data:
        return "pdf"
    outside, streams, hidden = _streams(data)
    names = _names(outside)
    if b"Encrypt" in names:
        return "encrypted"
    if names & ACTIVE_NAMES or any(_names(chunk) & ACTIVE_NAMES for chunk in streams):
        return "active"
    return "pdf" if hidden else None
