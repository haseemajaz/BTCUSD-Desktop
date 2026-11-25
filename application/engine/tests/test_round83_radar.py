"""Round 83 Bundle 2: scan_trade_radar branch tranche.

Baseline (Round 82 extraction): trade_radar.py 69.6% — 120 of its 125
missed lines sat inside scan_trade_radar's setup families (helpers were
already covered). These tests drive each family with crafted frames and
packet dicts in the established test_trade_radar.py fixture style: a stub
candle matrix for precise score/bias control, SimpleNamespace packets for
fib / SMC / MA-RSI inputs. Candidate geometry must satisfy _candidate's
coherence rule (stop < trigger < target for BUY) or the candidate is
silently suppressed — packet numbers below are built relative to the
frame's last close for that reason.
"""
import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from trade_radar import scan_trade_radar


def frame(closes, freq="1h", wick=40):
    closes = np.asarray(closes, dtype=float)
    index = pd.date_range("2026-10-01", periods=len(closes), freq=freq, tz="UTC")
    return pd.DataFrame({
        "Open": closes - 5, "High": closes + wick, "Low": closes - wick,
        "Close": closes, "Volume": np.full(len(closes), 1000.0),
    }, index=index)


def pullback_frame(up=True):
    """Trend, then a retrace that lands price within 0.8 ATR of EMA20
    (probed: distance 0.14 with +-140 wicks, EMA order preserved)."""
    if up:
        rise = 95000 + np.arange(75) * 30.0
        tail = rise[-1] - np.arange(1, 16) * 14.0
    else:
        rise = 99000 - np.arange(75) * 30.0
        tail = rise[-1] + np.arange(1, 16) * 14.0
    return frame(np.concatenate([rise, tail]), wick=140)


def breakout_frame(up=True):
    """Trend ending flat at the extreme: price sits ~0.55 ATR from the
    prior 20-bar high/low, inside the breakout-watch distance."""
    if up:
        rise = 95000 + np.arange(75) * 30.0
        tail = np.full(6, rise[-1] - 15.0)
    else:
        rise = 99000 - np.arange(75) * 30.0
        tail = np.full(6, rise[-1] + 15.0)
    return frame(np.concatenate([rise, tail]), wick=140)


def up_frame(n=90):
    closes = 95000 + np.arange(n) * 45.0
    closes[-1] = closes[-2] - 30
    return frame(closes)


def down_frame(n=90):
    closes = 99000 - np.arange(n) * 45.0
    closes[-1] = closes[-2] + 30
    return frame(closes)


def matrix(score=0, bias="NEUTRAL", coverage=100.0, consensus=0.0,
           consensus_bias="NEUTRAL", tfs=("H1",)):
    return SimpleNamespace(
        coverage_pct=coverage, consensus_score=consensus,
        consensus_bias=consensus_bias, required_timeframes=list(tfs),
        frames={tf: {"score": score, "bias": bias} for tf in tfs})


def setups(radar):
    return [row["setup"] for row in radar.candidates]


def packet(payload):
    return SimpleNamespace(to_dict=lambda: payload)


class ValidationTests(unittest.TestCase):
    def test_max_candidates_must_be_bounded_int(self):
        for bad in (True, 0, 101, 2.5, "5"):
            with self.assertRaises(ValueError):
                scan_trade_radar({"H1": up_frame()}, matrix(),
                                 max_candidates=bad)

    def test_df_map_must_be_nonempty_dict(self):
        for bad in (None, {}, []):
            with self.assertRaises(ValueError):
                scan_trade_radar(bad, matrix())

    def test_unsupported_timeframe_rejected(self):
        with self.assertRaises(ValueError):
            scan_trade_radar({"X9": up_frame()}, matrix())

    def test_all_frames_none_leaves_nothing_usable(self):
        with self.assertRaises(ValueError):
            scan_trade_radar({"H1": None}, matrix())

    def test_invalid_matrix_metadata_rejected(self):
        frames = {"H1": up_frame()}
        for bad in (
            SimpleNamespace(coverage_pct="x", consensus_score=0,
                            consensus_bias="NEUTRAL", frames={},
                            required_timeframes=[]),
            matrix(coverage=float("nan")),
            matrix(consensus=500.0),
            matrix(consensus_bias="SIDEWAYS"),
            SimpleNamespace(coverage_pct=90, consensus_score=0,
                            consensus_bias="NEUTRAL", frames=[],
                            required_timeframes=[]),
        ):
            with self.assertRaises(ValueError):
                scan_trade_radar(frames, bad)


