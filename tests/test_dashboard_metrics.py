import unittest
from pathlib import Path


class DashboardMetricTests(unittest.TestCase):
    def test_dashboard_displays_request_body_and_latency_fields(self):
        html = Path("templates/index.html").read_text()

        self.assertIn('id="requestBytes"', html)
        self.assertIn("asr.last?.request_bytes", html)
        self.assertIn("asr.last?.latency_s", html)
        self.assertIn("speech_frames", html)


if __name__ == "__main__":
    unittest.main()
