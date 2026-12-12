"""The transcription service names the container to ffmpeg instead of letting it probe (transcribe_service/formats.py)."""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/docker/transcribe"))
from transcribe_service import formats  # noqa: E402

ROOT = Path(__file__).resolve().parents[2] / "deploy/docker/transcribe/transcribe_service"


def test_known_containers_get_their_demuxer_and_others_none():
    assert formats.demuxer(b"\x1a\x45\xdf\xa3" + b"\0" * 8) == "matroska"
    assert formats.demuxer(b"OggS" + b"\0" * 8) == "ogg"
    assert formats.demuxer(b"\0\0\0\x20ftypM4A ") == "mov"
    assert formats.demuxer(b"RIFF\0\0\0\0WAVE") == "wav"
    assert formats.demuxer(b"ID3\x04" + b"\0" * 8) == "mp3"
    assert formats.demuxer(b"\xff\xfb\x90\x00") == "mp3"
    for head in (b"#EXTM3U\n", b"ffconcat version 1.0", b"", b"audio"):
        assert formats.demuxer(head) is None


def test_ffmpeg_and_ffprobe_are_told_the_container():
    pipeline = (ROOT / "pipeline.py").read_text(encoding="utf-8")
    estimates = (ROOT / "estimates.py").read_text(encoding="utf-8")
    assert '"-f", container, "-i"' in pipeline
    assert "'-f', container" in estimates and "file,pipe" not in estimates


def test_an_upload_of_no_known_container_is_refused(tmp_path):
    from transcribe_service.queue import Queue
    from transcribe_service.settings import Settings, options

    queue = Queue(Settings(tmp_path / "state", tmp_path / "models", "x" * 48, min_free_mb=0, max_bytes=100))
    for head in (b"#EXTM3U\nfile.ts", b"plain bytes"):
        try:
            queue.submit(io.BytesIO(head), options({}))
        except ValueError as error:
            assert str(error) == "unsupported_audio"
        else:
            raise AssertionError("taken")
    assert not list(queue.files.glob("*.audio"))
