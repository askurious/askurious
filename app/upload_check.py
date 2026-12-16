"""Files participants send with the element "Datei hochladen" (app/items/file_upload.py): what they are and whether
they may be kept. No Flask, no database: the bytes come in, an answer goes out.

Images (JPEG, PNG, WebP; HEIC only where Pillow can read it) are read and written anew (rewrite): what is kept is a
JPEG, or a PNG where the image has transparency, at most MAX_SIDE pixels on its longer side, turned as the camera said
and without any metadata (no EXIF, no GPS position, no camera, no colour profile). The browser makes them smaller
before sending (participant-files.js); a page sent without the script is read the same way.

PDFs are read with pypdf and written anew as well (pdf_rewrite): kept are the pages alone, without what the document
carried beside them (scripts and files under its names, actions on opening, the form, the description with author
and program). A file with JavaScript, embedded files, actions that open programs or send forms, or one that is
encrypted (and so cannot be looked into) is refused: every object is looked at as pypdf reads it (object streams
with all their filters, names written with #xx escapes), in the file as sent and again in the file as written, and
the bytes as sent are searched for the names besides. It is not a virus scanner; researchers only download such a
file, the pages never show it embedded.

Reading costs memory and time: an image is refused before it is decoded when its header promises more than
MAX_DECODE_BYTES, it is made smaller before it is turned and converted, and of all processes of a server only
DECODES_AT_ONCE read a file at a time (slot: a thread lock and, where the system has them, file locks in the
temporary folder, which a process that died gives back).
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import tempfile
import threading
import time
import zlib
from collections.abc import Iterator

try:
    import fcntl
except ImportError:  # Windows: the thread lock alone
    fcntl = None  # type: ignore[assignment]

MAX_SIDE = 2560  # the longer side of a kept image
# a small file can unpack to a huge image; the size is read from the header before anything is decoded. 36
# megapixels hold the photos of today's phones (12, 24 and 36 MP) sent without the script that makes them smaller
MAX_PIXELS = 36_000_000
# what an image may take decoded (width x height x channels): a PNG or WebP of a few bytes can promise 36 megapixels
# with transparency, 144 MB, and more than that again while it is converted. A JPEG is decoded at a fraction of
# its size (draft) and counts with that size. 16 megapixels with transparency, 21 without.
MAX_DECODE_BYTES = 64 * 1024 * 1024
DECODES_AT_ONCE = 2  # files read at a time, per process and per server; a further one waits up to DECODE_WAIT seconds
DECODE_WAIT = 10
JPEG_QUALITY = 85
MAX_PDF_OBJECTS = 100_000  # objects of one PDF that are looked at; a file with more is refused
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


REASONS = ("type", "image", "large", "busy", "active", "encrypted", "pdf", "scan")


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


def _file_slot(until: float) -> int | None:
    """A file lock on one of DECODES_AT_ONCE files in the temporary folder, which every process of this server
    (container) shares: the descriptor that holds it, or None when none came free in time."""
    while True:
        for n in range(DECODES_AT_ONCE):
            name = os.path.join(tempfile.gettempdir(), f"askurious-decode-{n}.lock")
            fd = os.open(name, os.O_CREAT | os.O_RDWR, 0o600)  # storage: local
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return fd
            except OSError:
                os.close(fd)
        if time.monotonic() >= until:
            return None
        time.sleep(0.05)


@contextlib.contextmanager
def slot() -> Iterator[None]:
    """Hold one of the DECODES_AT_ONCE places for reading a file, in this process and among all processes of the
    server; Refused("busy") when none comes free within DECODE_WAIT seconds."""
    until = time.monotonic() + DECODE_WAIT
    if not _decoding.acquire(timeout=DECODE_WAIT):
        raise Refused("busy")
    try:
        fd = _file_slot(until) if fcntl is not None else -1
        if fd is None:
            raise Refused("busy")
        try:
            yield
        finally:
            if fd >= 0:
                os.close(fd)  # closing gives the lock back
    finally:
        _decoding.release()


def megapixels(data: bytes) -> int:
    """The megapixels the header of an image names, rounded up (what reading it costs, limits.allow_file_work);
    nothing is decoded. Refused when it is no image Pillow reads."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            return max(1, -(-(img.width * img.height) // 1_000_000))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise Refused("image") from e


def _decoded_bytes(img: object) -> int:
    from PIL import Image

    assert isinstance(img, Image.Image)
    return img.width * img.height * max(1, len(img.getbands()))


def rewrite(data: bytes) -> tuple[bytes, str]:
    """An image read and written anew: (bytes, "image/jpeg" | "image/png"). Refused when it is no image Pillow
    reads, too large to decode, or while DECODES_AT_ONCE files are being read on this server."""
    from PIL import Image, ImageOps

    if sniff(data[:12]) == "heic" and not _heif_opener():
        raise Refused("type")
    with slot():
        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.width * img.height > MAX_PIXELS:
                    raise Refused("large")
                if img.format == "JPEG":
                    img.draft("RGB", (MAX_SIDE, MAX_SIDE))  # decode a large photo at a fraction of its size
                if _decoded_bytes(img) > MAX_DECODE_BYTES:
                    raise Refused("large")
                img.seek(0)  # the first picture of a file with several
                img.load()
                small = _smaller(img)
                ImageOps.exif_transpose(small, in_place=True)
                return _written(small)
        except Refused:
            raise
        except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as e:
            raise Refused("image") from e


