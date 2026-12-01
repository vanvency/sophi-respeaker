import unittest
from pathlib import Path


class DashboardMetricTests(unittest.TestCase):
    def test_dashboard_displays_request_body_and_latency_fields(self):
        javascript = Path("static/console.js").read_text()
        for field in ("request_bytes", "latency_s", "tail_to_final_s", "tail_to_preview_s", "queue_wait_s"):
            self.assertIn(field, javascript)



if __name__ == "__main__":
    unittest.main()
