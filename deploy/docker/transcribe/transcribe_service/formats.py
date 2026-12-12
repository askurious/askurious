"""The container of an uploaded recording from its first bytes, named as ffmpeg's demuxer.

ffmpeg and ffprobe get this demuxer with -f instead of probing the file: a probe could pick a playlist or a list of
other files (hls, concat) for a file that only starts like one. A file of no known container is refused at upload."""
from pathlib import Path

HEAD = 12


def demuxer(head):
    """ffmpeg's name of the container [head] (the first HEAD bytes) starts, or None for no known one: those the
    platform takes for transcription (app/interview/audio.py, sniff)."""
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"  # also WebM
    if head[:4] == b"OggS":
        return "ogg"
    if head[4:8] == b"ftyp":
        return "mov"  # MP4 and M4A
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    return None


def of(path):
    """The demuxer of the file at [path], or None."""
    with Path(path).open("rb") as f:
        return demuxer(f.read(HEAD))
