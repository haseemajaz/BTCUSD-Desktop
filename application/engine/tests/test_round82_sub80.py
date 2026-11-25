"""Round 82 Bundle 2: close the sub-80 club.

The Round 82 audit measured alerts.py at 76% and
asian_studies.py at 73% - the last engine modules under 80.
The missed lines are the alert OUTPUT paths (beep /
desktop_notify / console formatting, which callers mock away
in the existing tests) and the firing arms of the four Asian
study detectors. This tranche calls the output functions
directly with the platform pieces stubbed, and crafts the
price geometry each study detector fires on.
"""
from __future__ import annotations

import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import alerts
import asian_studies
from asian_studies import (
    detect_asian_studies, detect_chanlun_zone_breakout,
    detect_heikin_ashi_transition, detect_ichimoku_breakout,
    detect_three_line_break,
)
from patterns import Direction, Pattern, PatternType


def make_pattern(direction=Direction.BULLISH, name="Test Signal"):
    return Pattern(
        name=name, ptype=PatternType.CHART, direction=direction,
        confidence=85, timeframe="H1",
        timestamp=pd.Timestamp("2026-01-05 08:00", tz="UTC").to_pydatetime(),
        entry=100.0, stop_loss=95.0, take_profit=115.0, notes="crafted")


def frame(closes, *, spread=0.4, opens=None, start="2026-01-05 00:00"):
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    if opens is None:
        opens = np.concatenate([[closes[0]], closes[:-1]]) if n else closes
    opens = np.asarray(opens, dtype=float)
    highs = np.maximum(opens, closes) + spread / 2
    lows = np.minimum(opens, closes) - spread / 2
    idx = pd.date_range(start, periods=n, freq="h", tz="UTC")
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes,
         "Volume": np.full(n, 100.0)}, index=idx)


def interp(points, total):
    xs = np.array([p[0] for p in points], dtype=float)
    ys = np.array([p[1] for p in points], dtype=float)
    return np.interp(np.arange(total), xs, ys)


# ── alerts.py output paths ───────────────────────────────────

class BeepTests(unittest.TestCase):
    def test_beep_buy_and_sell_with_winsound(self):
        calls = []
        fake = types.SimpleNamespace(
            Beep=lambda freq, ms: calls.append((freq, ms)))
        with patch.dict(sys.modules, {"winsound": fake}), \
                patch.object(alerts.time, "sleep", lambda s: None):
            alerts.beep(buy=True)
            alerts.beep(buy=False)
        self.assertEqual(calls, [(880, 300), (1100, 300),
                                 (440, 400), (330, 400)])

    def test_beep_falls_back_to_terminal_bell(self):
        buf = io.StringIO()
        with patch.dict(sys.modules, {"winsound": None}):
            with redirect_stdout(buf):
                alerts.beep(buy=True)
        self.assertIn("\a", buf.getvalue())


class DesktopNotifyTests(unittest.TestCase):
    def test_notify_via_toast(self):
        shown = []

        class FakeToast:
            def show_toast(self, title, message, duration=None,
                           threaded=None):
                shown.append((title, message, duration, threaded))

        fake_mod = types.SimpleNamespace(ToastNotifier=FakeToast)
        with patch.dict(sys.modules, {"win10toast": fake_mod}):
            alerts.desktop_notify("Title", "Body")
        self.assertEqual(shown, [("Title", "Body", 8, True)])

    def test_notify_failure_is_logged_not_raised(self):
        class BoomToast:
            def show_toast(self, *a, **k):
                raise RuntimeError("toast exploded")

        fake_mod = types.SimpleNamespace(ToastNotifier=BoomToast)
        with patch.dict(sys.modules, {"win10toast": fake_mod}):
            with self.assertLogs(alerts.signal_logger, "WARNING"):
                alerts.desktop_notify("Title", "Body")

    def test_notify_absent_dependency_is_silent(self):
        with patch.dict(sys.modules, {"win10toast": None}):
            alerts.desktop_notify("Title", "Body")  # must not raise


