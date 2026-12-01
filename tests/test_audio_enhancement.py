import unittest

from app import asr_audio_filter


class AudioEnhancementTests(unittest.TestCase):
    def test_filter_keeps_speech_band_and_uses_gentle_fixed_denoise(self):
        filters = asr_audio_filter()

        self.assertIn("pan=mono", filters)
        self.assertIn("highpass=f=90", filters)
        self.assertIn("lowpass=f=7600", filters)
        self.assertIn("afftdn=nr=4:nf=-80:tn=0:tr=0:gs=3", filters)
        self.assertIn("dynaudnorm", filters)


if __name__ == "__main__":
    unittest.main()
