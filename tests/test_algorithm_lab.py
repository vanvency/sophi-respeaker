import unittest

from algorithm_lab import diarization_error, edits, normalized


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


if __name__ == "__main__":
    unittest.main()
