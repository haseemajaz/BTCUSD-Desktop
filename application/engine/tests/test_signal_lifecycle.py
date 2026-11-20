import unittest
import math
from datetime import datetime, timedelta, timezone

from signal_lifecycle import evaluate_signal


class SignalLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 9, 28, 20, 45, tzinfo=timezone.utc)

    def check(self, **overrides):
        values = dict(
            direction="BEARISH", entry=4116.0, stop_loss=4120.0,
            take_profit=4104.0, market_price=4115.5, timeframe="M1",
            signal_time=self.now - timedelta(minutes=1), as_of=self.now,
        )
        values.update(overrides)
        return evaluate_signal(**values)

    def test_current_sell_is_accepted(self):
        result = self.check()
        self.assertTrue(result["accepted"])
        self.assertEqual(result["status"], "NOW")

    def test_target_already_passed_is_hidden(self):
        result = self.check(market_price=4103.5)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "TARGET_PASSED")

    def test_stop_already_passed_is_hidden(self):
        result = self.check(market_price=4120.5)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "STOPPED")

    def test_old_signal_is_hidden(self):
        result = self.check(signal_time=self.now - timedelta(minutes=4))
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "EXPIRED")

    def test_late_entry_with_poor_remaining_rr_is_hidden(self):
        result = self.check(market_price=4106.5)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "TOO_LATE")

    def test_modest_retest_remains_visible(self):
        result = self.check(market_price=4117.0)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["status"], "RETEST")

    def test_future_mismatched_and_missing_timestamps_fail_closed(self):
        future = self.check(
            signal_time=self.now + timedelta(minutes=1)
        )
        self.assertFalse(future["accepted"])
        self.assertEqual(future["status"], "NOT_CLOSED")
        mismatch = self.check(as_of=self.now.replace(tzinfo=None))
        self.assertFalse(mismatch["accepted"])
        self.assertEqual(mismatch["status"], "INVALID")
        missing = self.check(signal_time=None)
        self.assertFalse(missing["accepted"])
        self.assertEqual(missing["status"], "INVALID")

    def test_invalid_timeframe_and_thresholds_fail_closed(self):
        self.assertEqual(
            self.check(timeframe="M2")["status"], "INVALID"
        )
        self.assertEqual(
            self.check(min_live_rr=math.nan)["status"], "INVALID"
        )


if __name__ == "__main__":
    unittest.main()