from array import array
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

import app
from asr_enhancement import RATE, enhance_mics


class BeamformingTests(unittest.TestCase):
    def test_keeps_speech_that_cancels_in_the_raw_mix(self):
        time = np.arange(3 * RATE, dtype=np.float32) / RATE
        active = (time % 0.5) < 0.28
        speech = 0.005 * np.sin(2 * np.pi * 1400 * time) * active
        rumble = 0.02 * np.sin(2 * np.pi * 45 * time)
        audio = rumble[:, None] + speech[:, None] * np.array([1, -1, 1, -1, 1, -1])
        output = enhance_mics(audio.astype(np.float32))
        self.assertEqual((len(output), output.dtype), (len(time), np.dtype("<i2")))
        spectrum = np.abs(np.fft.rfft(output))
        self.assertGreater(spectrum[1400 * 3], np.max(spectrum) / 3)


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
            self.assertEqual(app.analyze_asr_audio(path), (True, None, 0.0))
            with wave.open(str(app.make_asr_audio(path)), "rb") as result:
                self.assertEqual((result.getnchannels(), result.getframerate(), result.getsampwidth()),
                                 (1, 16000, 2))
                enhanced = array("h", result.readframes(result.getnframes()))
            peak = max(abs(sample) for sample in enhanced[3200:8000])
            self.assertGreater(peak, 300)
            self.assertLess(peak, 32767)
            self.assertEqual(path.read_bytes(), original)

    @patch.object(app, "ASR_AUDIO_PROFILE", "enhanced")
    def test_cancelling_microphones_fall_back_to_a_speech_channel(self):
        frames = array("i")
        for index in range(app.SAMPLE_RATE):
            burst = (index // (app.SAMPLE_RATE // 5)) % 2
            speech = burst * round(2**22 * math.sin(2 * math.pi * 1600 * index / app.SAMPLE_RATE))
            noise = round(2**23 * math.sin(2 * math.pi * 50 * index / app.SAMPLE_RATE))
            frames.extend([0, 0, noise + speech, noise - speech, noise + speech,
                           noise - speech, noise + speech, noise - speech])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            app.write_pcm_wav(path, frames.tobytes())
            original = path.read_bytes()
            _, channel, gain = app.analyze_asr_audio(path)
            self.assertEqual(channel, app.MIC_START_CHANNEL)
            self.assertGreater(gain, 0)
            with wave.open(str(app.make_asr_audio(path)), "rb") as result:
                result.setpos(4000)
                mono = array("h", result.readframes(2000))
            self.assertGreater(max(mono), 500)
            self.assertEqual(path.read_bytes(), original)


@patch.object(app, "ASR_AUDIO_PROFILE", "enhanced")
class SparseTranscriptionTests(unittest.TestCase):
    raw = Path("speech.wav")
    prepared = Path("speech-asr.wav")
    segment = {"id": "speech"}
    recovered = "第一步要梳理知识工作的目标和输入第二步要明确输出标准再验证结果"
    confirming = "第一步要梳理知识工作的目标和输入第二步要确认输出标准再验证结果"

    @patch("app.event")
    @patch("app.write_beamformed_audio", return_value=True)
    @patch("app.transcribe")
    def test_alternate_beam_recovers_a_partial_final_transcript(self, transcribe, beamform, event):
        partial = "还需要确认输出标准"
        recovered = "第一步要梳理知识工作的目标和输入然后还需要确认输出标准并把结果记录下来"
        transcribe.side_effect = [partial, recovered]

        self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, self.segment), recovered)
        self.assertTrue(beamform.call_args.kwargs["minimum_variance"])
        self.assertEqual(event.call_args.kwargs["reason"], "alternate_beam")

    @patch("app.event")
    @patch("app.convert_asr_audio", return_value=prepared)
    @patch("app.transcribe")
    def test_retries_publish_only_a_corroborated_result(self, transcribe, convert, event):
        transcribe.side_effect = ["", self.recovered, self.confirming]
        self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, self.segment), self.recovered)
        self.assertEqual(transcribe.call_count, 3)
        self.assertIn("highpass=f=90", convert.call_args_list[0].args[1])
        self.assertIn("highpass=f=185", convert.call_args_list[1].args[1])
        self.assertEqual(event.call_args.args[1:3], ("asr_retry", "recovered"))

    @patch("app.event")
    @patch("app.convert_asr_audio", return_value=prepared)
    @patch("app.transcribe")
    def test_short_or_disagreeing_retry_keeps_primary_result(self, transcribe, convert, event):
        for result, count in (("谢谢收看", 2), ("心若止水秋风夜雨江山四海风云天地乾坤琴棋书画诗词歌赋山河壮丽", 3)):
            with self.subTest(result=result):
                transcribe.reset_mock()
                transcribe.side_effect = ["很重要", result] if count == 2 else ["很重要", self.recovered, result]
                self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, self.segment), "很重要")
                self.assertEqual(transcribe.call_count, count)
                self.assertEqual(event.call_args.args[1:3], ("asr_retry", "kept_first"))

    @patch("app.event")
    @patch("app.convert_asr_audio", side_effect=TimeoutError)
    @patch("app.transcribe", return_value="通过")
    def test_conversion_failure_keeps_primary_result(self, transcribe, convert, event):
        self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, self.segment), "通过")
        transcribe.assert_called_once_with(self.prepared)
        self.assertEqual(event.call_args.args[1:3], ("asr_retry", "skipped"))

    @patch("app.event")
    @patch("app.convert_asr_audio")
    @patch("app.transcribe", return_value="")
    def test_backlog_and_fixed_windows_skip_retry(self, transcribe, convert, event):
        with patch.object(app.asr_queue, "empty", return_value=False):
            self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, self.segment), "")
        self.assertEqual(app.transcribe_final(self.raw, self.prepared, 10, None), "")
        convert.assert_not_called()
