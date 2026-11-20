import unittest
import numpy as np
import pandas as pd

from playbook_strategies import (
    PLAYBOOKS, detect_donchian_breakout, detect_playbooks,
)


class PlaybookStrategyTests(unittest.TestCase):
    def breakout_frame(self):
        n = 60
        close = np.linspace(100, 102, n)
        open_ = close - 0.10
        high = close + 0.30
        low = close - 0.30
        volume = np.full(n, 100.0)
        open_[-1], close[-1], high[-1], low[-1], volume[-1] = 102, 108, 109, 101.5, 300
        return pd.DataFrame({
            "Open": open_, "High": high, "Low": low,
            "Close": close, "Volume": volume,
        }, index=pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC"))

    def test_all_five_named_playbooks_are_registered(self):
        self.assertEqual(set(PLAYBOOKS), {
            "trend_pullback", "donchian_breakout", "range_mean_reversion",
            "liquidity_sweep", "breakout_retest",
        })

    def test_donchian_emits_valid_geometry(self):
        results = detect_donchian_breakout(self.breakout_frame(), "M15")
        self.assertTrue(results)
        trade = results[0]
        self.assertEqual(trade.name, "PB:DONCHIAN_BREAKOUT_LONG")
        self.assertLess(trade.stop_loss, trade.entry)
        self.assertGreater(trade.take_profit, trade.entry)
        self.assertGreaterEqual(trade.rr, 2.0)

    def test_combined_playbooks_return_normal_patterns(self):
        results = detect_playbooks(self.breakout_frame(), "M15")
        self.assertTrue(any(x.name.startswith("PB:") for x in results))


if __name__ == "__main__":
    unittest.main()