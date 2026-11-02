import unittest
from array import array

from speech_analysis import SpeechActivity, mono_s16le_16khz


class SpeechAnalysisTests(unittest.TestCase):
    def test_mono_converter_downmixes_six_s32_channels_to_16khz_s16(self):
        frames = array("i", [0, 0, 1_000_000, 1_000_000,
                             1_000_000, 1_000_000, 1_000_000, 1_000_000] * 480)

        pcm = mono_s16le_16khz(frames.tobytes())

        self.assertEqual(len(pcm), 320)

    def test_converter_ignores_the_two_non_microphone_channels(self):
        frames = array("i", [1_000_000, 1_000_000, 0, 0, 0, 0, 0, 0] * 480)

        pcm = mono_s16le_16khz(frames.tobytes())

        self.assertEqual(pcm, bytes(len(pcm)))

    def test_silence_has_no_active_vad_frames(self):
        detector = SpeechActivity(mode=2, hangover_windows=0)

        result = detector.analyse(bytes(48_000 * 8 * 4 // 10))

        self.assertFalse(result["speech_active"])
        self.assertEqual(result["speech_frames"], 0)

    def test_hangover_keeps_speech_active_for_one_window(self):
        detector = SpeechActivity(mode=2, hangover_windows=1)
        detector._vad = type("Voice", (), {"is_speech": lambda *_: True})()
        self.assertTrue(detector.analyse(bytes(48_000 * 8 * 4 // 10))["speech_active"])
        detector._vad = type("Silence", (), {"is_speech": lambda *_: False})()

        self.assertTrue(detector.analyse(bytes(48_000 * 8 * 4 // 10))["speech_active"])


if __name__ == "__main__":
    unittest.main()
