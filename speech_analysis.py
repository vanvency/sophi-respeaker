"""Small, real-time speech activity detector for the ReSpeaker raw stream."""
import audioop
import numpy as np
import webrtcvad

INPUT_RATE = 48_000
INPUT_CHANNELS = 8
OUTPUT_RATE = 16_000
MIC_CHANNELS = 6
MIC_START_CHANNEL = 2
QUIET_HISTORY_FRAMES = 750  # 15 seconds
VAD_FRAME_BYTES = 640  # 20 ms, mono 16-bit PCM at 16 kHz


def mono_s16le_16khz(raw_s32):
    """Downmix the six microphone channels and resample S32_LE to 16 kHz S16_LE."""
    samples = np.frombuffer(raw_s32, dtype="<i4").reshape(-1, INPUT_CHANNELS)
    microphones = samples[:, MIC_START_CHANNEL:]
    # Accumulate in 64 bits and retain the original floor division for signed PCM.
    mixed = (microphones.sum(axis=1, dtype=np.int64) // MIC_CHANNELS).astype("<i4")
    mono16 = audioop.lin2lin(mixed.tobytes(), 4, 2)
    return audioop.ratecv(mono16, 2, 1, INPUT_RATE, OUTPUT_RATE, None)[0]


def frame_speech_power(raw_s32):
    """Measure speech-band activity across the microphones before they are mixed."""
    samples = np.frombuffer(raw_s32, dtype="<i4").reshape(-1, INPUT_CHANNELS)
    microphones = samples[::INPUT_RATE // OUTPUT_RATE, MIC_START_CHANNEL:]
    frames = microphones.reshape(-1, VAD_FRAME_BYTES // 2, MIC_CHANNELS).astype(np.float32)
    # The first difference attenuates stationary low-frequency noise in the room.
    power = np.mean(np.diff(frames, axis=1) ** 2, axis=1)
    return np.partition(power, MIC_CHANNELS // 2, axis=1)[:, MIC_CHANNELS // 2:].mean(axis=1)


class SpeechActivity:
    """Run WebRTC VAD on 20 ms frames and bridge normal speech gaps."""
    def __init__(self, mode=2, hangover_windows=5, quiet_rms=None):
        self._vad = webrtcvad.Vad(mode)
        self._quiet_vad = webrtcvad.Vad(mode) if quiet_rms is not None else None
        self._quiet_rms = quiet_rms
        self._loud_history = 0
        self._hangover = 0
        self._hangover_windows = hangover_windows

    def classify_frames(self, raw_s32):
        pcm = mono_s16le_16khz(raw_s32)
        flags = []
        for offset in range(0, len(pcm) - VAD_FRAME_BYTES + 1, VAD_FRAME_BYTES):
            frame = pcm[offset:offset + VAD_FRAME_BYTES]
            speech = self._vad.is_speech(frame, OUTPUT_RATE)
            if self._quiet_vad is not None:
                if audioop.rms(frame, 2) >= self._quiet_rms:
                    self._loud_history = QUIET_HISTORY_FRAMES
                else:
                    self._loud_history = max(0, self._loud_history - 1)
                quiet_speech = self._quiet_vad.is_speech(audioop.mul(frame, 2, 2.0), OUTPUT_RATE)
                if not self._loud_history:
                    speech = quiet_speech
            flags.append(speech)
        return flags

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
