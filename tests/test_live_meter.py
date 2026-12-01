import unittest
from array import array
from unittest.mock import patch

import app
from app import arecord_command, asr_report, live_audio_snapshot, pulse_capture_sources


class LiveAudioSnapshotTests(unittest.TestCase):
    def test_reports_six_normalized_levels_and_direction(self):
        frames = array("i")
        for _ in range(40):
            frames.extend([0, 0, 10_000_000, 20_000_000, 400_000_000, 30_000_000,
                           10_000_000, 20_000_000])

        phase = {"available": True, "degree": 120, "label": "SE", "confidence": 0.8,
                 "uncertain": False, "source": "gcc_phat"}
        vad = type("Speech", (), {"analyse": lambda *_: {"speech_active": True, "speech_frames": 5}})()
        with patch.object(app, "speech_activity", vad), patch.object(app, "estimate_phase_direction", return_value=phase):
            snapshot = live_audio_snapshot(frames.tobytes())

        self.assertEqual(len(snapshot["levels"]), 6)
        self.assertEqual(snapshot["levels"][2], 1.0)
        self.assertEqual(snapshot["direction"]["degree"], 120)
        self.assertFalse(snapshot["direction"]["uncertain"])

    def test_led_level_uses_absolute_volume(self):
        quiet = array("i", [0, 0, 2_000_000, 0, 0, 0, 0, 0]) * 40
        loud = array("i", [0, 0, 20_000_000, 0, 0, 0, 0, 0]) * 40

        quiet_snapshot = live_audio_snapshot(quiet.tobytes())
        loud_snapshot = live_audio_snapshot(loud.tobytes())

        self.assertEqual(quiet_snapshot["levels"], loud_snapshot["levels"])
        self.assertGreater(loud_snapshot["led_level"], quiet_snapshot["led_level"])

    def test_silence_is_uncertain(self):
        snapshot = live_audio_snapshot(bytes(8 * 4 * 20))

        self.assertEqual(snapshot["levels"], [0.0] * 6)
        self.assertTrue(snapshot["direction"]["uncertain"])

    def test_quiet_biased_noise_is_uncertain(self):
        """Static channel imbalance without VAD speech must not point the ring."""
        frames = array("i")
        for _ in range(40):
            frames.extend([0, 0, 2_400_000, 2_200_000, 2_000_000, 1_800_000, 8_000, 8_000])

        vad = type("Silence", (), {"analyse": lambda *_: {"speech_active": False, "speech_frames": 0}})()
        with patch.object(app, "speech_activity", vad):
            snapshot = live_audio_snapshot(frames.tobytes())

        self.assertTrue(snapshot["direction"]["uncertain"])
        self.assertEqual(snapshot["direction"]["reason"], "no_speech")

    def test_asr_report_carries_request_bytes_and_latency(self):
        report = asr_report("clip.wav", 12_345, 0.4, 0.0, 1.1, "ok")

        self.assertEqual(report["request_bytes"], 12_345)
        self.assertEqual(report["latency_s"], 1.1)

    def test_finds_the_respeaker_pulse_source(self):
        sources = "0\talsa_output.platform-bcm2835_audio.analog-stereo.monitor\n2\talsa_input.platform-soc_sound.multichannel-input\n"

        self.assertEqual(pulse_capture_sources(sources), ["2"])

    def test_capture_command_requests_low_latency_alsa_period(self):
        command = arecord_command()

        self.assertIn("--period-time=50000", command)
        self.assertIn("--buffer-time=250000", command)
        self.assertEqual(command[-1], "raw")


if __name__ == "__main__":
    unittest.main()