class BaseLoopTests(unittest.TestCase):
    def test_sell_pullback_and_breakdown_on_downtrend(self):
        radar = scan_trade_radar({"H1": pullback_frame(up=False)}, matrix())
        sell = [r for r in radar.candidates
                if r["setup"] == "EMA20 TREND PULLBACK"]
        self.assertTrue(sell)
        self.assertEqual(sell[0]["direction"], "SELL")
        radar = scan_trade_radar({"H1": breakout_frame(up=False)}, matrix())
        self.assertIn("20-BAR BREAKDOWN WATCH", setups(radar))

    def test_breakout_watch_and_consensus_blocker(self):
        radar = scan_trade_radar({"H1": breakout_frame()},
                                 matrix(consensus=-40.0))
        watch = [r for r in radar.candidates
                 if r["setup"] == "20-BAR BREAKOUT WATCH"]
        self.assertTrue(watch)
        self.assertIn("Higher-timeframe candle consensus is bearish",
                      watch[0]["blockers"])

    def test_coverage_and_intelligence_blockers_propagate(self):
        intel = SimpleNamespace(risk_state="HIGH")
        radar = scan_trade_radar({"H1": pullback_frame()},
                                 matrix(coverage=65.0), intelligence=intel)
        self.assertTrue(radar.candidates)
        blockers = radar.candidates[0]["blockers"]
        self.assertIn("Incomplete all-timeframe candle coverage", blockers)
        self.assertIn("Intelligence risk state is HIGH", blockers)

    def test_opposing_candle_bias_blocks_pullback(self):
        radar = scan_trade_radar({"H1": pullback_frame()},
                                 matrix(bias="BEARISH"))
        pull = [r for r in radar.candidates
                if r["setup"] == "EMA20 TREND PULLBACK"][0]
        self.assertIn("H1 candle structure is bearish", pull["blockers"])

    def test_short_frame_is_skipped(self):
        radar = scan_trade_radar({"H1": up_frame(30)}, matrix())
        self.assertEqual(radar.candidates, [])

    def _squeeze_frame(self):
        # Decaying oscillation amplitude: the current 20-bar width lands
        # in the lowest quartile of its own last-160 history (probed
        # percentile ~21) while closes keep real variation.
        segs, base = [], 95000.0
        for amp in (300.0, 180.0, 90.0, 35.0, 10.0):
            seg = base + np.tile([amp, -amp], 26)
            segs.append(seg)
            base = seg[-1] + 400
        return frame(np.concatenate(segs))

    def test_volatility_squeeze_buy_and_sell(self):
        f = self._squeeze_frame()
        buy = scan_trade_radar({"H1": f}, matrix(score=20))
        self.assertIn("VOLATILITY SQUEEZE RADAR", setups(buy))
        sell = scan_trade_radar({"H1": f}, matrix(score=-20))
        squeeze = [r for r in sell.candidates
                   if r["setup"] == "VOLATILITY SQUEEZE RADAR"]
        self.assertTrue(squeeze)
        self.assertEqual(squeeze[0]["direction"], "SELL")
        neutral = scan_trade_radar({"H1": f}, matrix(score=0))
        self.assertNotIn("VOLATILITY SQUEEZE RADAR", setups(neutral))


def fib_row(price, **over):
    row = {
        "current_price": price, "atr": 500.0,
        "fibonacci": {"impulse_direction": "UP", "distance_to_ote": 5000.0,
                      "qualified_swing": False, "ote_low": price - 800,
                      "ote_high": price - 100, "swing_high": price + 4000,
                      "swing_low": price - 5000},
        "confluence_zones": [], "nearest_actionable_fvg": None,
        "stacked_fvgs": [], "fibonacci_ensemble": {"clusters": []},
        "delivery_chain": {}, "liquidity_pools": [], "fair_value_gaps": [],
        "nested_fvgs": [], "fibonacci_time_windows": {"windows": []},
    }
    row.update(over)
    return row


