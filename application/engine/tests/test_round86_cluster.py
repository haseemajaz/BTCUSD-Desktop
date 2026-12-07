"""Round 86 Bundle 3: the 87% cluster tranche.

bitcoin_native.py (87.0%), risk_manager.py (87.2%) and view_radar.py
(87.8%) were the last engine modules under 90. bitcoin_native's gap
was its untested mirror arms (weekly rejection, squeeze breakdown,
short-liquidation exhaustion, crowded shorts, CME gap below, ETF
outflow); risk_manager's was build_plan's config-validation and
broker-spec rejection matrix; view_radar's was its candidate-row and
matrix renderers plus main(). No production code changes.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import view_radar
from bitcoin_native import BitcoinContext, detect_bitcoin_native
from risk_manager import RiskConfig, RiskManager, format_trade_plan
from test_risk_manager import SPEC, pattern

from datetime import datetime, timezone


# ---------------------------------------------------------------------
# bitcoin_native mirror arms
# ---------------------------------------------------------------------

def btc_frame(trend=0.0, n=90):
    idx = pd.date_range("2026-09-28T00:00:00Z", periods=n, freq="15min")
    close = 100000 + np.arange(n) * trend
    return pd.DataFrame({"Open": close - 10, "High": close + 100,
                         "Low": close - 100, "Close": close,
                         "Volume": np.full(n, 1000.0)}, index=idx)


def names(df, ctx=None):
    return {p.name: p for p in detect_bitcoin_native(df, "M15", ctx)}


class BitcoinNativeMirrorTests(unittest.TestCase):
    def test_weekly_open_reclaim(self):
        df = btc_frame()
        df.iloc[-2, df.columns.get_loc("Close")] = 99950   # below wopen
        df.iloc[-1, df.columns.get_loc("Close")] = 100050  # reclaimed
        found = names(df)
        self.assertIn("BTC Weekly Open Reclaim", found)
        self.assertEqual(found["BTC Weekly Open Reclaim"].signal, "BUY")

    def test_weekly_open_rejection(self):
        df = btc_frame()
        df.iloc[-1, df.columns.get_loc("Close")] = 99950  # lost the open
        found = names(df)
        self.assertIn("BTC Weekly Open Rejection", found)
        self.assertEqual(found["BTC Weekly Open Rejection"].signal,
                         "SELL")

    def test_squeeze_expansion_breakdown(self):
        n = 150
        idx = pd.date_range("2026-09-28T00:00:00Z", periods=n,
                            freq="15min")
        close = 100000 + np.sin(np.arange(n) * 0.7) * 5
        close[-41:-1] = 100000.0  # a flat, compressed tail
        volume = np.full(n, 1000.0)
        volume[-1] = 2000.0
        df = pd.DataFrame({"Open": close, "High": close + 6,
                           "Low": close - 6, "Close": close,
                           "Volume": volume}, index=idx)
        df.iloc[-1, df.columns.get_loc("Close")] = 99800.0
        df.iloc[-1, df.columns.get_loc("Low")] = 99790.0
        found = names(df)
        self.assertIn("BTC Squeeze Expansion Breakdown", found)

    def test_short_liquidation_exhaustion(self):
        df = btc_frame()
        df.iloc[-1, df.columns.get_loc("Open")] = 100000
        df.iloc[-1, df.columns.get_loc("High")] = 103000
        df.iloc[-1, df.columns.get_loc("Low")] = 99900
        df.iloc[-1, df.columns.get_loc("Close")] = 99950
        df.iloc[-1, df.columns.get_loc("Volume")] = 12000
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             oi_change_pct_24h=-4,
                             short_liquidations_usd_1h=100_000_000,
                             long_liquidations_usd_1h=10_000_000)
        found = names(df, ctx)
        self.assertIn("BTC Short-Liquidation Exhaustion", found)
        self.assertEqual(found["BTC Short-Liquidation Exhaustion"].signal,
                         "SELL")

    def test_crowded_shorts_emit_bullish_reversal(self):
        df = btc_frame(-300.0)
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             funding_rate_8h=-0.0008,
                             oi_change_pct_24h=8.0, perp_basis_bps=-45)
        found = names(df, ctx)
        self.assertIn("BTC Crowded-Short Derivatives Reversal", found)
        self.assertEqual(
            found["BTC Crowded-Short Derivatives Reversal"].signal, "BUY")

    def test_cme_gap_magnet_below(self):
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             cme_gap_low=99500, cme_gap_high=99600)
        found = names(btc_frame(), ctx)
        self.assertIn("BTC CME Gap Magnet Below", found)

    def test_cme_gap_magnet_above(self):
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             cme_gap_low=100400, cme_gap_high=100500)
        found = names(btc_frame(), ctx)
        self.assertIn("BTC CME Gap Magnet Above", found)

    def test_etf_outflow_confirmation(self):
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             etf_net_flow_usd_1d=-300_000_000)
        found = names(btc_frame(-100.0), ctx)
        self.assertIn("BTC ETF Outflow Trend Confirmation", found)

    def test_etf_inflow_confirmation(self):
        ctx = BitcoinContext(datetime.now(timezone.utc),
                             etf_net_flow_usd_1d=300_000_000)
        found = names(btc_frame(100.0), ctx)
        self.assertIn("BTC ETF Inflow Trend Confirmation", found)


# ---------------------------------------------------------------------
# risk_manager rejection matrix
# ---------------------------------------------------------------------

class RiskManagerMatrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "risk_state.json"

    def manager(self, **config):
        config.setdefault("risk_pct", 0.5)
        return RiskManager(RiskConfig(**config), self.state)

    def plan(self, rm, pat=None, **kwargs):
        kwargs.setdefault("symbol", "BTCUSD")
        kwargs.setdefault("equity", 10_000)
        kwargs.setdefault("spread", 25.0)
        kwargs.setdefault("symbol_spec", SPEC)
        return rm.build_plan(pat or pattern(), **kwargs)

    def assertRejected(self, plan, fragment):
        self.assertFalse(plan.approved, plan)
        self.assertIn(fragment, plan.reason)

    def test_config_validation_matrix(self):
        cases = [
            ({"risk_pct": 0}, "risk percentage"),
            ({"risk_pct": 11}, "risk percentage"),
            ({"risk_pct": float("nan")}, "must be finite"),
            ({"max_daily_loss_pct": 0}, "Daily loss limit"),
            ({"max_daily_loss_pct": float("inf")}, "must be finite"),
            ({"max_spread_price": -1}, "Spread limits"),
            ({"min_rr": 0}, "Minimum R:R"),
            ({"min_cost_adjusted_rr": 0}, "Minimum R:R"),
            ({"min_stop_atr": 5.0, "max_stop_atr": 4.0},
             "ATR stop limits"),
            ({"allowed_grades": ()}, "Allowed grades"),
            ({"allowed_grades": ("A", "Z")}, "Allowed grades"),
            ({"allowed_grades": "AB"}, "Allowed grades"),
            ({"slippage_buffer_price": -1}, "Slippage buffer"),
            ({"slippage_buffer_price": float("nan")}, "finite"),
        ]
        for config, fragment in cases:
            with self.subTest(config=config):
                self.assertRejected(self.plan(self.manager(**config)),
                                    fragment)

    def test_unreadable_state_refuses(self):
        self.state.write_text("{not json")
        rm = self.manager()
        self.assertRejected(self.plan(rm), "Risk state is unreadable")

    def test_daily_loss_breach(self):
        rm = self.manager()
        self.assertTrue(self.plan(rm).approved)
        breached = self.plan(rm, equity=9_000)
        self.assertRejected(breached, "Daily equity loss")

    def test_grade_and_direction_gates(self):
        rm = self.manager()
        self.assertRejected(self.plan(rm, pattern(grade="C")),
                            "below the allowed threshold")
        self.assertRejected(self.plan(rm, pattern(side="WATCH")),
                            "not directional")

    def test_spread_gates(self):
        rm = self.manager()
        self.assertRejected(self.plan(rm, spread=10_000),
                            "exceeds absolute maximum")
        tight = self.manager(max_spread_price=1e9, max_spread_bps=1.0)
        self.assertRejected(self.plan(tight, spread=25.0),
                            "bps exceeds maximum")

    def test_geometry_and_rr_gates(self):
        rm = self.manager()
        bad_sell = pattern(side="SELL", entry=100000, stop=99000,
                           target=102000)
        self.assertRejected(self.plan(rm, bad_sell),
                            "Invalid SELL geometry")
        low_rr = pattern(entry=100000, stop=99000, target=100500)
        self.assertRejected(self.plan(rm, low_rr), "Raw R:R")

    def test_cost_gates(self):
        wide = self.manager(max_spread_price=1e9, max_spread_bps=1e9)
        consumed = pattern(entry=100000, stop=99950, target=100200)
        self.assertRejected(self.plan(wide, consumed, spread=250.0),
                            "consume the entire planned reward")
        adjusted = self.manager(min_cost_adjusted_rr=1.95)
        self.assertRejected(self.plan(adjusted), "Cost-adjusted R:R")

    def test_setup_atr_arms(self):
        rm = self.manager()
        for value, fragment in [("wide", "Setup ATR"),
                                (0, "Setup ATR"),
                                (-3, "Setup ATR")]:
            pat = pattern()
            pat.setup_atr = value
            self.assertRejected(self.plan(rm, pat), fragment)
        pat = pattern()
        pat.setup_atr = 100000.0  # stop is 0.01 ATR: below the minimum
        self.assertRejected(self.plan(rm, pat), "below minimum")
        pat = pattern()
        pat.setup_atr = 100.0     # stop is 10 ATR: above the maximum
        self.assertRejected(self.plan(rm, pat), "exceeds maximum")

    def test_symbol_spec_arms(self):
        rm = self.manager()
        self.assertRejected(self.plan(rm, symbol_spec=None),
                            "specification unavailable")
        self.assertRejected(self.plan(rm, symbol_spec="nope"),
                            "specification is malformed")
        missing = {k: v for k, v in SPEC.items()
                   if k != "volume_step"}
        self.assertRejected(self.plan(rm, symbol_spec=missing),
                            "finite numbers required")
        negative = {**SPEC, "trade_tick_value": -1}
        self.assertRejected(self.plan(rm, symbol_spec=negative),
                            "tick values must be non-negative")
        inconsistent = {**SPEC, "volume_max": SPEC["volume_min"] / 2}
        self.assertRejected(self.plan(rm, symbol_spec=inconsistent),
                            "Inconsistent broker volume")

    def test_min_lot_exceeds_budget(self):
        rm = self.manager()
        self.assertRejected(self.plan(rm, equity=10),
                            "would exceed the")

    def test_format_trade_plan_both_states(self):
        rm = self.manager()
        approved = self.plan(rm)
        rendered = format_trade_plan(approved)
        self.assertIn("RISK PLAN:", rendered)
        self.assertIn("MANUAL/PAPER ONLY", rendered)
        blocked = self.plan(rm, pattern(grade="C"))
        self.assertTrue(format_trade_plan(blocked).startswith(
            "RISK GATE: BLOCKED"))


# ---------------------------------------------------------------------
# view_radar renderers
# ---------------------------------------------------------------------

class ViewRadarRenderTests(unittest.TestCase):
    def test_render_radar_with_candidate_rows(self):
        payload = {"candidates": [{
            "setup": "pullback", "timeframe": "M15", "direction": "BUY",
            "stage": "ARMED", "readiness": 82, "trigger": 100000.0,
            "invalidation": 99000.0, "target1": 102000.0,
            "target2": 104000.0, "estimated_window": "London",
            "candle_bias": "BULLISH", "blockers": ["news"],
            "reasons": ["trend aligned"]}]}
        out = view_radar.render_radar(payload)
        self.assertIn("Trigger 100,000.00", out)
        self.assertIn("BLOCKERS: news", out)

    def test_render_matrix_with_frames(self):
        matrix = {"consensus_bias": "BULLISH", "consensus_score": 42.0,
                  "coverage_pct": 100.0, "alignment_pct": 80.0,
                  "frames": {"M15": {
                      "bias": "BULLISH", "score": 30.0, "trend": "up",
                      "body_pct": 60, "upper_wick_pct": 10,
                      "lower_wick_pct": 30,
                      "matched_patterns": ["Engulfing"]}}}
        out = view_radar.render_matrix(matrix)
        self.assertIn("Candle consensus: BULLISH", out)
        self.assertIn("Engulfing", out)

    def test_main_returns_zero_or_one_from_saved_snapshots(self):
        with patch.object(view_radar, "show_saved",
                          side_effect=[None, {"x": 1}]):
            self.assertEqual(view_radar.main(), 1)
        with patch.object(view_radar, "show_saved",
                          return_value=None):
            self.assertEqual(view_radar.main(), 0)


if __name__ == "__main__":
    unittest.main()
