import unittest
import math
from datetime import datetime, timezone

from news_gate import NewsEvent, NewsGate


class NewsGateTests(unittest.TestCase):
    def setUp(self):
        self.event = NewsEvent(
            datetime(2025, 1, 1, 13, 30, tzinfo=timezone.utc),
            "USD", "HIGH", "CPI",
        )
        self.gate = NewsGate([self.event], minutes_before=30, minutes_after=20)

    def test_blocks_inside_window(self):
        decision = self.gate.evaluate(
            datetime(2025, 1, 1, 13, 10, tzinfo=timezone.utc)
        )
        self.assertTrue(decision.blocked)
        self.assertEqual(decision.minutes_to_event, 20)

    def test_allows_outside_window(self):
        decision = self.gate.evaluate(
            datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)
        )
        self.assertFalse(decision.blocked)

    def test_invalid_windows_and_naive_events_are_rejected(self):
        with self.assertRaises(ValueError):
            NewsGate([self.event], minutes_before=math.nan)
        naive = NewsEvent(
            datetime(2025, 1, 1, 13, 30), "USD", "HIGH", "CPI"
        )
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            NewsGate([naive])


if __name__ == "__main__":
    unittest.main()