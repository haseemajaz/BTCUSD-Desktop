import json
import math
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import database
import pandas as pd
from risk_manager import RiskConfig, RiskManager
from trade_ledger import TradeLedger


SPEC = {
    "trade_tick_size": 0.01, "trade_tick_value": 0.01,
    "trade_tick_value_loss": 0.01, "volume_min": 0.01,
    "volume_max": 100.0, "volume_step": 0.01,
}


def risk_pattern():
    return SimpleNamespace(
        signal="BUY", _grade="A", entry=100.0, stop_loss=99.0,
        take_profit=102.0, rr=2.0,
    )


def ledger_pattern():
    return SimpleNamespace(
        signal="BUY", direction=SimpleNamespace(value="BULLISH"),
        _grade="A", confidence=85.0, entry=100.0, stop_loss=99.0,
        take_profit=102.0, rr=2.0, timeframe="M15",
        timestamp=datetime.now(timezone.utc), name="accounting-test",
    )


def plan(**changes):
    values = {
        "approved": True, "reason": "ok", "entry": 100.0,
        "stop_loss": 99.0, "take_profit": 102.0, "lots": 0.1,
        "risk_amount": 10.0, "risk_pct": 0.1,
    }
    values.update(changes)
    return SimpleNamespace(**values)


class V3914AccountingStateTests(unittest.TestCase):
    def test_legacy_signal_and_dedup_inputs_fail_closed(self):
        valid = {
            "name": "x", "direction": "BULLISH", "signal": "BUY",
            "timeframe": "M15", "entry": 100, "sl": 99, "tp": 102,
            "confidence": 80,
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            database, "DB_PATH", Path(tmp) / "scanner.db"
        ):
            database.init_db()
            bad = dict(valid, confidence=math.nan)
            with self.assertRaisesRegex(ValueError, "invalid"):
                database.save_all_signal(bad)
            with self.assertRaisesRegex(ValueError, "Deduplication"):
                database.setup_already_fired(
                    "x", "BUY", "M15", 100, window=0
                )

    def test_live_stop_records_observed_gap_loss(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            database, "DB_PATH", Path(tmp) / "scanner.db"
        ):
            database.init_db()
            fired = time.time() - 10
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,"
                    "stop_loss,take_profit,confidence) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired, "gap", "BUY", "M1", 100, 99, 102, 80),
                )
                conn.execute(
                    "INSERT INTO price_ticks (ts,price,bid,ask) "
                    "VALUES (?,?,?,?)",
                    (fired + 1, 95.1, 95.0, 95.2),
                )
                conn.commit()
            database.resolve_pending_via_ticks()
            with closing(database.get_conn()) as conn:
                row = conn.execute(
                    "SELECT outcome,exit_price,pnl_r FROM setups"
                ).fetchone()
            self.assertEqual(row["outcome"], "loss")
            self.assertEqual(row["exit_price"], 95.0)
            self.assertEqual(row["pnl_r"], -5.0)

    def test_historical_stop_gap_records_observed_open_loss(self):
        fired = pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=6)

        class Feed:
            def get_tick(self):
                return {"spread": 0.2}

            def get_ohlcv(self, timeframe, bars=100):
                index = pd.date_range(
                    fired,
                    periods=6, freq="1min",
                )
                return pd.DataFrame({
                    "Open": [100.0,95.0] + [100.0] * 4,
                    "High": [100.0] * 6,
                    "Low": [99.5,94.0] + [99.5] * 4,
                    "Close": [100.0,96.0] + [100.0] * 4,
                    "Volume": [1.0] * 6,
                }, index=index)

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            database, "DB_PATH", Path(tmp) / "scanner.db"
        ):
            database.init_db()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,"
                    "stop_loss,take_profit,confidence) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired.timestamp(), "bar-gap", "BUY", "M1",
                     100, 99, 102, 80),
                )
                conn.commit()
            database.resolve_pending_via_ticks(Feed())
            with closing(database.get_conn()) as conn:
                row = conn.execute(
                    "SELECT outcome,exit_price,pnl_r,resolution_method "
                    "FROM setups"
                ).fetchone()
            self.assertEqual(row["outcome"], "loss")
            self.assertEqual(row["exit_price"], 95.0)
            self.assertEqual(row["pnl_r"], -5.0)
            self.assertEqual(row["resolution_method"], "mt5_bars_gap")

    def test_invalid_completed_outcome_blocks_legacy_analytics(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            database, "DB_PATH", Path(tmp) / "scanner.db"
        ):
            database.init_db()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,"
                    "stop_loss,take_profit,confidence,outcome,pnl_r) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    ("now", 1, "bad-win", "BUY", "M15", 100, 99,
                     102, 80, "win", -1),
                )
                conn.commit()
            result = database.get_backtest_analytics()
            self.assertFalse(result["ready"])
            self.assertEqual(result["invalid_completed_records"], 1)

    def test_future_risk_state_and_stale_manager_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "risk.json"
            state.write_text(json.dumps({
                "day": (
                    datetime.now(timezone.utc).date() + timedelta(days=1)
                ).isoformat(),
                "day_start_equity": 10000,
            }))
            manager = RiskManager(RiskConfig(), state)
            blocked = manager.build_plan(
                risk_pattern(), symbol="BTCUSD", equity=10000,
                spread=0.01, symbol_spec=SPEC,
            )
            self.assertFalse(blocked.approved)
            self.assertIn("future", blocked.reason)

            state.unlink()
            first = RiskManager(RiskConfig(max_daily_loss_pct=2), state)
            stale = RiskManager(RiskConfig(max_daily_loss_pct=2), state)
            first.build_plan(
                risk_pattern(), symbol="BTCUSD", equity=10000,
                spread=0.01, symbol_spec=SPEC,
            )
            blocked = stale.build_plan(
                risk_pattern(), symbol="BTCUSD", equity=9700,
                spread=0.01, symbol_spec=SPEC,
            )
            self.assertFalse(blocked.approved)
            self.assertIn("Daily equity loss", blocked.reason)

    def test_ledger_rejects_nonfinite_context_plan_and_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TradeLedger(Path(tmp) / "ledger.db")
            self.addCleanup(ledger.close)
            pattern = ledger_pattern()
            blocked_plan = plan(approved=False)
            with self.assertRaises(ValueError):
                ledger.record_signal(
                    "BTCUSD", pattern, blocked_plan, {"bad": math.nan}
                )
            signal_id = ledger.record_signal(
                "BTCUSD", pattern, blocked_plan, {}
            )
            with self.assertRaisesRegex(ValueError, "invalid"):
                ledger.open_paper_trade(
                    signal_id, "BTCUSD", pattern,
                    plan(lots=math.nan),
                )
            with self.assertRaisesRegex(ValueError, "volume"):
                ledger.record_candle(
                    "BTCUSD", "M15", "a", "b",
                    {
                        "Open": 100, "High": 102, "Low": 99,
                        "Close": 101, "Volume": math.nan,
                    },
                    [],
                )


if __name__ == "__main__":
    unittest.main()