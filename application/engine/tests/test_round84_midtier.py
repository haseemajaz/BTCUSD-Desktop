"""Round 84 Bundle 3: mid-tier tranche — analysis_export + signal_filter.

Baseline (Round 83 extraction): analysis_export.py 84.7% (24 missed:
validation arms in _candles/_signal_rows/build_export_snapshot, one
validate arm, desktop_directory's env-driven candidates, the missing-
source error) and signal_filter.py 86.6% (45 missed: the
recalibrate_confidence wrapper, SignalDedup validation arms,
format_signal_report, compute_mtf_confluence's vote-bias arms,
SignalFilter.process control validation). Driven here with the
established Pattern factory shape and patched environments — the
desktop export's happy path writes only inside temp dirs.
"""
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
import pandas as pd

import analysis_export
from analysis_export import (
    _candles, _signal_rows, build_export_snapshot, desktop_directory,
    export_latest_to_desktop, validate_export_snapshot)
from patterns import Direction, Pattern, PatternType
from signal_filter import (
    SignalDedup, SignalFilter, compute_mtf_confluence, format_signal_report,
    recalibrate_confidence)

NOW = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)


def pat(confidence=80, direction=Direction.BULLISH, name="Engulfing probe"):
    return Pattern(name, PatternType.SMC, direction, confidence, "M15",
                   NOW, 100.0, 99.0, 102.0, "probe notes", setup_atr=1.0)


def frame(n=80):
    closes = 95000 + np.arange(n) * 10.0
    index = pd.date_range("2026-10-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame({
        "Open": closes - 5, "High": closes + 40, "Low": closes - 40,
        "Close": closes, "Volume": np.full(n, 1000.0)}, index=index)


class AnalysisExportTests(unittest.TestCase):
    def test_candles_limit_validation(self):
        for bad in (0, -1, True, 2.5):
            with self.assertRaises(ValueError):
                _candles(frame(), bad)

    def test_build_snapshot_validation_arms(self):
        good = {"symbol": "BTCUSD", "df_map": {"H1": frame()},
                "filtered": {}, "intelligence": {}, "radar": {},
                "candle_matrix": {}, "fib_fvg": {}}
        with self.assertRaises(ValueError):
            build_export_snapshot(**{**good, "symbol": "  "})
        with self.assertRaises(ValueError):
            build_export_snapshot(**{**good, "df_map": {}})
        with self.assertRaises(ValueError):
            build_export_snapshot(**{**good, "df_map": {"X9": frame()}})
        with self.assertRaises(ValueError):
            build_export_snapshot(**{**good, "df_map": {"H1": None}})
        snap = build_export_snapshot(**good)
        self.assertEqual(snap["symbol"], "BTCUSD")
        validate_export_snapshot(snap)  # must not raise

    def test_signal_rows_validation_arms(self):
        with self.assertRaises(ValueError):
            _signal_rows({"X9": [pat()]})
        bad = pat()
        bad.confidence = "not-a-number"
        with self.assertRaises(ValueError):
            _signal_rows({"M15": [bad]})
        incoherent = replace(pat(), stop_loss=105.0)  # stop > entry, BUY
        with self.assertRaises(ValueError):
            _signal_rows({"M15": [incoherent]})
        rows = _signal_rows({"M15": [pat()]})
        self.assertEqual(rows[0]["timeframe"], "M15")

    def test_validate_rejects_corrupt_candle_rows(self):
        snap = build_export_snapshot(
            symbol="BTCUSD", df_map={"H1": frame()}, filtered={},
            intelligence={}, radar={}, candle_matrix={}, fib_fvg={})
        corrupt = {**snap, "candles": {"H1": [
            {**snap["candles"]["H1"][0], "direction": "SIDEWAYS"}]}}
        with self.assertRaises(ValueError):
            validate_export_snapshot(corrupt)
        corrupt = {**snap, "candles": {"H1": [
            {**snap["candles"]["H1"][0], "volume": -5}]}}
        with self.assertRaises(ValueError):
            validate_export_snapshot(corrupt)

    def test_desktop_directory_env_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            profile = Path(td) / "profile"
            (profile / "Desktop").mkdir(parents=True)
            with patch.dict(os.environ,
                            {"USERPROFILE": str(profile), "OneDrive": ""}):
                self.assertEqual(desktop_directory(), profile / "Desktop")
            # No existing candidate anywhere: the first is created.
            empty = Path(td) / "empty"
            empty.mkdir()
            with patch.dict(os.environ,
                            {"USERPROFILE": str(empty / "u"),
                             "OneDrive": str(empty / "o")}), \
                 patch.object(Path, "home", return_value=empty / "h"):
                result = desktop_directory()
            self.assertEqual(result, empty / "u" / "Desktop")
            self.assertTrue(result.is_dir())

    def test_export_missing_source_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                export_latest_to_desktop(
                    source_path=str(Path(td) / "nope.json"),
                    output_directory=td)


class SignalFilterArmsTests(unittest.TestCase):
    def test_recalibrate_wrapper_returns_triple(self):
        bias = {"bias": "BULL", "strength": 6}
        regime = {"name": "TRENDING_UP", "atr": 100.0, "atr_ratio": 1.0,
                  "atr_pct": 0.1, "atr_percentile": 50.0, "adx": 30.0,
                  "sl_mult": 1.4, "tp_mult": 3.5, "dip": 40.0, "din": 20.0}
        score, grade, reason = recalibrate_confidence(
            pat(), bias, regime, True, "London Open")
        self.assertIsInstance(score, float)
        self.assertIn(grade, {"A", "B", "C", "D", "X"})
        self.assertIsInstance(reason, str)

    def test_format_signal_report(self):
        p = pat()
        p._grade = "A"
        text = format_signal_report(
            p, {"bias": "BULL", "strength": 7},
            {"name": "TRENDING_UP", "atr": 123.4}, True, "London Open")
        self.assertIn("Grade A", text)
        self.assertIn("London Open", text)
        text = format_signal_report(
            p, {"bias": "BEAR", "strength": 3},
            {"name": "RANGING", "atr": 50.0}, False, "")
        self.assertIn("Outside KZ", text)

    def test_dedup_window_validation(self):
        for bad in (0, -5, True, 2.5):
            with self.assertRaises(ValueError):
                SignalDedup(bad)
        with self.assertRaises(ValueError):
            SignalDedup(10 ** 15)  # timedelta overflow, wrapped

    def test_dedup_rejects_bad_pattern_metadata(self):
        dedup = SignalDedup(15)
        bad = NS(direction=NS(value="SIDEWAYS"), timeframe="M15")
        with self.assertRaises(ValueError):
            dedup.is_duplicate(bad, NOW)

    def test_process_rejects_bad_controls(self):
        filt = SignalFilter()
        with self.assertRaises(ValueError):
            filt.process([], {})
        with self.assertRaises(ValueError):
            filt.process({}, {}, apply_dedup="yes")

    def test_mtf_confluence_vote_bias_arms(self):
        two_groups = {"M15": [pat(), pat(name="Volume probe")]}
        two_groups["M15"][1].ptype = PatternType.VOLUME
        result = compute_mtf_confluence(two_groups,
                                        {"bias": "NEUTRAL", "strength": 0})
        self.assertEqual(result["bias"], "BULLISH")
        mixed = {"M15": [pat(), pat(direction=Direction.BEARISH)]}
        result = compute_mtf_confluence(mixed,
                                        {"bias": "NEUTRAL", "strength": 0})
        self.assertEqual(result["bias"], "MIXED")


if __name__ == "__main__":
    unittest.main()
