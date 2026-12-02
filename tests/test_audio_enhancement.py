from array import array
import math
from pathlib import Path
import tempfile
import unittest
import wave

from app import SAMPLE_RATE, asr_audio_filter, make_asr_audio, quiet_asr_audio, write_pcm_wav


class AudioEnhancementTests(unittest.TestCase):
    def test_filter_keeps_speech_band_and_uses_gentle_fixed_denoise(self):
        filters = asr_audio_filter()

        self.assertIn("pan=mono", filters)
        self.assertIn("highpass=f=90", filters)
        self.assertIn("lowpass=f=7600", filters)
        self.assertIn("afftdn=nr=4:nf=-80:tn=0:tr=0:gs=3", filters)
        self.assertIn("dynaudnorm", filters)

    def test_quiet_profile_uses_upper_level_instead_of_silence_average(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            for amplitude, expected in ((2**19, True), (2**26, False)):
                quiet = array("i", [0] * 8) * (SAMPLE_RATE // 2)
                voiced = array("i", [0, 0] + [amplitude] * 6) * (SAMPLE_RATE // 2)
                write_pcm_wav(path, (quiet + voiced).tobytes())
                self.assertEqual(quiet_asr_audio(path), expected)

    def test_quiet_speech_band_gets_usable_gain_without_clipping(self):
        pcm = array("i")
        for amplitude in (2**19, 2**20):
            for index in range(SAMPLE_RATE):
                value = round(amplitude * math.sin(2 * math.pi * 3500 * index / SAMPLE_RATE))
                pcm.extend([0, 0] + [value] * 6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            write_pcm_wav(path, pcm.tobytes())
            with wave.open(str(make_asr_audio(path)), "rb") as result:
                samples = array("h", result.readframes(result.getnframes()))
        self.assertGreater(max(samples[3200:8000]), 300)
        self.assertLess(max(samples), 32767)


if __name__ == "__main__":
    unittest.main()
