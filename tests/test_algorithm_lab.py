import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from algorithm_lab import diarization_error, edits, normalized
from benchmark_asr import load_cases, totals


class BenchmarkScoringTests(unittest.TestCase):
    def test_mandarin_scoring_ignores_case_spacing_and_script(self):
        self.assertEqual(normalized("ＡＩ，會議！"), normalized("AI 会议"))
        self.assertEqual(edits(normalized("今天开会"), normalized("今天不开会呀")), 2)

    def test_speaker_scoring_relabels_speakers_and_counts_overlap_miss(self):
        ref = [{"start": 0, "end": 1, "speaker": "A"},
               {"start": .5, "end": 1.5, "speaker": "B"}]
        pred = [{"start": 0, "end": 1, "speaker": 8},
                {"start": 1, "end": 1.5, "speaker": 4}]
        result = diarization_error(ref, pred, 1.5)
        self.assertAlmostEqual(result["der"], .25)
        self.assertAlmostEqual(result["miss_seconds"], .5)
        self.assertAlmostEqual(result["confusion_seconds"], 0)

    def test_manifest_does_not_treat_overlapping_meeting_turns_as_separate_clips(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "meeting.wav").touch()
            (root / "meeting.gt.json").write_text(json.dumps({
                "annotation": "published", "source": "fixture",
                "segments": [{"start": 0, "end": 2, "text": "你好"},
                             {"start": 1, "end": 3, "text": "大家好"}],
            }), encoding="utf-8")
            entry = {"id": "meeting", "group": "example", "audio": "meeting.wav",
                     "reference": "meeting.gt.json", "input": "mix"}
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps(entry), encoding="utf-8")
            self.assertEqual(len(load_cases(manifest)), 1)
            manifest.write_text(json.dumps({**entry, "input": "clips"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-overlapping"):
                load_cases(manifest)

    def test_overall_accuracy_is_weighted_by_reference_characters(self):
        result = totals([{"edits": 1, "reference_characters": 2},
                         {"edits": 2, "reference_characters": 18}])
        self.assertEqual(result["cer"], 0.15)
        self.assertEqual(result["character_accuracy"], 0.85)


if __name__ == "__main__":
    unittest.main()