def _smaller(img: object) -> object:
    """The image at most MAX_SIDE on its longer side, made smaller before anything copies it; a palette image is
    converted first (its colours cannot be mixed)."""
    from PIL import Image

    assert isinstance(img, Image.Image)
    if img.mode == "P":
        img = img.convert("RGBA" if "transparency" in img.info else "RGB")
    elif img.mode not in ("RGB", "RGBA", "L", "LA"):
        img = img.convert("RGBA" if img.mode in ("PA", "RGBa", "La") else "RGB")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img


def _written(img: object) -> tuple[bytes, str]:
    """The image as PNG where it is transparent, else as JPEG; no metadata goes along."""
    from PIL import Image

    assert isinstance(img, Image.Image)
    alpha = img.mode in ("RGBA", "LA")
    wanted = "RGBA" if alpha else "RGB"
    out = img if img.mode == wanted else img.convert(wanted)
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


def _raw_problem(data: bytes) -> str | None:
    """What the bytes as sent show without a parser: the names outside the streams and in the streams packed with
    Flate. One of several looks (pdf_rewrite); it alone can be led astray."""
    outside, streams, hidden = _streams(data)
    names = _names(outside)
    if b"Encrypt" in names:
        return "encrypted"
    if names & ACTIVE_NAMES or any(_names(chunk) & ACTIVE_NAMES for chunk in streams):
        return "active"
    return "pdf" if hidden else None


_ACTIVE_KEYS = frozenset("/" + n.decode() for n in ACTIVE_NAMES)


def _active(obj: object, depth: int = 0) -> bool:
    """Whether an object as pypdf read it names something active, as a key or as a name (references are not
    followed: every object of the file is looked at by itself)."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    if depth > 50:
        return True  # nested deeper than any honest file
    if isinstance(obj, DictionaryObject):
        return any(str(k) in _ACTIVE_KEYS or _active(v, depth + 1) for k, v in obj.items())
    if isinstance(obj, ArrayObject):
        return any(_active(v, depth + 1) for v in obj)
    return isinstance(obj, NameObject) and str(obj) in _ACTIVE_KEYS


def _objects_problem(reader: object) -> str | None:
    """Every object of a file as pypdf reads it: "active" when one names something active, "pdf" when there are more
    than MAX_PDF_OBJECTS."""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject

    assert isinstance(reader, PdfReader)
    ids = {(n, gen) for gen, numbers in reader.xref.items() for n in numbers}
    ids |= {(n, 0) for n in reader.xref_objStm}
    if len(ids) > MAX_PDF_OBJECTS:
        return "pdf"
    if _active(reader.trailer):
        return "active"
    for n, gen in sorted(ids):
        if _active(reader.get_object(IndirectObject(n, gen, reader))):
            return "active"
    return None


def pdf_rewrite(data: bytes) -> bytes:
    """A PDF read and written anew: its pages alone. Refused("active" | "encrypted" | "pdf" | "busy") for a file
    with JavaScript, embedded files or actions, an encrypted one, and one that cannot be read as a whole."""
    import logging

    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError

    if sniff(data[:1024]) != "pdf" or b"%%EOF" not in data:
        raise Refused("pdf")
    problem = _raw_problem(data)
    if problem:
        raise Refused(problem)
    quiet = logging.getLogger("pypdf")
    with slot():
        level = quiet.level
        quiet.setLevel(logging.ERROR)  # a broken file is refused, not written about line by line
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise Refused("encrypted")
            problem = _objects_problem(reader)
            if problem:
                raise Refused(problem)
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            if not len(writer.pages):
                raise Refused("pdf")
            out = io.BytesIO()
            writer.write(out)
            kept = out.getvalue()
            problem = _raw_problem(kept) or _objects_problem(PdfReader(io.BytesIO(kept), strict=True))
            if problem:
                raise Refused("active" if problem == "active" else "pdf")
            return kept
        except Refused:
            raise
        except (PyPdfError, ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError,
                zlib.error, MemoryError) as e:
            raise Refused("pdf") from e
        finally:
            quiet.setLevel(level)


PDF_TEXT_PAGES = 1000  # pages read for their text; a transcript of two hours has 30 to 60


def pdf_text(data: bytes) -> str:
    """The text of a PDF, page by page, for a transcript or another text to code (app/interview/transcribe.py,
    read_upload). Nothing of the file is kept, only its text; an encrypted file, one that cannot be read and one with
    more than PDF_TEXT_PAGES pages are refused ("encrypted", "pdf"), and so is one without a text layer ("scan": a
    scanned page is a picture, and no text is read from pictures)."""
    import logging

    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if sniff(data[:1024]) != "pdf":
        raise Refused("pdf")
    quiet = logging.getLogger("pypdf")
    with slot():
        level = quiet.level
        quiet.setLevel(logging.ERROR)
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise Refused("encrypted")
            if not 0 < len(reader.pages) <= PDF_TEXT_PAGES:
                raise Refused("pdf")
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
        except Refused:
            raise
        except (PyPdfError, ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError,
                zlib.error, MemoryError) as e:
            raise Refused("pdf") from e
        finally:
            quiet.setLevel(level)
    text = "\n\n".join(p for p in pages if p)
    if not text.strip():
        raise Refused("scan")
    return text


def pdf_problem(data: bytes) -> str | None:
    """Why a PDF is not kept ("active", "encrypted", "pdf", "busy"), or None when it is (pdf_rewrite)."""
    try:
        pdf_rewrite(data)
    except Refused as e:
        return e.reason
    return None
