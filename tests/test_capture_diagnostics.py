import unittest
from array import array

from capture_diagnostics import channel_metrics, xrun_info


class CaptureDiagnosticsTests(unittest.TestCase):
    def test_distinguishes_channels_and_24_bit_clipping_in_s32(self):
        pcm = array('i', [0, 0x7fffff00, 0, -0x80000000, 0, 0x40000000]).tobytes()
        silent, active = channel_metrics(pcm, 2)
        self.assertIsNone(silent['rms_dbfs'])
        self.assertEqual(active['peak_dbfs'], 0)
        self.assertEqual(active['clipped'], 2)

    def test_only_counts_alsa_overruns_with_optional_duration(self):
        self.assertEqual(xrun_info('overrun!!! (at least 12.500 ms long)'), (True, 12.5))
        self.assertEqual(xrun_info('overrun!!!'), (True, None))
        self.assertEqual(xrun_info('Recording raw data'), (False, None))
