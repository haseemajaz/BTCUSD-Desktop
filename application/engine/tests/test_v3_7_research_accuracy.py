import unittest
from types import SimpleNamespace
from pathlib import Path

import pandas as pd

from backtest import BacktestTrade, analyze_results
from calibration import BinnedCalibrator
from event_backtester import (
    BacktestConfig,
    EventBacktester,
    block_bootstrap_equity,
    summarize,
)
from walk_forward import chronological_folds


def pattern(side="BUY", confidence=85, entry=100, stop=99, target=102):
    return SimpleNamespace(
        signal=side,
        confidence=confidence,
        entry=entry,
        stop_loss=stop,
        take_profit=target,
        name="research-test",
    )


def frame(rows, columns=("Open", "High", "Low", "Close")):
    return pd.DataFrame(
        rows,
        columns=list(columns),
        index=pd.date_range("2025-01-01", periods=len(rows), freq="15min", tz="UTC"),
    )


class V37ResearchAccuracyTests(unittest.TestCase):
    def test_legacy_analyzer_excludes_expired_from_edge_metrics(self):
        def trade(number, outcome, pnl):
            return BacktestTrade(
                id=number, strategy="x", ptype="CHART", direction="BUY",
                timeframe="M15", entry=100, stop_loss=99, take_profit=102,
                rr=2, confidence=80, bar_index=number, timestamp=str(number),
                outcome=outcome, pnl_r=pnl,
            )

        result = analyze_results([
            trade(1, "win", 2.0),
            trade(2, "loss", -1.0),
            trade(3, "expired", 20.0),
        ])
        self.assertEqual(result["total_records"], 3)
        self.assertEqual(result["total_trades"], 2)
        self.assertEqual(result["win_rate"], 50.0)
        self.assertEqual(result["total_r"], 1.0)
        self.assertEqual(result["expectancy"], 0.5)

    def test_preserved_levels_reject_stale_gap_geometry(self):
        df = frame([
            (100, 100.2, 99.8, 100),
            (100, 100.2, 99.8, 100),
            (103, 104, 102.5, 103.5),
        ])
        tester = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0, slippage=0, level_policy="preserve"
        ))
        trades = tester.run(df, lambda history: [pattern()])
        self.assertEqual(trades, [])
        self.assertEqual(
            tester.rejections["stale_or_invalid_next_open_geometry"], 1
        )

    def test_dynamic_spread_changes_cost_and_can_block_trade(self):
        df = frame([
            (100, 100.2, 99.8, 100, 0.1),
            (100, 100.2, 99.8, 100, 0.1),
            (100, 103, 99.5, 102, 1.2),
        ], ("Open", "High", "Low", "Close", "SpreadPx"))
        blocked = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0.2, spread_column="SpreadPx",
            max_spread=1.0, level_policy="reanchor",
        ))
        self.assertEqual(blocked.run(df, lambda history: [pattern()]), [])
        self.assertEqual(blocked.rejections["spread_above_limit"], 1)

        allowed = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0.2, spread_column="SpreadPx",
            max_spread=2.0, level_policy="reanchor",
        )).run(df, lambda history: [pattern()])[0]
        self.assertEqual(allowed.spread_entry, 1.2)
        self.assertGreater(allowed.estimated_cost_cash, 0)

    def test_summary_reports_uncertainty_costs_and_exit_reasons(self):
        df = frame([
            (100, 100.2, 99.8, 100),
            (100, 100.2, 99.8, 100),
            (100, 103, 99.5, 102),
        ])
        trade = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0.2, level_policy="reanchor"
        )).run(df, lambda history: [pattern()])[0]
        report = summarize([trade], bootstrap_samples=100)
        self.assertEqual(report["adequate_sample"], False)
        self.assertEqual(len(report["win_rate_95pct_interval"]), 2)
        self.assertEqual(len(report["expectancy_r_95pct_bootstrap"]), 2)
        self.assertIn("TARGET", report["exit_reasons"])
        self.assertGreater(report["estimated_cost_cash"], 0)

    def test_calibration_reports_support_and_proper_scores(self):
        calibrator = BinnedCalibrator(edges=(0, 80, 101)).fit([
            {"confidence": 85, "won": True},
            {"confidence": 90, "won": False},
        ])
        details = calibrator.predict_details(85)
        self.assertEqual(details["samples"], 2)
        report = calibrator.evaluate([
            {"confidence": 85, "won": True},
            {"confidence": 85, "won": False},
        ])
        self.assertEqual(report["samples"], 2)
        self.assertEqual(report["brier_score"], 0.25)
        self.assertEqual(report["expected_calibration_error"], 0.0)
        self.assertIn("log_loss", report)

    def test_walk_forward_fold_includes_embargo(self):
        folds = list(chronological_folds(
            130, train_bars=60, test_bars=20, step_bars=20, embargo_bars=10
        ))
        self.assertEqual(folds[0], (0, 60, 70, 90))
        self.assertEqual(folds[1], (20, 80, 90, 110))

    def test_invalid_fold_geometry_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "fold"):
            list(chronological_folds(100, 50, 10, step_bars=-1))
        with self.assertRaisesRegex(ValueError, "fold"):
            list(chronological_folds(100, 0, 10))

    def test_block_bootstrap_is_deterministic_and_reports_drawdown(self):
        df = frame([
            (100, 100.2, 99.8, 100),
            (100, 100.2, 99.8, 100),
            (100, 103, 99.5, 102),
        ])
        trade = EventBacktester(BacktestConfig(
            warmup_bars=2, spread=0, level_policy="reanchor"
        )).run(df, lambda history: [pattern()])[0]
        first = block_bootstrap_equity(
            [trade], n_trades=5, n_simulations=20, seed=7
        )
        second = block_bootstrap_equity(
            [trade], n_trades=5, n_simulations=20, seed=7
        )
        self.assertEqual(first, second)
        self.assertIn("max_drawdown_pct_p95", first)
        self.assertEqual(first["method"], "moving-block bootstrap of observed R sequence")

    def test_server_uses_event_engine_and_discloses_spread_proxy(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn("EventBacktester(cfg)", source)
        self.assertIn('"next_bar_entry": True', source)
        self.assertIn('"spread_model": "fresh worker bid/ask spread sampled once as a constant historical proxy"', source)

    def test_legacy_runner_uses_block_bootstrap_not_independent_outcomes(self):
        source = Path("backtest.py").read_text(encoding="utf-8")
        runner = source[source.index("def run_backtest("):]
        self.assertIn("block_bootstrap_equity(", runner)
        self.assertNotIn("mc = monte_carlo(", runner)


if __name__ == "__main__":
    unittest.main()