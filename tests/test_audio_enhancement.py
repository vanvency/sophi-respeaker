from array import array
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import app


class SingleMicrophoneTests(unittest.TestCase):
    @patch.multiple(app, ASR_AUDIO_PROFILE="single", ASR_MIC_CHANNEL=5)
    def test_conversion_selects_one_channel_and_preserves_raw_wav(self):
        frames = array("i", [2**29, 2**29, 2**29, 2**29, 2**27, 2**29, 2**29, 2**29])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            app.write_pcm_wav(path, (frames * app.SAMPLE_RATE).tobytes())
            original = path.read_bytes()
            with wave.open(str(app.make_asr_audio(path)), "rb") as result:
                self.assertEqual((result.getnchannels(), result.getframerate(), result.getsampwidth()),
                                 (1, 16000, 2))
                mono = array("h", result.readframes(result.getnframes()))
            self.assertEqual(mono[8000], 2048)
            self.assertEqual(path.read_bytes(), original)


    @patch.object(app, "ASR_AUDIO_PROFILE", "enhanced")
    def test_weak_speech_band_gets_gain_and_archive_is_unchanged(self):
        frames = array("i")
        for index in range(app.SAMPLE_RATE):
            sample = round(2**20 * math.sin(2 * math.pi * 3500 * index / app.SAMPLE_RATE))
            frames.extend([2**30, 2**30] + [sample] * 6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            app.write_pcm_wav(path, frames.tobytes())
            original = path.read_bytes()
            self.assertTrue(app.quiet_asr_audio(path))
            with wave.open(str(app.make_asr_audio(path)), "rb") as result:
                self.assertEqual((result.getnchannels(), result.getframerate(), result.getsampwidth()),
                                 (1, 16000, 2))
                enhanced = array("h", result.readframes(result.getnframes()))
            peak = max(abs(sample) for sample in enhanced[3200:8000])
            self.assertGreater(peak, 300)
            self.assertLess(peak, 32767)
            self.assertEqual(path.read_bytes(), original)
