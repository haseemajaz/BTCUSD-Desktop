import tempfile
import unittest
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import detectors
from audit_log import AuditLogger
from patterns import Direction, Pattern, PatternType, detect_probability_score
from risk_manager import RiskConfig, RiskManager
from signal_filter import (
    adjust_sl_tp,
    compute_mtf_confluence,
    compute_regime,
    in_killzone,
    recalibrate_confidence_detailed,
    SignalDedup,
    SignalFilter,
)


def price_frame(scale=1.0, periods=260, start="2025-01-01"):
    close = np.linspace(100, 130, periods) * scale
    index = pd.date_range(start, periods=periods, freq="15min", tz="UTC")
    return pd.DataFrame({
        "Open": close - 0.1 * scale,
        "High": close + 0.5 * scale,
        "Low": close - 0.5 * scale,
        "Close": close,
        "Volume": np.ones(periods),
    }, index=index)


def signal(ptype=PatternType.INDICATOR, confidence=80, side=Direction.BULLISH):
    item = Pattern(
        name=f"{ptype.value}-test", ptype=ptype, direction=side,
        confidence=confidence, timeframe="M15",
        timestamp=pd.Timestamp("2025-01-04T08:00:00Z").to_pydatetime(),
        entry=100, stop_loss=99, take_profit=102, setup_atr=1.0,
    )
    item._grade = "A"
    return item


