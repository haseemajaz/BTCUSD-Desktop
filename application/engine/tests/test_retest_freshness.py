import unittest

from patterns import Direction, _is_current_retest


class RetestFreshnessTests(unittest.TestCase):
    def test_screenshot_style_old_level_is_not_current(self):
        self.assertFalse(
            _is_current_retest(98500.0, 100000.0, 500.0, Direction.BEARISH)
        )

    def test_nearby_bearish_retest_is_current(self):
        self.assertTrue(
            _is_current_retest(99950.0, 100000.0, 500.0, Direction.BEARISH)
        )


if __name__ == "__main__":
    unittest.main()