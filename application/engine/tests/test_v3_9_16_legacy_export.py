import json
import math
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from analysis_export import (
    build_export_snapshot, export_latest_to_desktop,
)
from backtest import (
    BacktestTrade, Backtester, analyze_results, detect_regime, run_backtest,
)
from data_manager import normalize_ohlc


def frame(*, periods=250, freq="1h", scale=1.0):
    index = pd.date_range("2026-01-01", periods=periods, freq=freq, tz="UTC")
    close = (100 + np.linspace(0, 5, periods) + np.sin(np.arange(periods) / 6)) * scale
    width = 0.8 * scale
    return pd.DataFrame({
        "Open": close - 0.1 * scale,
        "High": close + width,
        "Low": close - width,
        "Close": close,
        "Volume": np.full(periods, 10.0),
    }, index=index)


def trade(outcome="win", pnl=2.0):
    return BacktestTrade(
        id=1, strategy="test", ptype="TEST", direction="BUY",
        timeframe="H1", entry=100, stop_loss=99, take_profit=102,
        rr=2, confidence=80, bar_index=1, timestamp="2026-01-01",
        outcome=outcome, exit_price=102, pnl_r=pnl,
    )


class V3916LegacyExportTests(unittest.TestCase):
    def test_regime_is_scale_normalized(self):
        small = detect_regime(frame(scale=1.0))
        large = detect_regime(frame(scale=1000.0))
        self.assertEqual(small["regime"], large["regime"])
        self.assertAlmostEqual(small["atr_pct"], large["atr_pct"], places=4)
        self.assertIn("atr_percentile", small)

    def test_regime_rejects_malformed_history(self):
        bad = frame()
        bad.iloc[-1, bad.columns.get_loc("Close")] = math.inf
        with self.assertRaisesRegex(ValueError, "quality"):
            detect_regime(bad)
        with self.assertRaisesRegex(ValueError, "constant timeframe"):
            detect_regime(frame().drop(frame().index[100]))

    def test_legacy_backtester_validates_configuration_and_threshold(self):
        with self.assertRaisesRegex(ValueError, "bar counts"):
            Backtester(True, 30)
        with self.assertRaisesRegex(ValueError, "bar counts"):
            Backtester(150, 0)
        tester = Backtester(50, 5)
        with self.assertRaisesRegex(ValueError, "min_confidence"):
            tester.run(frame(periods=80), "H1", math.nan)
        with self.assertRaisesRegex(ValueError, "Unsupported timeframe"):
            tester.run(frame(periods=80), "H2", 70)
        with self.assertRaisesRegex(ValueError, "at least 181"):
            run_backtest(bars=True)
        with self.assertRaisesRegex(ValueError, "out of range"):
            run_backtest(risk_pct=math.inf)

    def test_legacy_stop_gap_records_observed_bar_open(self):
        df = pd.DataFrame({
            "Open": [100.0, 95.0],
            "High": [100.5, 96.0],
            "Low": [99.5, 94.0],
            "Close": [100.0, 95.0],
        }, index=pd.date_range("2026-01-01", periods=2, freq="1h", tz="UTC"))
        result = trade(outcome="pending", pnl=0)
        result.entry = 100
        result.stop_loss = 99
        result.take_profit = 102
        Backtester(2, 2)._simulate(result, df, 0)
        self.assertEqual(result.outcome, "loss")
        self.assertEqual(result.exit_price, 95)
        self.assertEqual(result.pnl_r, -5)

    def test_legacy_analyzer_rejects_corrupted_results(self):
        corrupt = trade("expired", math.nan)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            analyze_results([corrupt])
        inconsistent = trade("loss", 1.0)
        with self.assertRaisesRegex(ValueError, "sign"):
            analyze_results([inconsistent])
        unresolved = trade("pending", 0)
        with self.assertRaisesRegex(ValueError, "unresolved"):
            analyze_results([unresolved])

    def test_ai_export_rejects_wrong_grid_and_nonfinite_prices(self):
        empty = SimpleNamespace(to_dict=lambda: {})
        kwargs = dict(
            symbol="BTCUSD", filtered={}, intelligence=empty, radar=empty,
            candle_matrix=empty, fib_fvg=empty,
        )
        with self.assertRaisesRegex(ValueError, "off-grid"):
            build_export_snapshot(df_map={"D1": frame(periods=10)}, **kwargs)
        bad = frame(periods=10)
        bad.iloc[-1, bad.columns.get_loc("High")] = math.nan
        with self.assertRaisesRegex(ValueError, "non-finite"):
            build_export_snapshot(df_map={"H1": bad}, **kwargs)

    def test_market_history_is_not_silently_reordered(self):
        reversed_frame = frame(periods=10).iloc[::-1]
        with self.assertRaisesRegex(ValueError, "chronological"):
            normalize_ohlc(reversed_frame)

    def test_signal_export_requires_aware_time_and_coherent_geometry(self):
        empty = SimpleNamespace(to_dict=lambda: {})
        signal = SimpleNamespace(
            name="bad", signal="BUY", confidence=80, entry=100,
            stop_loss=101, take_profit=102, rr=2, notes="",
            key_levels=[], timestamp=datetime(2026, 1, 1),
        )
        with self.assertRaisesRegex(ValueError, "geometry, score, or time"):
            build_export_snapshot(
                symbol="BTCUSD", df_map={"H1": frame(periods=10)},
                filtered={"H1": [signal]}, intelligence=empty, radar=empty,
                candle_matrix=empty, fib_fvg=empty,
            )

    def test_desktop_export_rejects_nonstandard_json(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.json"
            source.write_text('{"generated_utc": NaN}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "(?i)Non-standard JSON"):
                export_latest_to_desktop(source, Path(folder) / "Desktop")


if __name__ == "__main__":
    unittest.main()