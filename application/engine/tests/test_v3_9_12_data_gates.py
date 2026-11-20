import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from data_manager import (
    assert_usable, inspect_quality, load_snapshot, normalize_ohlc,
    write_snapshot,
)
from event_backtester import BacktestConfig, EventBacktester
from news_gate import NewsGate
from regime_router import RegimeRouter


def frame(index=None):
    if index is None:
        index = pd.date_range(
            "2025-01-01", periods=4, freq="15min", tz="UTC"
        )
    return pd.DataFrame({
        "Open": [100.0, 101.0, 102.0, 103.0],
        "High": [102.0, 103.0, 104.0, 105.0],
        "Low": [99.0, 100.0, 101.0, 102.0],
        "Close": [101.0, 102.0, 103.0, 104.0],
    }, index=index)


class V3912DataGateTests(unittest.TestCase):
    def test_nonfinite_and_off_grid_prices_fail_quality_gate(self):
        index = pd.DatetimeIndex([
            "2025-01-01T00:00:00Z", "2025-01-01T00:15:00Z",
            "2025-01-01T00:35:00Z", "2025-01-01T00:50:00Z",
        ])
        data = frame(index)
        data.loc[index[1], "Close"] = math.nan
        quality = inspect_quality(data, "M15")
        self.assertEqual(quality.nonfinite_prices, 1)
        self.assertEqual(quality.irregular_intervals, 1)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            assert_usable(quality)

    def test_normalized_column_collision_and_missing_timestamp_are_rejected(self):
        data = frame()
        data["open"] = data["Open"]
        with self.assertRaisesRegex(ValueError, "collide"):
            normalize_ohlc(data)
        data = frame()
        data.index = pd.DatetimeIndex([
            data.index[0], data.index[1], pd.NaT, data.index[3]
        ])
        with self.assertRaisesRegex(ValueError, "missing timestamps"):
            normalize_ohlc(data)

    def test_snapshot_write_is_fail_closed_and_manifest_is_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = frame()
            bad.iloc[1, bad.columns.get_loc("Close")] = -1
            with self.assertRaisesRegex(ValueError, "nonpositive"):
                write_snapshot(bad, "M15", tmp)
            self.assertFalse((Path(tmp) / "M15.csv").exists())

            write_snapshot(frame(), "M15", tmp)
            manifest_path = Path(tmp) / "M15.manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["file"] = "../outside.csv"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "manifest"):
                load_snapshot(tmp, "M15")

    def test_empty_snapshot_is_not_usable(self):
        empty = frame().iloc[:0]
        with self.assertRaisesRegex(ValueError, "no price rows"):
            assert_usable(inspect_quality(empty, "M15"))

    def test_event_backtester_rejects_nonpositive_ohlc(self):
        data = frame()
        data.iloc[0, data.columns.get_loc("Low")] = 0
        with self.assertRaisesRegex(ValueError, "non-positive"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                data, lambda _: []
            )

    def test_news_csv_rejects_timezone_ambiguous_events_and_bad_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "news.csv"
            path.write_text(
                "time_utc,currency,impact,title\n"
                "2025-01-01T13:30:00,USD,HIGH,CPI\n"
            )
            with self.assertRaisesRegex(ValueError, "timezone"):
                NewsGate.from_csv(path)
        with self.assertRaisesRegex(ValueError, "currencies"):
            NewsGate([], currencies="USD")
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            NewsGate([]).evaluate("2025-01-01")

    def test_regime_router_blocks_unknown_or_malformed_metadata(self):
        router = RegimeRouter()
        good = SimpleNamespace(
            ptype=SimpleNamespace(value="SMC"), name="Sweep", _grade="A"
        )
        self.assertFalse(router.evaluate(good, {"name": "UNKNOWN"}).allowed)
        malformed = SimpleNamespace(name="Sweep", _grade="A")
        self.assertFalse(
            router.evaluate(malformed, {"name": "NEUTRAL"}).allowed
        )
        unsupported = SimpleNamespace(
            ptype=SimpleNamespace(value="MAGIC"), name="Sweep", _grade="A"
        )
        self.assertFalse(
            router.evaluate(unsupported, {"name": "NEUTRAL"}).allowed
        )

    def test_research_cli_requires_usable_frames_and_atomic_output(self):
        source = Path("research_backtest.py").read_text(encoding="utf-8")
        self.assertIn("assert_usable(quality)", source)
        self.assertIn("atomic_json_write(out, result)", source)


if __name__ == "__main__":
    unittest.main()