class FibFamilyTests(unittest.TestCase):
    def setUp(self):
        self.frames = {"H1": up_frame()}
        self.price = float(self.frames["H1"]["Close"].iloc[-1])

    def scan(self, row, **kw):
        fib = packet({"timeframes": {"H1": row}, "mtf_confluence_zones": []})
        return scan_trade_radar(self.frames, matrix(), fib_fvg=fib, **kw)

    def test_confluence_zone_near_and_far(self):
        p = self.price
        row = fib_row(p, confluence_zones=[
            {"low": p - 100, "high": p + 100, "direction": "BULLISH"}])
        self.assertIn("FIB + FVG CONFLUENCE", setups(self.scan(row)))
        far = fib_row(p, confluence_zones=[
            {"low": p + 9000, "high": p + 9500, "direction": "BEARISH"}])
        self.assertNotIn("FIB + FVG CONFLUENCE", setups(self.scan(far)))

    def test_inverse_fvg_fresh_and_old(self):
        p = self.price
        near = {"inverted": True, "distance_from_price": 100.0,
                "inversion_direction": "BULLISH", "type": "BULLISH",
                "low": p - 300, "high": p - 50, "quality_score": 80.0,
                "freshness": "FRESH"}
        radar = self.scan(fib_row(p, nearest_actionable_fvg=near))
        self.assertIn("INVERSE FVG RECLAIM", setups(radar))
        old = dict(near, freshness="OLD")
        radar = self.scan(fib_row(p, nearest_actionable_fvg=old))
        inv = [r for r in radar.candidates
               if r["setup"] == "INVERSE FVG RECLAIM"][0]
        self.assertIn("Inverse FVG is old", inv["blockers"])

    def test_stacked_fvg(self):
        p = self.price
        row = fib_row(p, stacked_fvgs=[
            {"low": p - 200, "high": p + 50, "direction": "BULLISH",
             "gap_count": 3, "score": 85.0}])
        self.assertIn("STACKED FVG CONTINUATION", setups(self.scan(row)))

    def test_delivery_chain_with_and_without_target_pool(self):
        p = self.price
        chain = {"latest_displacement": {"direction": "BULLISH",
                                         "quality_score": 80.0, "age_bars": 3},
                 "conflicts": ["HTF conflict"]}
        gaps = [{"status": "OPEN", "inverted": False, "type": "BULLISH",
                 "low": p - 300, "high": p - 100, "quality_score": 70.0}]
        pools = [{"state": "SWEPT_RECLAIMED", "side": "SELL_SIDE",
                  "price": p - 900},
                 {"state": "RESTING", "side": "BUY_SIDE", "price": p + 2500}]
        row = fib_row(p, delivery_chain=chain, fair_value_gaps=gaps,
                      liquidity_pools=pools)
        radar = self.scan(row)
        hit = [r for r in radar.candidates
               if r["setup"] == "LIQUIDITY SWEEP + DISPLACEMENT"]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["target1"], p + 2500)
        self.assertIn("HTF conflict", hit[0]["blockers"])
        no_pool = fib_row(p, delivery_chain=chain, fair_value_gaps=gaps,
                          liquidity_pools=pools[:1])
        self.assertIn("LIQUIDITY SWEEP + DISPLACEMENT",
                      setups(self.scan(no_pool)))
        no_gap = fib_row(p, delivery_chain=chain, fair_value_gaps=[],
                         liquidity_pools=pools)
        self.assertNotIn("LIQUIDITY SWEEP + DISPLACEMENT",
                         setups(self.scan(no_gap)))

    def test_nested_fvg_and_time_window(self):
        p = self.price
        row = fib_row(p, nested_fvgs=[
            {"outer_low": p - 250, "outer_high": p + 100,
             "inner_low": p - 100, "inner_high": p + 20,
             "direction": "BULLISH", "score": 80.0}])
        self.assertIn("NESTED FVG REACTION", setups(self.scan(row)))
        timed = fib_row(p, fibonacci_time_windows={"windows": [
            {"state": "ACTIVE_WINDOW", "ratio": 1.618}]})
        timed["fibonacci"] = dict(timed["fibonacci"], distance_to_ote=100.0)
        self.assertIn("FIBONACCI PRICE + TIME WINDOW",
                      setups(self.scan(timed)))

    def test_mtf_cluster_selection_and_skips(self):
        p = self.price
        frames = {"H1": up_frame(),
                  "M15": frame(95000 + np.arange(90) * 45.0, freq="15min")}
        zone = {"conflict": False, "direction": "BULLISH",
                "timeframes": ["M15", "H1"], "low": p - 150, "high": p + 80,
                "score": 88.0, "components": ["OTE", "FVG"]}
        fib = packet({"timeframes": {"H1": fib_row(p)},
                      "mtf_confluence_zones": [zone]})
        m = matrix(tfs=("H1", "M15"))
        radar = scan_trade_radar(frames, m, fib_fvg=fib)
        hits = [r for r in radar.candidates
                if r["setup"] == "MULTI-TIMEFRAME FIB/FVG CLUSTER"]
        self.assertTrue(hits)
        self.assertEqual(hits[0]["timeframe"], "H1")
        for skip in (dict(zone, conflict=True), dict(zone, direction="MIXED"),
                     dict(zone, low=p + 9000, high=p + 9500)):
            fib = packet({"timeframes": {"H1": fib_row(p)},
                          "mtf_confluence_zones": [skip]})
            radar = scan_trade_radar(frames, m, fib_fvg=fib)
            self.assertNotIn("MULTI-TIMEFRAME FIB/FVG CLUSTER",
                             setups(radar))


