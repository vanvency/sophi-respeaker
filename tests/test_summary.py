import json
import unittest
from unittest.mock import patch

import app


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        runtime = {'lines': [{'text': '周四复查设备。'}, {'text': ''}],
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
