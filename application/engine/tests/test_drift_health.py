import tempfile
import unittest
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from drift_monitor import DriftMonitor
from health_monitor import HealthMonitor
from trade_ledger import TradeLedger, utc_now


class DriftHealthTests(unittest.TestCase):
    def test_negative_strategy_is_quarantined(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TradeLedger(Path(tmp) / "db.sqlite")
            with ledger.db:
                for i in range(20):
                    ledger.db.execute("""
                      INSERT INTO signals (signal_id,created_utc,pattern)
                      VALUES (?,?,?)
                    """, (f"s{i}", utc_now(), "Weak Pattern"))
                    ledger.db.execute("""
                      INSERT INTO trades
                      (signal_id,status,side,symbol,pattern,opened_utc,pnl_r,
                       entry,stop_loss,take_profit,exit_price,closed_utc,mfe_r,mae_r)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (f"s{i}", "LOSS", "BUY", "BTCUSD",
                          "Weak Pattern", utc_now(), -1.0,
                          100.,99.,102.,99.,utc_now(),0.,1.))
            result = DriftMonitor(ledger, min_trades=20).evaluate("Weak Pattern")
            self.assertTrue(result.quarantined)
            ledger.close()

    def test_health_reports_initial_stale_feed(self):
        health = HealthMonitor().snapshot()
        self.assertFalse(health["healthy"])
        self.assertIn("tick feed stale", health["issues"])

    def test_health_uses_broker_tick_timestamp(self):
        health = HealthMonitor(max_tick_age_seconds=30)
        health.tick(datetime.now(timezone.utc)-timedelta(minutes=2))
        snapshot = health.snapshot()
        self.assertFalse(snapshot["healthy"])
        self.assertGreater(snapshot["tick_age_seconds"], 100)

    def test_health_rejects_invalid_thresholds_times_and_cycles(self):
        with self.assertRaises(ValueError):
            HealthMonitor(max_tick_age_seconds=math.nan)
        health = HealthMonitor()
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            health.tick(datetime(2026, 1, 1))
        with self.assertRaisesRegex(ValueError, "duration"):
            health.cycle(math.nan)
        health.tick(datetime.now(timezone.utc) + timedelta(minutes=1))
        snapshot = health.snapshot()
        self.assertFalse(snapshot["healthy"])
        self.assertIn("tick timestamp in future", snapshot["issues"])

    def test_expired_records_do_not_quarantine_strategy(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TradeLedger(Path(tmp) / "db.sqlite")
            try:
                with ledger.db:
                    for i in range(20):
                        ledger.db.execute(
                            "INSERT INTO signals (signal_id,created_utc,pattern) "
                            "VALUES (?,?,?)",
                            (f"e{i}", utc_now(), "Expired Pattern"),
                        )
                        ledger.db.execute(
                            "INSERT INTO trades "
                            "(signal_id,status,side,symbol,pattern,opened_utc,pnl_r,"
                            "entry,stop_loss,take_profit,exit_price,closed_utc,mfe_r,mae_r) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (f"e{i}", "EXPIRED", "BUY", "BTCUSD",
                             "Expired Pattern", utc_now(), -5.0,
                             100.,99.,102.,95.,utc_now(),0.,5.),
                        )
                result = DriftMonitor(
                    ledger, min_trades=20
                ).evaluate("Expired Pattern")
                self.assertFalse(result.quarantined)
                self.assertEqual(result.sample_size, 0)
            finally:
                ledger.close()

    def test_invalid_drift_configuration_quarantines(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = TradeLedger(Path(tmp) / "db.sqlite")
            try:
                result = DriftMonitor(
                    ledger, min_trades=0, min_win_rate=math.nan
                ).evaluate("Anything")
                self.assertTrue(result.quarantined)
                self.assertIn("configuration", result.reason)
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()