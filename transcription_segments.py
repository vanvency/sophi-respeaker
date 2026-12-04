"""Speech segments and transcript overlap for continuous 20 ms PCM frames."""
from collections import deque
from dataclasses import dataclass
import re
from statistics import median

FRAME_MS = 20
ONSET = 6
PREROLL = 50
# Keep sentence pauses and brief VAD dropouts inside the same recognition window.
END_SILENCE = 140
TAIL = 25
SOFT_LIMIT = 750
HARD_LIMIT = 1000
OVERLAP = 100
PREVIEW_MIN_FRAMES = 50
PREVIEW_INTERVAL_FRAMES = 60
PAUSE_SEARCH = 300
PAUSE_WINDOW = 7


@dataclass(frozen=True)
class Segment:
    start: int
    end: int
    overlap: int
    pcm: bytes


class SpeechSegmenter:
    def __init__(self, frame_bytes):
        self.frame_bytes = frame_bytes
        self.position = 0
        self.prefix = deque(maxlen=PREROLL + ONSET)
        self.frames = []
        self.power = deque(maxlen=PAUSE_SEARCH)
        self.speech_run = 0
        self.silence_run = 0
        self.overlap = 0
        self.last_speech = 0

    def push(self, pcm, speech, power=None):
        if len(pcm) != self.frame_bytes:
            raise ValueError('expected exactly one PCM frame')
        self.position += 1
        if power is not None:
            self.power.append(power)
        if speech:
            self.last_speech = self.position
            self.speech_run += 1
            self.silence_run = 0
        else:
            self.speech_run = 0
            self.silence_run += 1
        if not self.frames:
            self.prefix.append(pcm)
            if self.speech_run >= ONSET:
                self.frames = list(self.prefix)
                self.prefix.clear()
            return None
        self.frames.append(pcm)
        if self.silence_run >= END_SILENCE:
            return self.finish()
        if len(self.frames) == SOFT_LIMIT and len(self.power) == PAUSE_SEARCH:
            powers = list(self.power)
            windows = [sum(powers[index:index + PAUSE_WINDOW]) / PAUSE_WINDOW
                       for index in range(PAUSE_SEARCH - PAUSE_WINDOW + 1)]
            quietest = min(range(len(windows)), key=windows.__getitem__)
            if windows[quietest] < 0.4 * median(powers):
                end = self.position - PAUSE_SEARCH + quietest + PAUSE_WINDOW // 2
                segment = self._segment(end)
                self.frames = self.frames[end - segment.start:]
                self.overlap = 0
                return segment
        if len(self.frames) >= HARD_LIMIT or (len(self.frames) >= SOFT_LIMIT and self.silence_run >= TAIL):
            segment = self._segment(self.position)
            self.frames = self.frames[-OVERLAP:]
            self.overlap = OVERLAP
            return segment
        return None

    def _segment(self, end):
        start = self.position - len(self.frames)
        return Segment(start, end, self.overlap, b''.join(self.frames[:end - start]))

    def preview(self, after):
        if (self.silence_run >= TAIL or len(self.frames) - self.overlap < PREVIEW_MIN_FRAMES
                or self.position - after < PREVIEW_INTERVAL_FRAMES):
            return None
        return self._segment(self.position)

    def finish(self):
        end = min(self.position, self.last_speech + TAIL)
        start = self.position - len(self.frames)
        segment = None
        if self.frames and self.last_speech > start + self.overlap:
            segment = self._segment(end)
        self.prefix.extend(self.frames[end - start:] if segment else ())
        self.frames = []
        self.overlap = self.speech_run = self.silence_run = 0
        return segment


TOKENS = re.compile(r'[\u3400-\u9fff]|[^\W\u3400-\u9fff]+', re.UNICODE)


def trim_overlap(previous, current):
    """Remove a conservative textual match inside an overlapping audio boundary."""
    left = [match[0].casefold() for match in TOKENS.finditer(previous)]
    right = list(TOKENS.finditer(current))
    for count in range(min(12, len(left), len(right)), 2, -1):
        prefix = [match[0].casefold() for match in right[:count]]
        if sum(map(len, prefix)) >= 4 and left[-count:] == prefix:
            return current[right[count - 1].end():].lstrip(' ,，。.!！?？:：;；、')
    return current


def trim_repetitive_tail(text):
    """Keep one copy of a long, exactly repeated phrase at the end of an ASR result."""
    matches = list(TOKENS.finditer(text))
    tokens = [match[0].casefold() for match in matches]
    count = len(tokens)
    if count < 24:
        return text
    for period in range(1, min(12, count // 8) + 1):
        earliest = None
        # Some decoders hit their output limit partway through the last copy.
        for remainder in range(period):
            end = count - remainder
            unit = tokens[end - period:end]
            if remainder and tokens[end:] != unit[:remainder]:
                continue
            start = end - period
            while start >= period and tokens[start - period:start] == unit:
                start -= period
            if end - start >= max(24, 8 * period) and (earliest is None or start < earliest):
                earliest = start
        if earliest is not None:
            return text[:matches[earliest + period].start()].rstrip()
    return text
