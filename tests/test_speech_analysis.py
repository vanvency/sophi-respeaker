import unittest
from array import array
from unittest.mock import Mock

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

    def test_mono_converter_preserves_signed_peaks_and_rounds_negative_mixes_down(self):
        for mics, expected in (([2**31 - 1] * 6, 32767), ([-2**31] * 6, -32768),
                               ([-1, 0, 0, 0, 0, 0], -1)):
            with self.subTest(mics=mics):
                frames = array("i", [0, 0, *mics]) * 960
                pcm = mono_s16le_16khz(frames.tobytes())
                self.assertEqual(array("h", pcm).tolist(), [expected] * 320)

    def test_gain_for_detection_boosts_quiet_samples_without_wrapping_loud_samples(self):
        detector = SpeechActivity(quiet_rms=155)
        detector._quiet_vad = Mock()
        for sample, expected in ((131072, 4), (0, 0), (2**30, 32767)):
            frames = array("i", [0, 0] + [sample] * 6) * 960
            detector.classify_frames(frames.tobytes())
            frame, rate = detector._quiet_vad.is_speech.call_args.args
            self.assertEqual(rate, 16000)
            self.assertEqual(array("h", frame).tolist(), [expected] * 320)

    def test_recent_loud_speech_suspends_quiet_detection(self):
        detector = SpeechActivity(quiet_rms=155)
        detector._vad = Mock()
        detector._vad.is_speech.return_value = False
        detector._quiet_vad = Mock()
        detector._quiet_vad.is_speech.return_value = True
        quiet = (array("i", [0, 0] + [131072] * 6) * 960).tobytes()
        loud = (array("i", [0, 0] + [2**25] * 6) * 960).tobytes()
        self.assertEqual(detector.classify_frames(quiet), [True])
        self.assertEqual(detector.classify_frames(loud + quiet), [False, False])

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
