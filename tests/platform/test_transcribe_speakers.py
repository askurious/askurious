"""The transcription service after the change to Cohere Transcribe 2 (2026-12-12): CrispASR's words become segments
(pipeline.segments_from) and each word and segment gets the speaker of pyannote's turns (transcribe_service/speakers.py,
the rule WhisperX's assign_word_speakers with fill_nearest followed until then)."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/docker/transcribe"))
from transcribe_service import pipeline, speakers  # noqa: E402


def _word(text, start, end):
    return {"text": text, "offsets": {"from": start, "to": end}}


def test_words_become_segments_cut_at_sentences_and_pauses():
    data = {"transcription": [{"text": "…", "words": [
        _word("Guten", 0, 400), _word("Tag.", 400, 900), _word("Wie", 1000, 1200), _word("geht's", 1200, 1500),
        _word("dir", 3000, 3300), _word(" ", 3300, 3300), {"text": "kaputt", "offsets": {}}]}]}
    segments = pipeline.segments_from(data, "de")
    assert [s["text"] for s in segments] == ["Guten Tag.", "Wie geht's", "dir"]
    assert segments[0]["start"] == 0 and segments[0]["end"] == 0.9
    assert segments[1]["words"] == [{"word": "Wie", "start": 1.0, "end": 1.2}, {"word": "geht's", "start": 1.2, "end": 1.5}]


def test_japanese_and_chinese_join_without_spaces_and_cut_at_their_full_stop():
    data = {"transcription": [{"words": [_word("你好", 0, 300), _word("。", 300, 350), _word("谢谢", 400, 700)]}]}
    assert [s["text"] for s in pipeline.segments_from(data, "zh")] == ["你好。", "谢谢"]
    assert pipeline.segments_from({}, "de") == [] and pipeline.segments_from({"transcription": None}, "de") == []


def test_each_word_gets_the_speaker_who_overlaps_it_longest():
    turns = [{"start": 0.0, "end": 1.6, "speaker": "SPEAKER_00"}, {"start": 1.4, "end": 4.0, "speaker": "SPEAKER_01"}]
    result = {"segments": [{"start": 0.0, "end": 3.0, "words": [
        {"word": "Hallo", "start": 0.0, "end": 1.0}, {"word": "na", "start": 1.4, "end": 1.8},
        {"word": "gut", "start": 2.0, "end": 3.0}]}]}
    speakers.assign(turns, result)
    assert [w["speaker"] for w in result["segments"][0]["words"]] == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_01"]
    assert result["segments"][0]["speaker"] == "SPEAKER_00"   # 1.6 s against 1.6 s: a tie goes to the first name
    split = pipeline.split_speakers(result["segments"])
    assert [(s["text"], s["speaker"]) for s in split] == [("Hallo", "SPEAKER_00"), ("na gut", "SPEAKER_01")]


def test_a_word_in_a_gap_gets_the_nearest_speaker_and_without_turns_none():
    turns = [{"start": 0.0, "end": 1.0, "speaker": "A"}, {"start": 5.0, "end": 6.0, "speaker": "B"}]
    result = {"segments": [{"start": 1.2, "end": 4.5, "words": [
        {"word": "eins", "start": 1.2, "end": 1.5}, {"word": "zwei", "start": 4.2, "end": 4.5},
        {"word": "ohne Zeit"}]}]}
    speakers.assign(turns, result)
    words = result["segments"][0]["words"]
    assert [w.get("speaker") for w in words] == ["A", "B", None]
    empty = {"segments": [{"start": 0, "end": 1, "words": [{"word": "x", "start": 0, "end": 1}]}]}
    assert "speaker" not in speakers.assign([], empty)["segments"][0]["words"][0]
    assert speakers.Turns([{"start": 2, "end": 2, "speaker": "A"}, {"start": 0, "end": 1}]).turns == []


def test_a_long_recording_is_assigned_quickly():
    """Three hours: some 30,000 words and 3,000 turns in well under a second of CPU time."""
    turns = [{"start": i * 3.6, "end": i * 3.6 + 3.8, "speaker": f"S{i % 3}"} for i in range(3000)]
    words = [{"word": "w", "start": i * 0.36, "end": i * 0.36 + 0.3} for i in range(30000)]
    began = time.process_time()
    speakers.assign(turns, {"segments": [{"start": 0, "end": 10800, "words": words}]})
    assert time.process_time() - began < 2 and all("speaker" in w for w in words)


def test_diarize_takes_segmentation_windows_in_batches(monkeypatch, tmp_path):
    """pyannote's segmentation takes SEGMENTATION_BATCH windows at once (E9, 2026-12-12: 32 was 9 % faster than 1 on
    the server, same turns); the embedding keeps the batch of config-runtime.yaml."""
    import types

    import numpy as np

    seen = {}

    class Annotation:
        def itertracks(self, yield_label):
            return iter([(types.SimpleNamespace(start=0.0, end=1.5), None, "SPEAKER_00")])

    class FakePipeline:
        segmentation_batch_size = 1

        @classmethod
        def from_pretrained(cls, path):
            seen["config"] = path
            return cls()

        def to(self, device):
            return self

        def __call__(self, audio):
            seen["batch"] = self.segmentation_batch_size
            return types.SimpleNamespace(speaker_diarization=Annotation())

    torch = types.SimpleNamespace(set_num_threads=lambda n: seen.setdefault("threads", n), device=lambda name: name,
                                  from_numpy=lambda a: types.SimpleNamespace(unsqueeze=lambda i: a))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "pyannote", types.ModuleType("pyannote"))
    monkeypatch.setitem(sys.modules, "pyannote.audio", types.SimpleNamespace(Pipeline=FakePipeline))
    turns = pipeline.diarize(tmp_path, np.zeros(16000, dtype=np.float32), 6)
    assert pipeline.SEGMENTATION_BATCH == 32
    assert seen["batch"] == 32 and seen["threads"] == 6
    assert seen["config"].endswith("config-runtime.yaml")
    assert turns == [{"start": 0.0, "end": 1.5, "speaker": "SPEAKER_00"}]


def test_transcription_asks_crispasr_for_a_clean_draft(monkeypatch, tmp_path):
    """CrispASR runs with --transcript-mode clean (Ralf 2026-12-12): fillers and stutters stay out of the draft."""
    import json
    import types

    seen = {}

    def run(args, **kwargs):
        seen["args"] = args
        out = args[args.index("-of") + 1]
        Path(out + ".json").write_text(json.dumps({"transcription": [{"text": "Hallo.", "words": [
            _word("Hallo.", 0, 500)]}]}), encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(pipeline.subprocess, "run", run)
    result = pipeline.transcribe(tmp_path / "m.gguf", b"\0\0" * 1600, "de", 6, tmp_path / "job")
    args = seen["args"]
    assert pipeline.TRANSCRIPT_MODE == "clean"
    assert args[args.index("--transcript-mode") + 1] == "clean"
    assert [s["text"] for s in result["segments"]] == ["Hallo."]
