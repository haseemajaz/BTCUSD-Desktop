import json
import math
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

import database
from calibration import BinnedCalibrator
from event_backtester import BacktestConfig, EventBacktester, summarize
from risk_manager import RiskConfig, RiskManager


SPEC = {
    "trade_tick_size": 0.01,
    "trade_tick_value": 0.01,
    "trade_tick_value_loss": 0.01,
    "volume_min": 0.01,
    "volume_max": 100.0,
    "volume_step": 0.01,
}


def pattern(**changes):
    values = {
        "signal": "BUY", "_grade": "A", "entry": 100.0,
        "stop_loss": 99.0, "take_profit": 102.0, "rr": 2.0,
        "confidence": 85.0, "name": "audit-pattern",
    }
    values.update(changes)
    return SimpleNamespace(**values)


def frame(spreads=None):
    rows = [
        (100.0, 100.2, 99.8, 100.0),
        (100.0, 100.2, 99.8, 100.0),
        (100.0, 103.0, 99.5, 102.0),
    ]
    result = pd.DataFrame(
        rows, columns=["Open", "High", "Low", "Close"],
        index=pd.date_range("2025-01-01", periods=3, freq="15min", tz="UTC"),
    )
    if spreads is not None:
        result["SpreadPx"] = spreads
    return result


class V3911PersistenceResearchTests(unittest.TestCase):
    def test_calibration_rejects_out_of_domain_and_nonbinary_evaluation(self):
        calibrator = BinnedCalibrator(edges=(0, 80, 101))
        with self.assertRaisesRegex(ValueError, "row"):
            calibrator.fit([{"confidence": 102, "won": True}])
        calibrator.fit([{"confidence": 85, "won": True}])
        with self.assertRaisesRegex(ValueError, "inside fitted bins"):
            calibrator.predict(-1)
        with self.assertRaisesRegex(ValueError, "evaluation row"):
            calibrator.evaluate([{"confidence": 85, "won": "LOSS"}])

    def test_calibration_load_rejects_tampered_probability_and_counts(self):
        calibrator = BinnedCalibrator(edges=(0, 80, 101)).fit([
            {"confidence": 85, "won": True},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calibration.json"
            calibrator.save(path)
            payload = json.loads(path.read_text())
            payload["bins"][1]["probability"] = 0.999999
            path.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, "bin"):
                BinnedCalibrator.load(path)

    def test_configured_spread_history_cannot_silently_fall_back(self):
        config = BacktestConfig(
            warmup_bars=2, spread=0.2, spread_column="SpreadPx",
            level_policy="reanchor",
        )
        tester = EventBacktester(config)
        with self.assertRaisesRegex(ValueError, "spread column"):
            tester.run(frame(), lambda _: [pattern()])
        trades = tester.run(
            frame([0.1, 0.1, math.nan]), lambda _: [pattern()]
        )
        self.assertEqual(trades, [])
        self.assertEqual(tester.rejections["invalid_dynamic_spread"], 1)

    def test_summary_and_backtest_settings_reject_invalid_ranges(self):
        with self.assertRaisesRegex(ValueError, "configuration"):
            EventBacktester(BacktestConfig(
                warmup_bars=2, min_confidence=-1,
            )).run(frame(), lambda _: [])
        with self.assertRaisesRegex(ValueError, "positive integers"):
            summarize([], bootstrap_samples=0)

    def test_risk_manager_recomputes_rr_and_rejects_bad_atr_or_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RiskManager(
                RiskConfig(min_rr=2.0), Path(tmp) / "risk.json"
            )
            fabricated = pattern(take_profit=101.5, rr=99.0)
            plan = manager.build_plan(
                fabricated, symbol="BTCUSD", equity=10_000,
                spread=0.01, symbol_spec=SPEC,
            )
            self.assertFalse(plan.approved)
            self.assertIn("Raw R:R 1.50", plan.reason)

            bad_atr = pattern(setup_atr=math.nan)
            plan = manager.build_plan(
                bad_atr, symbol="BTCUSD", equity=10_000,
                spread=0.01, symbol_spec=SPEC,
            )
            self.assertFalse(plan.approved)
            self.assertIn("Setup ATR", plan.reason)

            plan = manager.build_plan(
                pattern(), symbol="BTCUSD", equity=10_000,
                spread=0.01, symbol_spec={"trade_tick_size": "bad"},
            )
            self.assertFalse(plan.approved)
            self.assertIn("malformed", plan.reason)

    def test_risk_manager_malformed_pattern_fails_closed_without_nan(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RiskManager(RiskConfig(), Path(tmp) / "risk.json")
            plan = manager.build_plan(
                SimpleNamespace(signal="BUY", _grade="A"),
                symbol="BTCUSD", equity=10_000, spread=1, symbol_spec=SPEC,
            )
            self.assertFalse(plan.approved)
            self.assertEqual(plan.entry, 0.0)
            self.assertNotIn("NaN", json.dumps(plan.to_dict(), allow_nan=False))

    def test_legacy_setup_resolution_is_atomic_and_tick_input_is_strict(self):
        original_path = database.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as tmp:
                database.DB_PATH = Path(tmp) / "scanner.db"
                database.init_db()
                setup_id = database.save_setup({
                    "name": "atomic", "direction": "BUY",
                    "timeframe": "M15", "entry": 100.0, "sl": 99.0,
                    "tp": 102.0, "rr": 2.0, "confidence": 80.0,
                })
                self.assertTrue(database.resolve_setup(
                    setup_id, "win", 102.0, 2.0
                ))
                self.assertFalse(database.resolve_setup(
                    setup_id, "loss", 99.0, -1.0
                ))
                with closing(database.get_conn()) as conn:
                    row = conn.execute(
                        "SELECT outcome,pnl_r FROM setups WHERE id=?", (setup_id,)
                    ).fetchone()
                self.assertEqual((row["outcome"], row["pnl_r"]), ("win", 2.0))
                with self.assertRaisesRegex(ValueError, "uncrossed"):
                    database.save_tick(100, bid=101, ask=100)
                with self.assertRaisesRegex(ValueError, "finite"):
                    database.save_tick(math.nan)
        finally:
            database.DB_PATH = original_path


if __name__ == "__main__":
    unittest.main()