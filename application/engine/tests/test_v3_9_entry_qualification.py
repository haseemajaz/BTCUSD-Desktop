import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from patterns import Direction, Pattern, PatternType, detect_candles
from candle_matrix import CandleMatrix, filter_signal_map
from strategy_voter import vote
from signal_lifecycle import (
    TIMEFRAME_SECONDS,
    entry_policy,
    filter_confirmed_entries,
    partition_entry_candidates,
    qualify_live_pattern,
)


UTC = timezone.utc


def pattern(name="Bullish Engulfing", ptype=PatternType.CANDLE):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    return Pattern(
        name=name, ptype=ptype, direction=Direction.BULLISH,
        confidence=82, timeframe="M1", timestamp=now-timedelta(minutes=1),
        entry=100.0, stop_loss=98.0, take_profit=106.0, setup_atr=1.0,
    )


class EntryQualificationTests(unittest.TestCase):
    def test_context_condition_is_watchlist_not_trade(self):
        p = pattern("EMA Bullish Stack (8>21>50>200)", PatternType.INDICATOR)
        policy, _ = entry_policy(p)
        self.assertEqual(policy, "WATCHLIST")
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(minutes=1, seconds=5),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "WATCHLIST")

    def test_indicator_exit_event_is_confirmation_not_static_extreme(self):
        event = pattern("RSI Oversold Exit", PatternType.INDICATOR)
        static = pattern("RSI Oversold", PatternType.INDICATOR)
        self.assertEqual(entry_policy(event)[0], "CONFIRMED_MARKET")
        self.assertEqual(entry_policy(static)[0], "WATCHLIST")

    def test_fresh_confirmation_uses_executable_ask(self):
        p = pattern()
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(minutes=1, seconds=5),
        )
        self.assertIsNotNone(live)
        self.assertEqual(live.entry, 100.1)
        self.assertEqual(live._setup_entry, 100.0)
        self.assertEqual(decision["status"], "ACTIONABLE")

    def test_confirmation_is_rejected_after_next_open_window(self):
        p = pattern()
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(minutes=1, seconds=20),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "MISSED")

    def test_confirmation_is_rejected_when_price_chased(self):
        p = pattern()
        live, decision = qualify_live_pattern(
            p, bid=101.0, ask=101.1,
            as_of=p.timestamp+timedelta(minutes=1, seconds=5),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "MISSED")

    def test_candle_detector_does_not_relabel_old_pattern_as_current(self):
        idx = pd.date_range("2026-01-01", periods=12, freq="min", tz="UTC")
        rows = []
        for _i in range(12):
            rows.append({"Open": 100.0, "High": 101.0, "Low": 99.0,
                         "Close": 100.2, "Volume": 10})
        # Old bullish engulfing at index 5; latest candle is ordinary.
        rows[4].update(Open=101.0, High=101.2, Low=99.5, Close=100.0)
        rows[5].update(Open=99.8, High=101.5, Low=99.7, Close=101.2)
        df = pd.DataFrame(rows, index=idx)
        names = [p.name for p in detect_candles(df, "M1")]
        self.assertNotIn("Bullish Engulfing", names)

    def test_m30_has_its_real_duration(self):
        self.assertEqual(TIMEFRAME_SECONDS["M30"], 1800)
        p = pattern()
        p.timeframe = "M30"
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(minutes=30, seconds=60),
        )
        self.assertIsNotNone(live)
        self.assertEqual(decision["status"], "ACTIONABLE")

    def test_historical_filter_rejects_context_but_keeps_event(self):
        static = pattern("EMA Bullish Stack (8>21>50>200)", PatternType.INDICATOR)
        event = pattern("MACD Bullish Crossover", PatternType.INDICATOR)
        confirmed, rejected = filter_confirmed_entries([static, event])
        self.assertEqual(confirmed, [event])
        self.assertEqual(rejected[0]["pattern"], static.name)

    def test_context_is_removed_before_candidate_ranking(self):
        static = pattern("EMA Bullish Stack (8>21>50>200)", PatternType.INDICATOR)
        event = pattern("MACD Bullish Crossover", PatternType.INDICATOR)
        candidates, watchlist = partition_entry_candidates(
            {"M1": [static, event]}
        )
        self.assertEqual(candidates["M1"], [event])
        self.assertEqual(watchlist[0]["pattern"], static.name)

    def test_static_level_note_cannot_self_confirm(self):
        static = pattern("Support $100", PatternType.SR)
        static.notes = "Watch for rejection or break."
        self.assertEqual(entry_policy(static)[0], "WATCHLIST")

    def test_future_confirmation_candle_is_rejected(self):
        p = pattern()
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(seconds=30),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "NOT_CLOSED")

    def test_non_finite_geometry_is_rejected(self):
        p = pattern()
        p.entry = float("nan")
        live, decision = qualify_live_pattern(
            p, bid=100.0, ask=100.1,
            as_of=p.timestamp+timedelta(minutes=1, seconds=5),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "INVALID")

    def test_crossed_quote_and_naive_live_time_are_rejected(self):
        p = pattern()
        live, decision = qualify_live_pattern(
            p, bid=101, ask=100,
            as_of=p.timestamp + timedelta(minutes=1, seconds=5),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "INVALID")
        live, decision = qualify_live_pattern(
            p, bid=100, ask=100.1,
            as_of=datetime.now(),
        )
        self.assertIsNone(live)
        self.assertEqual(decision["status"], "INVALID")

    def test_web_and_backtest_paths_use_entry_policy(self):
        server = Path("server.py").read_text(encoding="utf-8")
        event = Path("event_backtester.py").read_text(encoding="utf-8")
        self.assertIn("partition_live_signals(", server)
        self.assertIn("partition_entry_candidates(", server)
        # Round 76: playbooks run inside the shared scan_cycle pass; the web
        # path wires its own detect_playbooks binding into it.
        self.assertIn("detectors=(scan_all, detect_playbooks)", server)
        self.assertIn("playbook_scan(df, tf)", Path("scan_cycle.py").read_text(encoding="utf-8"))
        self.assertIn('min_confidence=72, min_grade="B"', server)
        self.assertIn('self.rejections["context_not_entry"]', event)

    def test_candle_blocked_pattern_cannot_influence_vote(self):
        buy = pattern("MACD Bullish Crossover", PatternType.INDICATOR)
        sell = pattern("Bearish Engulfing", PatternType.CANDLE)
        sell.direction = Direction.BEARISH
        matrix = CandleMatrix(
            generated_utc="now", required_timeframes=[],
            available_timeframes=["W1"], coverage_pct=100,
            consensus_bias="BEARISH", consensus_score=-40,
            alignment_pct=100, conflict=False,
            frames={"W1": {"score": -50}}, summary=[],
        )
        allowed, blocked = filter_signal_map(
            matrix, {"M1": [buy, sell]}
        )
        self.assertEqual(allowed["M1"], [sell])
        self.assertEqual(blocked[0]["pattern"], buy.name)
        self.assertEqual(vote(allowed, min_groups=1).side, "SELL")


if __name__ == "__main__":
    unittest.main()