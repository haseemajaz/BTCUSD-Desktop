import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from demo_report import build_report
from audit_log import AuditLogger
from drift_monitor import DriftMonitor
from event_backtester import (
    BacktestConfig, EventBacktester, block_bootstrap_equity,
)
from fib_fvg_tracker import update_zone_tracker
from health_monitor import HealthMonitor
from walk_forward import chronological_folds, run_walk_forward


def frame():
    return pd.DataFrame({
        "Open": [100.0, 100.0, 100.0],
        "High": [101.0, 101.0, 101.0],
        "Low": [99.0, 99.0, 99.0],
        "Close": [100.0, 100.0, 100.0],
    }, index=pd.date_range(
        "2025-01-01", periods=3, freq="15min", tz="UTC"
    ))


class V3915ResearchReportTests(unittest.TestCase):
    def test_event_boolean_settings_and_naive_boundary_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "configuration"):
            EventBacktester(BacktestConfig(
                warmup_bars=2, allow_overlap="yes",
            )).run(frame(), lambda _: [])
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                frame(), lambda _: [],
                signal_start_time=datetime(2025, 1, 1),
            )

    def test_bootstrap_rejects_nonfinite_rows_and_boolean_counts(self):
        with self.assertRaisesRegex(ValueError, "configuration"):
            block_bootstrap_equity(
                [SimpleNamespace(pnl_r=1.0)], n_trades=True
            )
        with self.assertRaisesRegex(ValueError, "finite"):
            block_bootstrap_equity([
                SimpleNamespace(pnl_r=1.0),
                SimpleNamespace(pnl_r=math.nan),
            ])

    def test_walk_forward_rejects_boolean_geometry_and_bad_thresholds(self):
        with self.assertRaisesRegex(ValueError, "fold"):
            list(chronological_folds(True, 10, 5))
        with self.assertRaisesRegex(ValueError, "walk-forward"):
            run_walk_forward(
                frame(), lambda _: [], BacktestConfig(warmup_bars=2),
                confidence_candidates=(101,),
                train_bars=2, test_bars=1,
            )

    def test_demo_report_rejects_nonfinite_and_duplicate_outcomes(self):
        event = {
            "event_type": "signal_decision", "event_hash": "abc",
            "side": "BUY", "grade": "A",
            "trade_plan": {"approved": True},
            "filter_context": {"regime": {"name": "TRENDING_UP"}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            outcomes = Path(tmp) / "outcomes.csv"
            payload = {key: value for key, value in event.items() if key not in {"event_type", "event_hash"}}
            key = AuditLogger(audit).write("signal_decision", payload)
            outcomes.write_text(f"event_hash,pnl_r\n{key},nan\n")
            with self.assertRaisesRegex(ValueError, "finite"):
                build_report(audit, outcomes)
            outcomes.write_text(f"event_hash,pnl_r\n{key},1\n{key},-1\n")
            with self.assertRaisesRegex(ValueError, "unique"):
                build_report(audit, outcomes)

    def test_demo_report_includes_finite_zero_outcome(self):
        event = {
            "event_type": "signal_decision", "event_hash": "flat",
            "side": "SELL", "grade": "B",
            "trade_plan": {"approved": True},
            "filter_context": {"regime": {"name": "RANGING"}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.jsonl"
            outcomes = Path(tmp) / "outcomes.csv"
            payload = {key: value for key, value in event.items() if key not in {"event_type", "event_hash"}}
            key = AuditLogger(audit).write("signal_decision", payload)
            outcomes.write_text(f"event_hash,pnl_r\n{key},0\n")
            report = build_report(audit, outcomes)
            self.assertEqual(report["completed_outcomes"], 1)
            self.assertEqual(report["overall"]["total_r"], 0.0)

    def test_zone_tracker_validates_time_expiry_and_geometry(self):
        packet = {
            "timeframes": {
                "M15": {"fair_value_gaps": [
                    {"type": "BULLISH", "low": math.nan, "high": 102}
                ]}
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            events = Path(tmp) / "events.json"
            with self.assertRaisesRegex(ValueError, "expiry"):
                update_zone_tracker(
                    packet, state, events, expire_after_cycles=0
                )
            with self.assertRaisesRegex(ValueError, "timezone-aware"):
                update_zone_tracker(
                    packet, state, events,
                    now=datetime(2025, 1, 1),
                )
            result = update_zone_tracker(
                packet, state, events,
                now=datetime(2025, 1, 1, tzinfo=timezone.utc),
            )
            self.assertEqual(result["state"]["active_count"], 0)
            json.loads(state.read_text(), parse_constant=lambda x: (
                _ for _ in ()
            ).throw(ValueError(x)))

    def test_health_and_drift_metadata_fail_closed(self):
        health = HealthMonitor()
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            health.tick("now")
        with self.assertRaisesRegex(ValueError, "metadata"):
            health.candle("", None)
        drift = DriftMonitor(
            SimpleNamespace(), min_trades=True
        ).evaluate("pattern")
        self.assertTrue(drift.quarantined)
        drift = DriftMonitor(SimpleNamespace()).evaluate("")
        self.assertTrue(drift.quarantined)
        self.assertIn("pattern name", drift.reason)


if __name__ == "__main__":
    unittest.main()