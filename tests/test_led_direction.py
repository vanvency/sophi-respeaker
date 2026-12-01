import unittest

from respeaker_io import direction_colors


class LedDirectionTests(unittest.TestCase):
    def test_uncertain_direction_uses_all_dim_red_leds(self):
        colors = direction_colors(0, uncertain=True)

        self.assertEqual(len(colors), 12)
        self.assertTrue(all(color == (5, 0, 0) for color in colors))

    def test_direction_brightness_varies_above_dim_red_base(self):
        quiet = direction_colors(330, uncertain=False, level=0.25)
        loud = direction_colors(330, uncertain=False, level=0.75)

        self.assertEqual(quiet[1:11], [(5, 0, 0)] * 10)
        self.assertEqual(quiet[0], quiet[11])
        self.assertGreater(quiet[0][0], 50)
        self.assertGreater(loud[0][0], quiet[0][0])
        self.assertEqual(direction_colors(330, False, 0)[11], (50, 0, 0))
        self.assertEqual(direction_colors(330, False, 1)[11], (150, 0, 0))


if __name__ == "__main__":
    unittest.main()
