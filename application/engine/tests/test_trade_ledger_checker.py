import tempfile
import unittest
import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import pandas as pd

from candle_logic import evaluate_candle_logics
from trade_checker import TradeChecker
from trade_ledger import TradeLedger


class LedgerCheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = TradeLedger(Path(self.tmp.name) / "ledger.db")
        self.addCleanup(self.ledger.close)

    def pattern(self):
        return SimpleNamespace(
            timeframe="M15", timestamp=datetime.now(timezone.utc),
            name="Unit Pattern", signal="BUY", confidence=80,
            _grade="A", entry=100.0, stop_loss=99.0, take_profit=102.0,
        )

    def plan(self):
        return SimpleNamespace(
            approved=True, reason="approved", entry=100.0,
            stop_loss=99.0, take_profit=102.0, lots=0.01,
            risk_amount=1.0, risk_pct=0.5,
        )

    def test_candle_logic_and_trade_lifecycle_are_persisted(self):
        idx = pd.date_range("2025-01-01", periods=3, freq="15min", tz="UTC")
        df = pd.DataFrame({
            "Open": [100, 100, 99.5], "High": [101, 100.5, 101.5],
            "Low": [99, 99.5, 99.4], "Close": [100.2, 99.7, 101.2],
            "Volume": [100, 120, 150],
        }, index=idx)
        evaluations = evaluate_candle_logics(df)
        self.ledger.record_candle(
            "BTCUSD", "M15", idx[-1], idx[-1] + pd.Timedelta(minutes=15),
            df.iloc[-1], evaluations,
        )
        pattern = self.pattern()
        plan = self.plan()
        signal_id = self.ledger.record_signal("BTCUSD", pattern, plan, {})
        trade_id = self.ledger.open_paper_trade(
            signal_id, "BTCUSD", pattern, plan
        )
        checker = TradeChecker(self.ledger)
        checker.check_tick({"bid": 101.1, "ask": 101.2})
        events = self.ledger.db.execute(
            "SELECT event_type FROM trade_events WHERE trade_id=?", (trade_id,)
        ).fetchall()
        self.assertIn("BREAKEVEN_ELIGIBLE", {x["event_type"] for x in events})
        checker.check_tick({"bid": 102.1, "ask": 102.2})
        trade = self.ledger.db.execute(
            "SELECT * FROM trades WHERE id=?", (trade_id,)
        ).fetchone()
        self.assertEqual(trade["status"], "WIN")
        self.assertEqual(self.ledger.summary()["candles"], 1)
        self.assertEqual(
            self.ledger.summary()["logic_evaluations"], len(evaluations)
        )

    def test_expired_trade_is_excluded_from_edge_summary(self):
        pattern = self.pattern()
        plan = self.plan()
        signal_id = self.ledger.record_signal("BTCUSD", pattern, plan, {})
        trade_id = self.ledger.open_paper_trade(
            signal_id, "BTCUSD", pattern, plan
        )
        self.ledger.close_trade(
            trade_id, "EXPIRED", 98.0, -2.0, "EXPIRED"
        )
        summary = self.ledger.summary()
        self.assertEqual(summary["completed"], 0)
        self.assertEqual(summary["total_r"], 0)

    def test_invalid_tick_and_expiry_configuration_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "expiry"):
            TradeChecker(self.ledger, math.nan)
        checker = TradeChecker(self.ledger)
        with self.assertRaisesRegex(ValueError, "bid/ask"):
            checker.check_tick({"bid": math.nan, "ask": 101})
        with self.assertRaisesRegex(ValueError, "bid/ask"):
            checker.check_tick({"bid": 101, "ask": 100})
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            checker.check_tick(
                {"bid": 100, "ask": 101}, datetime(2026, 1, 1)
            )

    def test_invalid_stored_trade_is_closed_as_error(self):
        pattern = self.pattern()
        plan = self.plan()
        signal_id = self.ledger.record_signal("BTCUSD", pattern, plan, {})
        trade_id = self.ledger.open_paper_trade(
            signal_id, "BTCUSD", pattern, plan
        )
        with self.ledger.db:
            self.ledger.db.execute(
                "UPDATE trades SET stop_loss=110 WHERE id=?", (trade_id,)
            )
        events = TradeChecker(self.ledger).check_tick(
            {"bid": 100, "ask": 100.5}
        )
        row = self.ledger.db.execute(
            "SELECT status FROM trades WHERE id=?", (trade_id,)
        ).fetchone()
        self.assertEqual(row["status"], "ERROR")
        self.assertIn((trade_id, "ERROR"), events)

    def test_closed_trade_cannot_be_overwritten_or_updated(self):
        pattern = self.pattern()
        plan = self.plan()
        signal_id = self.ledger.record_signal("BTCUSD", pattern, plan, {})
        trade_id = self.ledger.open_paper_trade(
            signal_id, "BTCUSD", pattern, plan
        )
        self.assertTrue(
            self.ledger.close_trade(trade_id, "WIN", 102, 2, "TARGET")
        )
        self.assertFalse(
            self.ledger.close_trade(trade_id, "LOSS", 99, -1, "STOP")
        )
        self.assertFalse(
            self.ledger.update_check(trade_id, 99, 0, 1, "MONITOR")
        )
        self.assertFalse(
            self.ledger.add_event_once(trade_id, "LATE", "must not persist")
        )
        row = self.ledger.db.execute(
            "SELECT status,pnl_r FROM trades WHERE id=?", (trade_id,)
        ).fetchone()
        self.assertEqual((row["status"], row["pnl_r"]), ("WIN", 2))

    def test_ledger_rejects_invalid_check_and_close_values(self):
        pattern = self.pattern()
        plan = self.plan()
        signal_id = self.ledger.record_signal("BTCUSD", pattern, plan, {})
        trade_id = self.ledger.open_paper_trade(
            signal_id, "BTCUSD", pattern, plan
        )
        with self.assertRaisesRegex(ValueError, "check values"):
            self.ledger.update_check(
                trade_id, math.nan, 0, 0, "MONITOR"
            )
        with self.assertRaisesRegex(ValueError, "status"):
            self.ledger.close_trade(
                trade_id, "UNKNOWN", 100, 0, "invalid"
            )
        with self.assertRaisesRegex(ValueError, "finite"):
            self.ledger.close_trade(
                trade_id, "WIN", 100, math.nan, "invalid"
            )


if __name__ == "__main__":
    unittest.main()