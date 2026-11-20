import tempfile
import unittest
import math
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from portfolio_risk import PortfolioRiskGuard, PortfolioRiskConfig
from trade_ledger import TradeLedger, utc_now


class PortfolioRiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = TradeLedger(Path(self.tmp.name) / "ledger.db")
        self.addCleanup(self.ledger.close)
        self.plan = SimpleNamespace(approved=True, risk_pct=0.5)

    def add_trade(self, key, status="OPEN", risk_pct=0.5, pnl_r=None):
        with self.ledger.db:
            self.ledger.db.execute(
                "INSERT INTO signals(signal_id,created_utc) VALUES (?,?)",
                (key, utc_now()),
            )
            self.ledger.db.execute("""
              INSERT INTO trades
              (signal_id,status,side,symbol,opened_utc,risk_pct,pnl_r,session,closed_utc,
               entry,stop_loss,take_profit,exit_price,mfe_r,mae_r)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                key, status, "BUY", "BTCUSD", utc_now(), risk_pct, pnl_r,
                "NEW_YORK", utc_now() if status != "OPEN" else None,
                100., 99., 102., 100.+pnl_r if pnl_r is not None else None,
                max(pnl_r or 0, 0), max(-(pnl_r or 0), 0),
            ))

    def test_blocks_excess_open_risk(self):
        self.add_trade("a", risk_pct=0.75)
        result = PortfolioRiskGuard(self.ledger).evaluate(self.plan)
        self.assertFalse(result.allowed)
        self.assertIn("Open risk", result.reason)

    def test_blocks_weekly_loss_limit(self):
        self.add_trade("loss", status="LOSS", risk_pct=0.5, pnl_r=-8.0)
        result = PortfolioRiskGuard(self.ledger).evaluate(self.plan)
        self.assertFalse(result.allowed)
        self.assertIn("Weekly loss", result.reason)

    def test_expired_realized_loss_hits_weekly_loss_limit(self):
        self.add_trade("expired", status="EXPIRED", risk_pct=1.0, pnl_r=-10.0)
        result = PortfolioRiskGuard(
            self.ledger, PortfolioRiskConfig(max_trades_per_session=10)
        ).evaluate(self.plan)
        self.assertFalse(result.allowed)
        self.assertIn("Weekly loss", result.reason)
        self.assertEqual(result.weekly_pnl_pct, -10.0)

    def test_allows_clean_portfolio(self):
        result = PortfolioRiskGuard(
            self.ledger, PortfolioRiskConfig(max_trades_per_session=10)
        ).evaluate(self.plan, datetime.now(timezone.utc))
        self.assertTrue(result.allowed)

    def test_invalid_configuration_and_plan_risk_fail_closed(self):
        invalid_cfg = PortfolioRiskConfig(max_open_risk_pct=math.nan)
        result = PortfolioRiskGuard(
            self.ledger, invalid_cfg
        ).evaluate(self.plan, datetime.now(timezone.utc))
        self.assertFalse(result.allowed)
        self.assertIn("configuration", result.reason)

        bad_plan = SimpleNamespace(approved=True, risk_pct=math.nan)
        result = PortfolioRiskGuard(self.ledger).evaluate(
            bad_plan, datetime.now(timezone.utc)
        )
        self.assertFalse(result.allowed)
        self.assertIn("risk percentage", result.reason)

    def test_non_finite_stored_risk_fails_closed(self):
        self.add_trade("bad-open", risk_pct=math.inf)
        result = PortfolioRiskGuard(self.ledger).evaluate(
            self.plan, datetime.now(timezone.utc)
        )
        self.assertFalse(result.allowed)
        self.assertIn("Stored portfolio risk data", result.reason)

    def test_naive_loss_timestamp_fails_closed(self):
        self.add_trade("l1", status="LOSS", pnl_r=-1.0)
        self.add_trade("l2", status="LOSS", pnl_r=-1.0)
        self.add_trade("l3", status="LOSS", pnl_r=-1.0)
        with self.ledger.db:
            self.ledger.db.execute(
                "UPDATE trades SET closed_utc='2026-10-05T20:00:00' "
                "WHERE status='LOSS'"
            )
        result = PortfolioRiskGuard(
            self.ledger, PortfolioRiskConfig(max_trades_per_session=10)
        ).evaluate(self.plan, datetime.now(timezone.utc))
        self.assertFalse(result.allowed)
        self.assertIn("timezone-aware", result.reason)


if __name__ == "__main__":
    unittest.main()