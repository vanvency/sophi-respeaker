"""Small, real-time speech activity detector for the ReSpeaker raw stream."""
import audioop
from array import array

import webrtcvad

INPUT_RATE = 48_000
INPUT_CHANNELS = 8
OUTPUT_RATE = 16_000
MIC_CHANNELS = 6
MIC_START_CHANNEL = 2
VAD_FRAME_BYTES = 640  # 20 ms, mono 16-bit PCM at 16 kHz


def mono_s16le_16khz(raw_s32):
    """Downmix the six microphone channels and resample S32_LE to 16 kHz S16_LE."""
    samples = array("i")
    samples.frombytes(raw_s32)
    mixed = array("i", (sum(samples[offset + MIC_START_CHANNEL:offset + INPUT_CHANNELS]) // MIC_CHANNELS
                        for offset in range(0, len(samples), INPUT_CHANNELS)))
    mono16 = audioop.lin2lin(mixed.tobytes(), 4, 2)
    return audioop.ratecv(mono16, 2, 1, INPUT_RATE, OUTPUT_RATE, None)[0]


class SpeechActivity:
    """Run WebRTC VAD on 20 ms frames and bridge normal speech gaps."""
    def __init__(self, mode=2, hangover_windows=5):
        self._vad = webrtcvad.Vad(mode)
        self._hangover = 0
        self._hangover_windows = hangover_windows

    def classify_frames(self, raw_s32):
        pcm = mono_s16le_16khz(raw_s32)
        return [self._vad.is_speech(pcm[offset:offset + VAD_FRAME_BYTES], OUTPUT_RATE)
                for offset in range(0, len(pcm) - VAD_FRAME_BYTES + 1, VAD_FRAME_BYTES)]

    def analyse(self, raw_s32):
        speech_frames = sum(self.classify_frames(raw_s32))
        if speech_frames:
            self._hangover = self._hangover_windows
            speech_active = True
        else:
            speech_active = self._hangover > 0
            self._hangover = max(0, self._hangover - 1)
        return {"speech_active": speech_active,
                "speech_frames": speech_frames}