class ConsoleAndLogTests(unittest.TestCase):
    def test_color_per_direction(self):
        self.assertEqual(alerts._color(make_pattern(Direction.BULLISH)),
                         alerts.GREEN)
        self.assertEqual(alerts._color(make_pattern(Direction.BEARISH)),
                         alerts.RED)
        self.assertEqual(alerts._color(make_pattern(Direction.NEUTRAL)),
                         alerts.YELLOW)

    def test_console_alert_prints_the_card(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            alerts.console_alert(make_pattern())
        out = buf.getvalue()
        for needle in ("Test Signal", "Confidence", "Entry",
                       "$100.00", "$95.00", "$115.00", "R:R"):
            self.assertIn(needle, out)

    def test_log_signal_emits(self):
        with self.assertLogs(alerts.signal_logger, "INFO") as cm:
            alerts.log_signal(make_pattern())
        self.assertTrue(any("Test Signal" in line for line in cm.output))

    def test_dedup_key_rejects_attributeless_pattern(self):
        with self.assertRaises(ValueError):
            alerts.AlertDeduplicator._key(object())


class FireAlertTests(unittest.TestCase):
    def test_fire_alert_with_failing_outputs_still_completes(self):
        with patch.object(alerts, "console_alert", lambda p: None), \
                patch.object(alerts, "log_signal", lambda p: None), \
                patch.object(alerts, "beep",
                             side_effect=RuntimeError("no sound")), \
                patch.object(alerts, "desktop_notify",
                             side_effect=RuntimeError("no toast")):
            with self.assertLogs(alerts.signal_logger, "WARNING"):
                alerts.fire_alert(make_pattern())  # must not raise


# ── asian_studies.py detector arms ───────────────────────────

class ShortFrameTests(unittest.TestCase):
    def test_all_detectors_return_empty_on_short_frames(self):
        df = frame(np.full(30, 100.0))
        self.assertEqual(detect_heikin_ashi_transition(df, "H1"), [])
        self.assertEqual(detect_ichimoku_breakout(df, "H1"), [])
        self.assertEqual(detect_three_line_break(df, "H1"), [])
        self.assertEqual(detect_chanlun_zone_breakout(df, "H1"), [])
        self.assertEqual(detect_asian_studies(df, "H1"), [])
        self.assertEqual(detect_heikin_ashi_transition(None, "H1"), [])


class HeikinAshiTransitionTests(unittest.TestCase):
    def craft(self, rising_end):
        if rising_end:  # decline, then one strong green bar
            closes = np.linspace(120, 104, 59)
            df = frame(closes, spread=0.6)
            df = pd.concat([df, frame([106.0], spread=0.6,
                                      start="2026-01-07 11:00")])
            df.iloc[-1, df.columns.get_loc("Open")] = 104.0
            df.iloc[-1, df.columns.get_loc("High")] = 106.1
            # No lower HA wick: the final real Low must sit on
            # the (lagging) HA open of the final bar.
            ha_open = float(asian_studies.heikin_ashi(df)["Open"].iloc[-1])
            df.iloc[-1, df.columns.get_loc("Low")] = ha_open
            return df
        closes = np.linspace(90, 106, 59)
        df = frame(closes, spread=0.6)
        df = pd.concat([df, frame([104.0], spread=0.6,
                                  start="2026-01-07 11:00")])
        df.iloc[-1, df.columns.get_loc("Open")] = 106.0
        df.iloc[-1, df.columns.get_loc("Low")] = 103.9
        ha_open = float(asian_studies.heikin_ashi(df)["Open"].iloc[-1])
        df.iloc[-1, df.columns.get_loc("High")] = ha_open
        return df

    def test_reversal_long(self):
        out = detect_heikin_ashi_transition(self.craft(True), "H1")
        self.assertTrue(any("HEIKIN_ASHI_REVERSAL_LONG" in p.name
                            for p in out), out)

    def test_reversal_short(self):
        out = detect_heikin_ashi_transition(self.craft(False), "H1")
        self.assertTrue(any("HEIKIN_ASHI_REVERSAL_SHORT" in p.name
                            for p in out), out)


class IchimokuBreakoutTests(unittest.TestCase):
    def craft(self, long_side):
        if long_side:
            seg = np.concatenate([
                np.full(31, 100.0), np.full(30, 110.0),
                np.full(32, 100.0), [100.0, 111.0]])
            df = frame(seg, spread=0.6)
            # Dip inside the 26-bar window but outside the
            # 9-bar window, so Tenkan ends above Kijun.
            df.iloc[-15, df.columns.get_loc("Low")] = 98.0
            return df
        seg = np.concatenate([
            np.full(31, 110.0), np.full(30, 100.0),
            np.full(32, 110.0), [110.0, 99.0]])
        df = frame(seg, spread=0.6)
        df.iloc[-15, df.columns.get_loc("High")] = 112.0
        return df

    def test_kumo_breakout_long(self):
        out = detect_ichimoku_breakout(self.craft(True), "H1")
        self.assertTrue(any("KUMO_BREAKOUT_LONG" in p.name
                            for p in out), out)

    def test_kumo_breakout_short(self):
        out = detect_ichimoku_breakout(self.craft(False), "H1")
        self.assertTrue(any("KUMO_BREAKOUT_SHORT" in p.name
                            for p in out), out)


class ThreeLineBreakTests(unittest.TestCase):
    def test_reversal_long(self):
        closes = np.concatenate([
            np.linspace(100, 110, 12), np.linspace(110, 102, 10),
            [112.0]])
        closes = np.concatenate([np.full(30, 100.0), closes])
        out = detect_three_line_break(frame(closes), "H1")
        self.assertTrue(any("THREE_LINE_BREAK_LONG" in p.name
                            for p in out), out)

    def test_reversal_short(self):
        closes = np.concatenate([
            np.linspace(110, 100, 12), np.linspace(100, 108, 10),
            [98.0]])
        closes = np.concatenate([np.full(30, 110.0), closes])
        out = detect_three_line_break(frame(closes), "H1")
        self.assertTrue(any("THREE_LINE_BREAK_SHORT" in p.name
                            for p in out), out)

    def test_too_few_lines_returns_empty(self):
        df = frame(np.full(60, 100.0))  # one line only
        self.assertEqual(detect_three_line_break(df, "H1"), [])


def chanlun_wave(break_up=True):
    if break_up:
        closes = interp([(0, 104), (12, 110), (24, 100), (36, 108),
                         (48, 102), (60, 109), (72, 101), (87, 107.9),
                         (88, 108.1), (89, 109.5)], 90)
    else:
        closes = interp([(0, 106), (12, 100), (24, 110), (36, 102),
                         (48, 108), (60, 101), (72, 109), (87, 102.3),
                         (88, 101.9), (89, 99.5)], 90)
    return frame(closes, spread=0.5, opens=closes - 0.05)


class ChanlunZoneTests(unittest.TestCase):
    def test_zone_breakout_long(self):
        out = detect_chanlun_zone_breakout(chanlun_wave(True), "H1")
        self.assertTrue(any("CHANLUN_ZONE_BREAKOUT_LONG" in p.name
                            for p in out), out)

    def test_zone_breakout_short(self):
        out = detect_chanlun_zone_breakout(chanlun_wave(False), "H1")
        self.assertTrue(any("CHANLUN_ZONE_BREAKOUT_SHORT" in p.name
                            for p in out), out)

    def test_no_overlap_zone_returns_empty(self):
        # Strong staircase: fractal ranges never overlap.
        closes = interp([(0, 100), (15, 112), (30, 106), (45, 118),
                         (60, 112), (75, 124), (89, 118)], 90)
        df = frame(closes, spread=0.5, opens=closes - 0.05)
        self.assertEqual(detect_chanlun_zone_breakout(df, "H1"), [])

    def test_too_few_fractals_returns_empty(self):
        df = frame(np.linspace(100, 130, 90), spread=0.5)
        self.assertEqual(detect_chanlun_zone_breakout(df, "H1"), [])


if __name__ == "__main__":
    unittest.main()
