import unittest

from direction_processing import DirectionTracker


class DirectionTrackingTests(unittest.TestCase):
    def test_wraparound_and_brief_outlier_keep_led_sector(self):
        tracker = DirectionTracker()
        measure = lambda degree: tracker.update({'degree': degree, 'uncertain': False,
                                                'speech_active': True, 'confidence': .8})
        baseline = measure(358)['led_degree']
        for degree in (1, 2, 145, 359, 12, 2):
            self.assertEqual(measure(degree)['led_degree'], baseline)

    def test_sustained_change_switches_and_silence_releases(self):
        tracker = DirectionTracker()
        def measure(degree):
            return tracker.update({'degree': degree, 'uncertain': False,
                                   'speech_active': True, 'confidence': .8})
        baseline = measure(10)['led_degree']
        for degree in (120, 126):
            self.assertEqual(measure(degree)['led_degree'], baseline)
        self.assertNotEqual(measure(122)['led_degree'], baseline)
        self.assertTrue(tracker.update({'speech_active': False, 'uncertain': True})['uncertain'])
        self.assertEqual(measure(10)['led_degree'], baseline)
