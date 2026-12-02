from array import array
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import app


class SingleMicrophoneTests(unittest.TestCase):
    @patch.object(app, "ASR_MIC_CHANNEL", 5)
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
