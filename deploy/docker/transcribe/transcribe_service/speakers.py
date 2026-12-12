"""Speakers of pyannote's turns given to the words and segments of a transcript.

The same rule as WhisperX's assign_word_speakers (with fill_nearest), which the service used until 2026-12: a word
or segment gets the speaker whose turns overlap it longest; one that no turn overlaps gets the speaker of the nearest
turn. A segment whose words speak with more than one voice is then split at each change (pipeline.split_speakers).
Plain Python with sorted turns, so a three-hour recording (some 30,000 words, thousands of turns) takes well under a
second and needs neither pandas nor numpy."""
from bisect import bisect_left, bisect_right


class Turns:
    """pyannote's turns [{start, end, speaker}], sorted by start, for questions about time spans."""

    def __init__(self, turns):
        self.turns = sorted((float(t["start"]), float(t["end"]), str(t["speaker"])) for t in turns
                            if t.get("speaker") is not None and float(t["end"]) > float(t["start"]))
        self.starts = [t[0] for t in self.turns]
        self.ends = sorted((t[1], i) for i, t in enumerate(self.turns))
        # the longest turn bounds how far back a turn that still overlaps [start, end] can begin
        self.longest = max((t[1] - t[0] for t in self.turns), default=0.0)

    def speaker(self, start, end):
        """The speaker who speaks longest within [start, end]; with no overlap the one of the nearest turn; None
        without any turn."""
        if not self.turns:
            return None
        start, end = float(start), max(float(start), float(end))
        first = bisect_left(self.starts, start - self.longest)
        last = bisect_right(self.starts, end)
        overlap = {}
        for turn_start, turn_end, name in self.turns[first:last]:
            shared = min(end, turn_end) - max(start, turn_start)
            if shared > 0:
                overlap[name] = overlap.get(name, 0.0) + shared
        if overlap:
            return max(sorted(overlap), key=overlap.get)  # sorted: a tie goes to the same speaker every time
        return self.nearest(start, end)

    def nearest(self, start, end):
        """The speaker of the turn closest to [start, end] (no turn overlaps it)."""
        best, name = None, None
        # the turn that starts first after the span, and the one that ends last before it
        after = bisect_left(self.starts, end)
        if after < len(self.turns):
            best, name = self.turns[after][0] - end, self.turns[after][2]
        before = bisect_right(self.ends, (start, len(self.turns))) - 1
        if before >= 0:
            turn_end, index = self.ends[before]
            gap = start - turn_end
            if best is None or gap < best:
                best, name = gap, self.turns[index][2]
        if name is None:  # a turn around the span without overlap cannot happen; keep a speaker anyway
            name = self.turns[0][2]
        return name


def assign(turns, result):
    """result (segments with words) with the speaker of each word and segment set from turns; changed in place and
    returned. Words or segments without times keep no speaker."""
    lookup = Turns(turns)
    for segment in result.get("segments") or []:
        if "start" in segment and "end" in segment:
            name = lookup.speaker(segment["start"], segment["end"])
            if name is not None:
                segment["speaker"] = name
        for word in segment.get("words") or []:
            if "start" in word and "end" in word:
                name = lookup.speaker(word["start"], word["end"])
                if name is not None:
                    word["speaker"] = name
    return result
