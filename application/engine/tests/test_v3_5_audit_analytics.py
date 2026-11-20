import json
import math
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import database
from backtest import BacktestTrade, analyze_results
from audit_log import AuditLogger
from integrity_check import verify_manifest
from risk_manager import RiskConfig, RiskManager
from trade_ledger import TradeLedger


class V35AuditAnalyticsTests(unittest.TestCase):
    def test_expired_records_do_not_dilute_win_rate_or_expectancy(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(database,"DB_PATH",Path(folder)/"scanner.db"):
            database.init_db()
            for outcome,pnl in (("win",2.),("loss",-1.),("expired",0.)):
                sid=database.save_setup({"name":outcome,"direction":"BUY","timeframe":"M15","entry":100,"sl":90,"tp":120,"confidence":70})
                database.resolve_setup(sid,outcome,120 if outcome=="win" else 90 if outcome=="loss" else 0,pnl)
            result=database.get_backtest_analytics()
        self.assertEqual(result["total_trades"],2)
        self.assertEqual(result["resolved_records"],3)
        self.assertEqual(result["expired"],1)
        self.assertEqual(result["win_rate"],50.)
        self.assertEqual(result["expectancy"],.5)

    def test_no_loss_profit_factor_is_not_fake_large_number(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(database,"DB_PATH",Path(folder)/"scanner.db"):
            database.init_db()
            sid=database.save_setup({"name":"win","direction":"BUY","timeframe":"M15","entry":100,"sl":90,"tp":120,"confidence":70})
            database.resolve_setup(sid,"win",120,2.)
            result=database.get_backtest_analytics()
        self.assertTrue(result["ready"])
        self.assertIsNone(result["profit_factor"])

    def test_legacy_no_loss_profit_factor_is_also_unavailable(self):
        trade = BacktestTrade(
            id=1, timeframe="M15", strategy="test", ptype="TEST",
            direction="BUY", confidence=80, entry=100,
            stop_loss=90, take_profit=120, rr=2,
            bar_index=1, timestamp="now", outcome="win", pnl_r=2,
        )
        self.assertIsNone(analyze_results([trade])["profit_factor"])

    def test_risk_manager_rejects_non_finite_inputs(self):
        pattern = SimpleNamespace(
            entry=100.0, stop_loss=90.0, take_profit=120.0,
            rr=math.nan, signal="BUY", _grade="A",
        )
        with tempfile.TemporaryDirectory() as folder:
            manager = RiskManager(
                RiskConfig(), Path(folder) / "risk.json"
            )
            plan = manager.build_plan(
                pattern, symbol="BTCUSD", equity=10000, spread=1,
                symbol_spec={
                    "trade_tick_size": 0.01, "trade_tick_value": 0.01,
                    "volume_min": 0.01, "volume_max": 10, "volume_step": 0.01,
                },
            )
        self.assertFalse(plan.approved)
        self.assertIn("finite", plan.reason)

    def test_audit_hash_chain_detects_tampering(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.jsonl"
            logger = AuditLogger(path, "test")
            logger.write("one", {"value": 1})
            logger.write("two", {"value": 2})
            self.assertEqual(logger.verify_chain()["checked"], 2)
            rows = path.read_text(encoding="utf-8").splitlines()
            changed = json.loads(rows[0])
            changed["value"] = 999
            rows[0] = json.dumps(changed)
            path.write_text("\n".join(rows) + "\n", encoding="utf-8")
            result = logger.verify_chain()
            self.assertFalse(result["ok"])
            self.assertIn("mismatch", result["error"])

    def test_manifest_check_detects_changed_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            item = root / "file.txt"
            item.write_text("original", encoding="utf-8")
            import hashlib
            digest = hashlib.sha256(item.read_bytes()).hexdigest()
            (root / "MANIFEST_SHA256.txt").write_text(
                f"{digest}  file.txt\n", encoding="utf-8"
            )
            self.assertTrue(verify_manifest(root)["ok"])
            item.write_text("changed", encoding="utf-8")
            self.assertFalse(verify_manifest(root)["ok"])

    def test_trade_ledger_enables_wal_and_busy_timeout(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = TradeLedger(Path(folder) / "ledger.db")
            try:
                self.assertEqual(
                    ledger.db.execute("PRAGMA journal_mode").fetchone()[0], "wal"
                )
                self.assertGreaterEqual(
                    ledger.db.execute("PRAGMA busy_timeout").fetchone()[0], 10000
                )
                self.assertEqual(ledger.summary()["candles"], 0)
            finally:
                ledger.close()


if __name__ == "__main__":
    unittest.main()