def smc_row(price, **over):
    row = {
        "current_price": price, "atr": 500.0,
        "structure": {"trend": "BULLISH",
                      "last_swing_high": {"price": price + 3000},
                      "last_swing_low": {"price": price - 2500}},
        "latest_structure_event": {"type": "BOS", "direction": "BULLISH",
                                   "broken_level": price - 500},
        "nearest_actionable_block": None,
        "price_action": {"direction": "BULLISH", "regime": "NORMAL",
                         "body_atr": 0.4, "rejection": "NONE",
                         "inside_bar": False, "nr7": False,
                         "inside_bar_run": 0, "trigger_high": price + 100,
                         "trigger_low": price - 100},
    }
    row.update(over)
    return row


class SmcFamilyTests(unittest.TestCase):
    def setUp(self):
        self.frames = {"H1": up_frame()}
        self.price = float(self.frames["H1"]["Close"].iloc[-1])

    def scan(self, row):
        smc = packet({"timeframes": {"H1": row}})
        return scan_trade_radar(self.frames, matrix(), smc_price_action=smc)

    def test_breaker_block_family_and_opposition_blocker(self):
        p = self.price
        block = {"type": "BREAKER_BLOCK", "direction": "BULLISH",
                 "body_low": p - 250, "body_high": p + 50,
                 "wick_low": p - 450, "wick_high": p + 100,
                 "distance_atr": 0.5, "quality_score": 80.0}
        radar = self.scan(smc_row(p, nearest_actionable_block=block))
        self.assertIn("BREAKER BLOCK RETEST", setups(radar))
        opposed = smc_row(p, nearest_actionable_block=block)
        opposed["price_action"] = dict(opposed["price_action"],
                                       direction="BEARISH")
        radar = self.scan(opposed)
        hit = [r for r in radar.candidates
               if r["setup"] == "BREAKER BLOCK RETEST"][0]
        self.assertIn("Latest price-action candle opposes the block",
                      hit["blockers"])

    def test_block_target_falls_back_when_swing_on_wrong_side(self):
        p = self.price
        block = {"type": "ORDER_BLOCK", "direction": "BULLISH",
                 "body_low": p - 250, "body_high": p + 50,
                 "wick_low": p - 450, "wick_high": p + 100,
                 "distance_atr": 0.5, "quality_score": 80.0}
        row = smc_row(p, nearest_actionable_block=block)
        row["structure"] = dict(row["structure"],
                                last_swing_high={"price": p - 1000})
        radar = self.scan(row)
        self.assertIn("BOS ORDER BLOCK RETEST", setups(radar))

    def test_compression_break_both_sides(self):
        p = self.price
        pa = {"direction": "BULLISH", "regime": "COMPRESSION",
              "body_atr": 0.4, "rejection": "NONE", "inside_bar": True,
              "nr7": True, "inside_bar_run": 2,
              "trigger_high": p + 100, "trigger_low": p - 100}
        radar = self.scan(smc_row(p, price_action=pa))
        self.assertIn("PRICE ACTION COMPRESSION BREAK", setups(radar))
        bear = smc_row(p, price_action=dict(pa, direction="BEARISH"))
        bear["structure"] = dict(bear["structure"], trend="BEARISH")
        radar = self.scan(bear)
        hit = [r for r in radar.candidates
               if r["setup"] == "PRICE ACTION COMPRESSION BREAK"][0]
        self.assertEqual(hit["direction"], "SELL")

    def test_structure_aligned_rejection(self):
        p = self.price
        pa = {"direction": "BULLISH", "regime": "NORMAL", "body_atr": 0.4,
              "rejection": "LOWER_WICK_REJECTION", "inside_bar": False,
              "nr7": False, "inside_bar_run": 0,
              "trigger_high": p + 100, "trigger_low": p - 100}
        radar = self.scan(smc_row(p, price_action=pa))
        self.assertIn("STRUCTURE-ALIGNED REJECTION", setups(radar))
        weak = smc_row(p, price_action=dict(pa, body_atr=0.05))
        self.assertNotIn("STRUCTURE-ALIGNED REJECTION",
                         setups(self.scan(weak)))


