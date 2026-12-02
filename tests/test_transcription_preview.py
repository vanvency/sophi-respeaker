import unittest
from unittest.mock import patch

import app
from transcription_segments import SpeechSegmenter


class TranscriptionTextTests(unittest.TestCase):
    @patch("app.subprocess.run")
    def test_asr_response_normalizes_chinese_and_keeps_mixed_text(self, run):
        run.return_value.stdout = '{"text": "  歡迎使用語音辨識，請確認錄音正常。 ReSpeaker 6  "}'
        self.assertEqual(app.transcribe("sample.wav"), "欢迎使用语音辨识，请确认录音正常。 ReSpeaker 6")


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.runtime = {'running': True, 'preview': None}
        self.runtime_patch = patch.object(app, 'state', self.runtime)
        self.runtime_patch.start()
        self.addCleanup(self.runtime_patch.stop)
        self.addCleanup(app.invalidate_preview)

    def test_snapshot_uses_same_start_as_final_segment(self):
        segmenter = SpeechSegmenter(1)
        for _ in range(100):
            segmenter.push(b'x', True)
        preview = segmenter.preview(0)
        self.assertIsNotNone(preview)
        self.assertEqual(preview.start, segmenter.finish().start)

    def test_replaces_pending_revision_and_discards_late_result(self):
        app.offer_preview('a', 100, b'first')
        app.offer_preview('a', 180, b'next')
        self.assertEqual(app.pending_preview, ('a', 180, b'next', None))
        app.publish_preview('a', 100, 'older audio')
        self.assertEqual(self.runtime['preview']['text'], 'older audio')
        app.publish_preview('a', 180, 'draft')
        app.publish_preview('a', 100, 'obsolete')
        self.assertEqual(self.runtime['preview']['text'], 'draft')
        app.invalidate_preview()
        app.publish_preview('a', 180, 'late')
        self.assertIsNone(self.runtime['preview'])

    def test_finalizing_retains_visible_draft_until_matching_final(self):
        app.offer_preview('a', 100, b'audio')
        app.publish_preview('a', 100, 'draft')
        app.invalidate_preview(clear=False)
        app.publish_preview('a', 100, 'late')
        self.assertEqual(self.runtime['preview']['text'], 'draft')
        app.clear_preview_result('other')
        self.assertIsNotNone(self.runtime['preview'])
        app.clear_preview_result('a')
        self.assertIsNone(self.runtime['preview'])

    def test_preview_waits_for_final_preparation_and_asr(self):
        import queue

        preparing = queue.Queue()
        ready = queue.Queue()
        with patch.multiple(app, prepare_queue=preparing, asr_queue=ready):
            app.offer_preview('a', 100, b'audio')
            preparing.put(object())
            preparing.get_nowait()
            self.assertIsNone(app.take_preview())
            ready.put(object())
            preparing.task_done()
            self.assertIsNone(app.take_preview())
            ready.get_nowait()
            self.assertIsNone(app.take_preview())
            ready.task_done()
            self.assertEqual(app.take_preview(), ('a', 100, b'audio', None))
