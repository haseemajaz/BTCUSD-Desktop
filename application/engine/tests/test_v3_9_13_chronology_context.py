import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from bitcoin_native import BitcoinContextFeed
from alerts import AlertDeduplicator
from candle_logic import candle_features, evaluate_candle_logics
from candle_matrix import CandleMatrix, analyze_timeframe, candle_gate
from event_backtester import BacktestConfig, EventBacktester
from market_intelligence import _clamp, _timeframe_metrics, build_intelligence
from mtf_engine import MTFDecisionFunction
from options_context import OptionsContextFeed
from portfolio_risk import PortfolioRiskConfig, PortfolioRiskGuard


def frame(rows=60, *, tz="UTC"):
    index = pd.date_range(
        "2025-01-01", periods=rows, freq="15min", tz=tz
    )
    return pd.DataFrame({
        "Open": [100.0] * rows,
        "High": [102.0] * rows,
        "Low": [99.0] * rows,
        "Close": [101.0] * rows,
        "Volume": [10.0] * rows,
    }, index=index)


class V3913ChronologyContextTests(unittest.TestCase):
    def test_alert_dedup_uses_validated_monotonic_cooldown(self):
        with self.assertRaisesRegex(ValueError, "cooldown"):
            AlertDeduplicator(0)
        with self.assertRaisesRegex(ValueError, "cooldown"):
            AlertDeduplicator(math.nan)
        pattern = SimpleNamespace(
            timeframe="M15", name="Trigger",
            direction=SimpleNamespace(value="BULLISH"),
        )
        dedup = AlertDeduplicator(15)
        self.assertTrue(dedup.should_alert(pattern))
        self.assertFalse(dedup.should_alert(pattern))

    def test_backtester_requires_timezone_aware_datetime_index(self):
        data = frame(4).tz_localize(None)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                data, lambda _: []
            )
        data = frame(4).reset_index(drop=True)
        with self.assertRaisesRegex(ValueError, "DatetimeIndex"):
            EventBacktester(BacktestConfig(warmup_bars=2)).run(
                data, lambda _: []
            )

    def test_mtf_configuration_rejects_unknown_or_missing_base_scan(self):
        data = frame()
        with self.assertRaisesRegex(ValueError, "multi-timeframe"):
            MTFDecisionFunction(
                {"M15": data}, base_timeframe="M15",
                scan_timeframes=("H1",),
            )
        with self.assertRaisesRegex(ValueError, "multi-timeframe"):
            MTFDecisionFunction(
                {"M15": data}, scan_timeframes=("M15", "X1"),
            )

    def test_candle_geometry_is_validated_before_pattern_scoring(self):
        bad = {"Open": 100, "High": 99, "Low": 98, "Close": 101}
        with self.assertRaisesRegex(ValueError, "geometry"):
            candle_features(bad)
        data = frame(3)
        data.iloc[-1, data.columns.get_loc("High")] = math.nan
        self.assertEqual(evaluate_candle_logics(data), [])

    def test_candle_matrix_drops_bad_frames_and_invalid_gate_state(self):
        data = frame()
        data.iloc[-1, data.columns.get_loc("Low")] = 200
        self.assertIsNone(analyze_timeframe(data, "M15"))
        matrix = CandleMatrix(
            "now", ["M15"], ["M15"], 100, "NEUTRAL", 0, 0,
            False, {"M15": {"score": 0}}, [],
        )
        self.assertFalse(candle_gate(matrix, "WATCH", "M15")[0])
        invalid = CandleMatrix(
            "now", ["M15"], ["M15"], 100, "NEUTRAL", math.nan, 0,
            False, {"M15": {"score": 0}}, [],
        )
        self.assertFalse(candle_gate(invalid, "BUY", "M15")[0])

    def test_context_feeds_ignore_timezone_ambiguous_rows(self):
        now = datetime(2025, 1, 2, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            crypto = Path(tmp) / "crypto.csv"
            crypto.write_text(
                "time_utc,funding_rate_8h\n"
                "2025-01-01T23:00:00,0.1\n"
            )
            self.assertIsNone(
                BitcoinContextFeed(crypto, max_age_hours=6).latest(now)
            )
            options = Path(tmp) / "options.csv"
            options.write_text(
                "time_utc,atm_iv_30d_pct\n"
                "2025-01-01T23:00:00,80\n"
            )
            self.assertIsNone(
                OptionsContextFeed(options, max_age_hours=6).latest(now)
            )

    def test_context_feeds_require_datetime_evaluation_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "timezone-aware"):
                BitcoinContextFeed(Path(tmp) / "x.csv").latest("now")
            with self.assertRaisesRegex(ValueError, "timezone-aware"):
                OptionsContextFeed(Path(tmp) / "x.csv").latest("now")

    def test_portfolio_count_bools_and_bad_time_fail_closed(self):
        ledger = SimpleNamespace()
        guard = PortfolioRiskGuard(
            ledger, PortfolioRiskConfig(max_open_trades=True)
        )
        plan = SimpleNamespace(risk_pct=0.5, approved=True)
        decision = guard.evaluate(
            plan, datetime.now(timezone.utc)
        )
        self.assertFalse(decision.allowed)
        self.assertIn("configuration", decision.reason)
        decision = PortfolioRiskGuard(ledger).evaluate(plan, "now")
        self.assertFalse(decision.allowed)
        self.assertIn("timezone-aware", decision.reason)

    def test_intelligence_discards_bad_frames_and_nonfinite_scores(self):
        bad = frame(60)
        bad.iloc[-1, bad.columns.get_loc("Close")] = math.nan
        self.assertIsNone(_timeframe_metrics(bad))
        self.assertEqual(_clamp(math.nan, -100, 100), 0.0)
        pattern = SimpleNamespace(
            confidence=math.nan, signal="BUY",
            ptype=SimpleNamespace(value="SMC"),
        )
        packet = build_intelligence(
            tick={"bid": 100}, df_map={}, filtered={"M15": [pattern]},
            public_snapshot={"feeds": {}},
        )
        self.assertEqual(packet.pattern_score, 0.0)
        self.assertIn("mt5_timeframes", packet.missing_inputs)


if __name__ == "__main__":
    unittest.main()