def ma_row(price, **over):
    row = {
        "current_price": price, "atr": 500.0, "bias": "BULLISH",
        "confluence_score": 80.0, "conflict": False,
        "moving_averages": {"state": "MIXED", "ema_21_distance_atr": 2.0,
                            "ema21_slope_atr_per_bar": 0.05,
                            "ribbon_width_atr": 0.8, "compression": False,
                            "values": {"ema_50": price - 200}},
        "rsi": {"rsi_14": 55.0, "regime": "BULL_RANGE", "alignment": "MIXED",
                "divergences": [], "centreline_event": None,
                "slope_per_bar": 0.5,
                "stochastic_rsi": {"k": 50.0, "d": 50.0, "zone": "MID",
                                   "cross_event": None}},
        "macd": {"latest_cross": None},
        "dmi_adx": {"adx_14": 20.0, "strength": "WEAK", "direction": "BULLISH"},
        "volatility_bands": {"squeeze_on": False, "squeeze_release": False,
                             "band_width_percentile": 40.0,
                             "atr_percentile": 50.0},
        "volume_weighted_averages": {"session_vwap_applicable": True,
                                     "session_vwap_event": None,
                                     "hma_state": "BULLISH",
                                     "session_vwap": price - 100,
                                     "session_vwap_distance_atr": 0.3},
    }
    row.update(over)
    return row


