import unittest
from array import array

from direction_processing import estimate_phase_direction


def synthetic_array(delays):
    signal = []
    value = 17
    for _ in range(480):
        value = (value * 1_103_515_245 + 12_345) & 0x7FFFFFFF
        signal.append(value - 1_073_741_824)
    frames = array("i")
    for index in range(len(signal)):
        frames.extend([0, 0] + [signal[max(0, index - delay)] for delay in delays])
    return frames.tobytes()


class PhaseDirectionTests(unittest.TestCase):
    def test_identical_channels_are_directionally_unknown(self):
        pcm = synthetic_array([0, 0, 0, 0, 0, 0])

        result = estimate_phase_direction(pcm)

        self.assertTrue(result["uncertain"])
        self.assertEqual(result["source"], "gcc_phat")

    def test_delayed_channels_produce_a_confident_sector(self):
        pcm = synthetic_array([0, 2, 4, 4, 2, 0])

        result = estimate_phase_direction(pcm)

        self.assertFalse(result["uncertain"])
        self.assertIn(result["label"], {"N", "NE", "SE", "S", "SW", "NW"})
        self.assertGreater(result["confidence"], 0.2)


if __name__ == "__main__":
    unittest.main()