class V38TradeLogicTests(unittest.TestCase):
    def test_regime_is_price_scale_invariant(self):
        base = compute_regime(price_frame(1.0))
        scaled = compute_regime(price_frame(100.0))
        self.assertEqual(base["name"], scaled["name"])
        self.assertAlmostEqual(base["atr_pct"], scaled["atr_pct"], places=8)
        self.assertAlmostEqual(
            base["atr_percentile"], scaled["atr_percentile"], places=8
        )

    def test_filter_preserves_detector_technical_levels(self):
        item = signal()
        self.assertEqual(
            adjust_sl_tp(item, {"atr": 500, "sl_mult": 2.2, "tp_mult": 4}),
            (99.0, 102.0),
        )

    def test_correlated_htf_and_regime_are_not_double_rewarded(self):
        score, grade, reason, components = recalibrate_confidence_detailed(
            signal(confidence=80),
            {"bias": "BULL", "strength": 7},
            {"name": "TRENDING_UP"},
            False,
            "",
        )
        self.assertEqual(reason, "")
        self.assertGreater(components["htf"], 0)
        self.assertEqual(components["regime"], 0)
        self.assertEqual(
            components["raw_rr"], 2.0,
            "R:R must be disclosed rather than counted as win evidence",
        )

    def test_non_finite_scores_and_invalid_filter_settings_fail_closed(self):
        bad = signal(confidence=math.nan)
        score, grade, reason, _ = recalibrate_confidence_detailed(
            bad, {"bias": "NEUTRAL", "strength": 0},
            {"name": "NEUTRAL"}, False, "",
        )
        self.assertEqual((score, grade), (0.0, "X"))
        self.assertIn("BLOCKED", reason)
        with self.assertRaises(ValueError):
            SignalFilter(min_confidence=math.nan)
        with self.assertRaises(ValueError):
            SignalFilter(max_per_tf_per_side=0)

    def test_killzone_normalizes_to_utc_and_dedup_uses_configured_window(self):
        pkt = timezone(timedelta(hours=5))
        active, name = in_killzone(
            datetime(2026, 1, 1, 12, 30, tzinfo=pkt)
        )
        self.assertTrue(active)
        self.assertEqual(name, "London Open")
        with self.assertRaises(ValueError):
            in_killzone(datetime(2026, 1, 1, 7, 30))
        dedup = SignalDedup(window_minutes=5)
        item = signal()
        first = datetime(2026, 1, 1, 7, 1, tzinfo=timezone.utc)
        dedup.register(item, first)
        self.assertTrue(dedup.is_duplicate(item, first + timedelta(minutes=3)))
        self.assertFalse(dedup.is_duplicate(item, first + timedelta(minutes=5)))

    def test_mtf_confluence_counts_independent_groups(self):
        results = {
            "M15": [
                signal(PatternType.INDICATOR, 90),
                signal(PatternType.INDICATOR, 88),
                signal(PatternType.BILLWILLIAMS, 86),
                signal(PatternType.SMC, 82),
            ]
        }
        report = compute_mtf_confluence(
            results, {"bias": "NEUTRAL", "strength": 0}
        )
        self.assertEqual(report["agreeing_groups"], 2)
        self.assertEqual(set(report["independent_groups"]["BUY"]), {
            "MOMENTUM", "STRUCTURE",
        })

    def test_derived_context_is_disabled_by_default(self):
        base = signal()
        derived = signal(PatternType.PROBABILITY)
        with patch.object(
            detectors, "BASE_DETECTORS", {"one": lambda df, tf: [base]}
        ), patch.object(
            detectors, "detect_probability_score", return_value=[derived]
        ):
            normal = detectors.run_detectors(price_frame(), "M15")
            explicit = detectors.run_detectors(
                price_frame(), "M15", include_derived=True
            )
        self.assertEqual(normal, [base])
        self.assertEqual(explicit, [base, derived])

    def test_derived_context_uses_bar_timestamp_not_wall_clock(self):
        df = price_frame(periods=30, start="2025-01-03T23:45:00Z")
        # Last bar is Saturday 07:00 UTC, inside the configured London window.
        rows = detect_probability_score(
            df, "M15",
            [signal(confidence=90), signal(PatternType.SMC, 90),
             signal(PatternType.CANDLE, 90)],
        )
        self.assertTrue(rows)
        self.assertIn("In Killzone", rows[0].notes)

    def test_risk_plan_uses_cost_adjusted_geometry_and_atr_guard(self):
        spec = {
            "trade_tick_size": 0.01, "trade_tick_value": 0.01,
            "trade_tick_value_loss": 0.01, "volume_min": 0.01,
            "volume_max": 100.0, "volume_step": 0.01,
        }
        with tempfile.TemporaryDirectory() as folder:
            manager = RiskManager(
                RiskConfig(risk_pct=0.5),
                Path(folder) / "risk.json",
            )
            approved = manager.build_plan(
                signal(), symbol="BTCUSD", equity=10_000,
                spread=0.05, symbol_spec=spec,
            )
            too_tight = signal()
            too_tight.stop_loss = 99.9
            too_tight.take_profit = 100.3
            blocked = manager.build_plan(
                too_tight, symbol="BTCUSD", equity=10_000,
                spread=0.01, symbol_spec=spec,
            )
        self.assertTrue(approved.approved)
        self.assertLess(approved.cost_adjusted_rr, approved.raw_rr)
        self.assertAlmostEqual(approved.stop_atr, 1.0)
        self.assertFalse(blocked.approved)
        self.assertIn("ATR", blocked.reason)

    def test_audit_log_names_ranking_score_and_components(self):
        item = signal()
        item._score_semantics = "ranking_score_not_probability"
        item._score_components = {"htf": 4, "regime": 0}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.jsonl"
            AuditLogger(path).signal(
                item, data_timestamp=item.timestamp,
                filter_context={}, trade_plan={},
            )
            row = __import__("json").loads(path.read_text(encoding="utf-8"))
        self.assertEqual(row["ranking_score"], 80)
        self.assertEqual(row["score_components"]["regime"], 0)
        self.assertNotIn("raw_or_calibrated_confidence", row)

    def test_web_scanner_applies_filter_and_publishes_semantics(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn("filtered_scan_results", source)
        self.assertIn('"ranking_score_not_probability"', source)
        self.assertIn('"independent_group_confluence": True', source)


if __name__ == "__main__":
    unittest.main()