import unittest

from transcription_segments import END_SILENCE, SpeechSegmenter, trim_overlap


class TranscriptionSegmentTests(unittest.TestCase):
    def setUp(self):
        self.segmenter = SpeechSegmenter(1)

    def feed(self, count, speech):
        return [segment for _ in range(count)
                if (segment := self.segmenter.push(b'x', speech)) is not None]

    def test_crosses_archive_boundary_and_keeps_preroll_and_tail(self):
        self.feed(230, False)
        self.assertEqual(self.feed(60, True), [])
        [segment] = self.feed(END_SILENCE, False)
        self.assertEqual((segment.start, segment.end, len(segment.pcm)), (180, 315, 135))
        self.assertEqual(segment.overlap, 0)

    def test_keeps_context_across_a_two_second_pause(self):
        self.feed(60, True)
        self.assertEqual(self.feed(100, False), [])
        self.feed(60, True)
        [segment] = self.feed(END_SILENCE, False)
        self.assertEqual((segment.start, segment.end), (0, 245))

    def test_max_duration_continues_with_overlap(self):
        [first] = self.feed(1000, True)
        self.feed(70, True)
        second = self.segmenter.finish()
        self.assertEqual((first.start, first.end), (0, 1000))
        self.assertEqual((second.start, second.end, second.overlap), (900, 1070, 100))

    def test_stop_keeps_short_speech_but_drops_isolated_noise(self):
        self.feed(1, True)
        self.assertIsNone(self.segmenter.finish())
        self.feed(6, True)
        self.assertIsNotNone(self.segmenter.finish())

    def test_chinese_and_english_overlap(self):
        self.assertEqual(trim_overlap('明天安排开会。', '安排开会，然后吃饭。'), '然后吃饭。')
        self.assertEqual(trim_overlap('Please send the revised budget.', 'The revised budget to finance.'), 'to finance.')
        self.assertEqual(trim_overlap('好。', '好，继续。'), '好，继续。')

    def test_final_text_keeps_separate_rows_and_removes_exact_overlap(self):
        from unittest.mock import patch
        import app

        state = {'lines': []}
        first = {'session': 'a', 'start_sample': 0, 'end_sample': 9600, 'overlap_samples': 0}
        second = {'session': 'a', 'start_sample': 4800, 'end_sample': 14400, 'overlap_samples': 4800}
        state['session'] = first['session']
        with patch.object(app, 'state', state):
            app.record_transcript('明天安排开会。', {'file': 'one.wav', 'finished': 'now'}, {}, first, first['session'])
            app.record_transcript('安排开会，然后吃饭。', {'file': 'two.wav', 'finished': 'later'}, {}, second, second['session'])
        self.assertEqual([line['text'] for line in state['lines']], ['明天安排开会。', '然后吃饭。'])
        self.assertEqual([line['segments'] for line in state['lines']], [[first], [second]])
