import unittest
import math
from types import SimpleNamespace
import pandas as pd

from event_backtester import (
    BacktestConfig, EventBacktester, EventTrade, block_bootstrap_equity,
    summarize,
)


def pat(side="BUY", confidence=80):
    return SimpleNamespace(
        signal=side,
        confidence=confidence,
        entry=100.0,
        stop_loss=99.0 if side == "BUY" else 101.0,
        take_profit=102.0 if side == "BUY" else 98.0,
        name="unit-pattern",
    )


class EventBacktesterTests(unittest.TestCase):
    def frame(self, rows):
        return pd.DataFrame(
            rows,
            columns=["Open", "High", "Low", "Close"],
            index=pd.date_range("2025-01-01", periods=len(rows), freq="15min", tz="UTC"),
        )

    def test_signal_close_enters_next_bar_open(self):
        df = self.frame([
            (100, 100.5, 99.5, 100),
            (100, 100.5, 99.5, 100),
            (101, 103.5, 100.5, 103),
            (103, 103, 102, 102.5),
        ])
        cfg = BacktestConfig(
            warmup_bars=2, spread=0.2, slippage=0.1,
            max_hold_bars=2, level_policy="reanchor",
        )
        trades = EventBacktester(cfg).run(df, lambda history: [pat()])
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].signal_time, df.index[1])
        self.assertEqual(trades[0].entry_time, df.index[2])
        self.assertEqual(trades[0].entry, 101.2)
        self.assertEqual(trades[0].exit_reason, "TARGET")

    def test_same_bar_stop_and_target_uses_stop(self):
        df = self.frame([
            (100, 100.5, 99.5, 100),
            (100, 100.5, 99.5, 100),
            (101, 103.5, 99.5, 101),
        ])
        cfg = BacktestConfig(
            warmup_bars=2, spread=0, slippage=0,
            max_hold_bars=1, conservative_same_bar=True,
            level_policy="reanchor",
        )
        trade = EventBacktester(cfg).run(df, lambda history: [pat()])[0]
        self.assertEqual(trade.exit_reason, "STOP_SAME_BAR")
        self.assertLess(trade.pnl_r, 0)

    def test_costs_reduce_result(self):
        df = self.frame([
            (100, 100.5, 99.5, 100),
            (100, 100.5, 99.5, 100),
            (101, 103.5, 100.5, 103),
        ])
        free = BacktestConfig(
            warmup_bars=2, spread=0, slippage=0, level_policy="reanchor"
        )
        costly = BacktestConfig(
            warmup_bars=2, spread=0.4, slippage=0.1, level_policy="reanchor"
        )
        a = EventBacktester(free).run(df, lambda history: [pat()])[0]
        b = EventBacktester(costly).run(df, lambda history: [pat()])[0]
        self.assertLess(b.pnl_r, a.pnl_r)

    def test_rejects_non_finite_ohlc_and_invalid_geometry(self):
        non_finite = self.frame([
            (100, 101, 99, 100),
            (100, math.inf, 99, 100),
        ])
        with self.assertRaisesRegex(ValueError, "non-finite"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                non_finite, lambda history: []
            )
        invalid = self.frame([
            (100, 99, 98, 100),
            (100, 101, 99, 100),
        ])
        with self.assertRaisesRegex(ValueError, "geometry"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                invalid, lambda history: []
            )

    def test_invalid_backtest_config_and_scores_fail_closed(self):
        df = self.frame([
            (100, 101, 99, 100),
            (100, 101, 99, 100),
            (100, 103, 99, 102),
        ])
        with self.assertRaisesRegex(ValueError, "configuration"):
            EventBacktester(BacktestConfig(
                warmup_bars=2, slippage=math.nan
            )).run(df, lambda history: [pat()])
        tester = EventBacktester(BacktestConfig(warmup_bars=2))
        self.assertEqual(
            tester.run(df, lambda history: [pat(confidence=math.nan)]), []
        )
        self.assertEqual(tester.rejections["invalid_confidence"], 1)

    def test_invalid_bootstrap_parameters_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "configuration"):
            block_bootstrap_equity([], n_simulations=0)
        with self.assertRaisesRegex(ValueError, "configuration"):
            block_bootstrap_equity([], risk_pct=math.nan)

    def test_summary_rejects_non_finite_results_and_probabilities(self):
        df = self.frame([
            (100, 101, 99, 100),
            (100, 101, 99, 100),
            (100, 103, 99, 102),
        ])
        trade = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0, slippage=0, level_policy="reanchor"
        )).run(df, lambda history: [pat()])[0]
        valid_r = trade.pnl_r
        trade.pnl_r = math.nan
        with self.assertRaisesRegex(ValueError, "non-finite"):
            summarize([trade])
        trade.pnl_r = valid_r
        trade.calibrated_probability = math.nan
        with self.assertRaisesRegex(ValueError, "bounded"):
            summarize([trade])

    def test_bid_bar_sell_target_uses_ask_surface(self):
        df = self.frame([
            (100, 100.2, 99.8, 100),
            (100, 100.2, 99.8, 100),
            # Bid low crosses 98, but ask low with 0.4 spread does not.
            (100, 100.4, 97.8, 98.2),
        ])
        sell = pat("SELL")
        sell.take_profit = 98.0
        trade = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0.4, slippage=0,
            max_hold_bars=1, level_policy="preserve",
            bar_price_basis="bid",
        )).run(df, lambda history: [sell])[0]
        self.assertEqual(trade.exit_reason, "TIME")
        self.assertEqual(trade.exit_price, 98.6)


if __name__ == "__main__":
    unittest.main()