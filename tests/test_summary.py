import json
import unittest
from unittest.mock import patch

import app


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        runtime = {'session': None, 'lines': [{'text': '周四复查设备。'}, {'text': ''}],
                   'preview': {'text': '未复核草稿'}}
        active = patch.object(app, 'state', runtime)
        active.start()
        self.addCleanup(active.stop)

    @patch('app.summarize')
    @patch.multiple(app, LLM_BASE_URL='http://example.test/v1', LLM_MODEL='demo')
    def test_uses_finalized_nonblank_text_only(self, summarize):
        summarize.return_value = '週四複查設備。'
        response = self.client.post('/api/summary', json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {'text': '周四复查设备。', 'line_count': 1, 'truncated': False})
        summarize.assert_called_once_with('周四复查设备。')

    @patch('app.summarize', return_value='旧会议的总结')
    @patch.multiple(app, LLM_BASE_URL='http://example.test/v1', LLM_MODEL='demo')
    def test_manual_summary_rejects_a_request_for_a_previous_meeting(self, summarize):
        app.state['session'] = 'current'
        response = self.client.post('/api/summary', json={'session': 'previous'})
        self.assertEqual(response.status_code, 409)
        summarize.assert_not_called()

    @patch('app.summarize')
    @patch.multiple(app, LLM_BASE_URL='http://example.test/v1', LLM_MODEL='demo')
    def test_manual_summary_discards_a_result_if_a_new_meeting_started(self, summarize):
        app.state['session'] = 'previous'

        def finish_after_new_meeting(_transcript):
            app.state['session'] = 'current'
            return '旧会议的总结'

        summarize.side_effect = finish_after_new_meeting
        response = self.client.post('/api/summary', json={'session': 'previous'})
        self.assertEqual(response.status_code, 409)
        self.assertNotIn('text', response.json)

    @patch('app.summarize')
    @patch.multiple(app, LLM_BASE_URL='http://example.test/v1', LLM_MODEL='demo',
                    summary_due=0, summary_result=None, last_auto_lines=(),
                    summary_settings={'enabled': True, 'interval': 30, 'window': 60})
    def test_auto_summary_discards_a_result_if_a_new_meeting_started(self, summarize):
        app.state.update(session='previous', running=True)
        app.state['lines'][0]['audio_end'] = 98

        def finish_after_new_meeting(_transcript):
            app.state['session'] = 'current'
            return '旧会议的总结'

        summarize.side_effect = finish_after_new_meeting
        app.run_auto_summary(100, 30)
        self.assertIsNone(app.summary_result)
        self.assertFalse(app.summary_lock.locked())

    @patch('app.threading.Thread')
    @patch('app.io')
    @patch.multiple(app, capture_thread=None, summary_result={'text': '上一场'},
                    summary_due=50, last_auto_lines=('上一场',))
    def test_new_recording_resets_previous_meeting_and_accepts_its_own_tail(self, _io, thread):
        app.state['session'] = 'previous'
        self.assertTrue(app.start_listening())
        current = app.state['session']
        self.assertNotEqual(current, 'previous')
        self.assertEqual(thread.call_args.kwargs['args'], (current,))
        self.assertIsNone(app.summary_result)
        self.assertIsNone(app.summary_due)

        app.state['running'] = False
        report = {'file': 'chunk.wav', 'finished': 'now'}
        app.record_transcript('上一场迟到的句子', report, {}, None, 'previous')
        app.record_transcript('这一场的尾句', report, {}, None, current)
        self.assertEqual(app.summary_lines(), ('这一场的尾句',))

    def test_requires_finalized_text(self):
        app.state['lines'].clear()
        response = self.client.post('/api/summary', json={})
        self.assertEqual(response.status_code, 409)

    @patch('app.subprocess.run')
    @patch.multiple(app, ASR_URL='http://example.test/asr', ASR_MODEL='demo', ASR_API_KEY='test-key')
    def test_asr_configuration(self, run):
        run.return_value.stdout = json.dumps({'text': '語音'})
        self.assertEqual(app.transcribe('audio.wav'), '语音')
        args, kwargs = run.call_args
        self.assertIn('http://example.test/asr', args[0])
        self.assertIn('model=demo', args[0])
        self.assertIn('Authorization: Bearer test-key', kwargs['input'])
        self.assertNotIn('test-key', ' '.join(args[0]))

    def test_automatic_window_uses_audio_end_time(self):
        app.state['lines'] = [
            {'text': 'old', 'audio_end': 39.9},
            {'text': 'boundary', 'audio_end': 40},
            {'text': 'recent', 'audio_end': 95},
            {'text': 'future', 'audio_end': 101},
            {'text': '', 'audio_end': 99},
        ]
        self.assertEqual(app.summary_lines(100, 60), ('boundary', 'recent'))

    def test_rejects_invalid_interval(self):
        response = self.client.put('/api/summary/settings', json={
            'enabled': True, 'interval': 0, 'window': 60,
        })
        self.assertEqual(response.status_code, 400)

    @patch('app.summarize', return_value='測試總結')
    @patch.multiple(app, LLM_BASE_URL='http://example.test/v1', LLM_MODEL='demo',
                    summary_due=None, summary_result=None, last_auto_lines=(),
                    summary_settings={'enabled': True, 'interval': 30, 'window': 60})
    def test_auto_summary_runs_at_interval_without_repeating_the_same_text(self, summarize):
        app.state['running'] = True
        app.state['lines'] = [{'text': '有效语音', 'audio_end': 98}]
        app.run_auto_summary(70, 0)
        app.run_auto_summary(99, 29)
        summarize.assert_not_called()
        app.run_auto_summary(100, 30)
        app.run_auto_summary(130, 60)
        summarize.assert_called_once_with('有效语音')
        self.assertEqual(app.summary_result['text'], '测试总结')