class MaRsiFamilyTests(unittest.TestCase):
    def setUp(self):
        self.frames = {"H1": up_frame()}
        self.price = float(self.frames["H1"]["Close"].iloc[-1])

    def scan(self, row):
        ma = packet({"timeframes": {"H1": row}})
        return scan_trade_radar(self.frames, matrix(), ma_rsi=ma)

    def test_ribbon_sell_with_rsi_and_conflict_blockers(self):
        p = self.price
        row = ma_row(p, conflict=True)
        row["moving_averages"] = dict(
            row["moving_averages"], state="BEARISH_STACK",
            ema_21_distance_atr=0.3, values={"ema_50": p + 200})
        row["rsi"] = dict(row["rsi"], rsi_14=20.0)
        radar = self.scan(row)
        hit = [r for r in radar.candidates if r["setup"] == "MA RIBBON PULLBACK"]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["direction"], "SELL")
        self.assertIn("RSI is extended below 25", hit[0]["blockers"])
        self.assertIn("Moving averages and RSI conflict", hit[0]["blockers"])

    def test_ma_compression_expansion(self):
        p = self.price
        row = ma_row(p)
        row["moving_averages"] = dict(row["moving_averages"],
                                      compression=True, ribbon_width_atr=0.2)
        row["rsi"] = dict(row["rsi"], alignment="BULLISH", rsi_14=62.0)
        self.assertIn("MA COMPRESSION EXPANSION", setups(self.scan(row)))

    def test_rsi_divergence_and_opposing_stack_blocker(self):
        p = self.price
        div = {"direction": "BULLISH", "type": "REGULAR", "age_bars": 5,
               "strength": 60.0, "price_left": p - 2000, "price_right": p - 500,
               "rsi_left": 30.0, "rsi_right": 42.0}
        row = ma_row(p)
        row["moving_averages"] = dict(row["moving_averages"],
                                      state="BEARISH_STACK")
        row["rsi"] = dict(row["rsi"], divergences=[div])
        radar = self.scan(row)
        hit = [r for r in radar.candidates if "DIVERGENCE" in r["setup"]]
        self.assertTrue(hit)
        self.assertIn("Divergence opposes the full EMA stack",
                      hit[0]["blockers"])
        stale = ma_row(p)
        stale["rsi"] = dict(stale["rsi"], divergences=[dict(div, age_bars=40)])
        self.assertFalse([r for r in self.scan(stale).candidates
                          if "DIVERGENCE" in r["setup"]])

    def test_centreline_shift_both_directions_and_slope_gate(self):
        p = self.price
        row = ma_row(p)
        row["rsi"] = dict(row["rsi"], centreline_event="BULLISH_50_RECLAIM")
        self.assertIn("RSI 50 MOMENTUM SHIFT", setups(self.scan(row)))
        row = ma_row(p)
        row["moving_averages"] = dict(row["moving_averages"],
                                      ema21_slope_atr_per_bar=-0.05)
        row["rsi"] = dict(row["rsi"], centreline_event="BEARISH_50_LOSS")
        self.assertIn("RSI 50 MOMENTUM SHIFT", setups(self.scan(row)))
        row = ma_row(p)
        row["moving_averages"] = dict(row["moving_averages"],
                                      ema21_slope_atr_per_bar=-0.05)
        row["rsi"] = dict(row["rsi"], centreline_event="BULLISH_50_RECLAIM")
        self.assertNotIn("RSI 50 MOMENTUM SHIFT", setups(self.scan(row)))

    def test_squeeze_watch_release_and_conflict(self):
        p = self.price
        row = ma_row(p, conflict=True)
        row["volatility_bands"] = {"squeeze_on": True,
                                   "squeeze_release": False,
                                   "band_width_percentile": 10.0,
                                   "atr_percentile": 20.0}
        radar = self.scan(row)
        hit = [r for r in radar.candidates if "SQUEEZE" in r["setup"]]
        self.assertTrue(hit)
        self.assertEqual(hit[0]["setup"], "BB/KC SQUEEZE WATCH")
        self.assertIn("Momentum indicators contain directional conflict",
                      hit[0]["blockers"])
        row = ma_row(p)
        row["volatility_bands"] = {"squeeze_on": False,
                                   "squeeze_release": True,
                                   "band_width_percentile": 10.0,
                                   "atr_percentile": 20.0}
        radar = self.scan(row)
        hit = [r for r in radar.candidates if "SQUEEZE" in r["setup"]]
        self.assertEqual(hit[0]["setup"], "BB/KC SQUEEZE RELEASE")

    def test_vwap_shift_and_stochastic_reentry(self):
        p = self.price
        row = ma_row(p)
        row["volume_weighted_averages"] = dict(
            row["volume_weighted_averages"],
            session_vwap_event="BULLISH_RECLAIM", hma_state="BULLISH")
        self.assertIn("SESSION VWAP MOMENTUM SHIFT", setups(self.scan(row)))
        row = ma_row(p)
        row["rsi"] = dict(row["rsi"], stochastic_rsi={
            "k": 25.0, "d": 15.0, "zone": "OVERSOLD",
            "cross_event": "BULLISH_CROSS"})
        self.assertIn("STOCHASTIC RSI RE-ENTRY", setups(self.scan(row)))


if __name__ == "__main__":
    unittest.main()
