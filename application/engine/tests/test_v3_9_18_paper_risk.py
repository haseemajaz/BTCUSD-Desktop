"""Pre-enhancement regression tests for paper accounting and sizing."""
import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from portfolio_risk import PortfolioRiskConfig, PortfolioRiskGuard
from risk_manager import RiskConfig, RiskManager
from runtime_utils import calculate_position_size
from trade_checker import TradeChecker
from trade_ledger import TradeLedger


class PaperRiskAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = TradeLedger(Path(self.tmp.name) / 'ledger.db')
        self.addCleanup(self.ledger.close)
        self.now = datetime.now(timezone.utc)
        self.plan = SimpleNamespace(approved=True, risk_pct=0.5)

    def trade(self, side='BUY', name='audit'):
        p = SimpleNamespace(signal=side, timeframe='M15', timestamp=self.now,
            name=name, confidence=80, _grade='A', entry=100,
            stop_loss=99 if side == 'BUY' else 101,
            take_profit=102 if side == 'BUY' else 98)
        plan = SimpleNamespace(approved=True, reason='test', entry=p.entry,
            stop_loss=p.stop_loss, take_profit=p.take_profit,
            lots=0.1, risk_amount=1, risk_pct=0.5)
        sid = self.ledger.record_signal('BTCUSD', p, plan, {})
        tid = self.ledger.open_paper_trade(sid, 'BTCUSD', p, plan)
        with self.ledger.db:
            self.ledger.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',
                ((self.now-timedelta(hours=2)).isoformat(), tid))
        return tid

    def row(self, tid):
        return self.ledger.db.execute('SELECT * FROM trades WHERE id=?', (tid,)).fetchone()

    def guard(self, now=None, **cfg):
        return PortfolioRiskGuard(self.ledger,
            PortfolioRiskConfig(max_trades_per_session=20, **cfg)).evaluate(
            self.plan, datetime.now(timezone.utc) if now is None else now)

    def test_buy_favorable_gap_is_capped_at_target(self):
        tid = self.trade()
        TradeChecker(self.ledger).check_tick({'bid': 110, 'ask': 111}, self.now)
        row = self.row(tid)
        self.assertEqual((row['exit_price'], row['pnl_r']), (102, 2))

    def test_sell_favorable_gap_is_capped_at_target(self):
        tid = self.trade('SELL')
        TradeChecker(self.ledger).check_tick({'bid': 90, 'ask': 91}, self.now)
        row = self.row(tid)
        self.assertEqual((row['exit_price'], row['pnl_r']), (98, 2))

    def test_terminal_stop_preserves_excursion_and_check_time(self):
        tid = self.trade()
        TradeChecker(self.ledger).check_tick({'bid': 95, 'ask': 96}, self.now)
        row = self.row(tid)
        self.assertEqual(row['pnl_r'], -5)
        self.assertEqual(row['mae_r'], 5)
        self.assertEqual(datetime.fromisoformat(row['closed_utc']), self.now)
        checks = self.ledger.db.execute('SELECT * FROM trade_checks WHERE trade_id=?', (tid,)).fetchall()
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]['action'], 'STOP')

    def test_stale_check_cannot_close_trade(self):
        tid = self.trade()
        checker = TradeChecker(self.ledger)
        checker.check_tick({'bid': 100.5, 'ask': 100.6}, self.now)
        checker.check_tick({'bid': 95, 'ask': 96}, self.now-timedelta(seconds=1))
        self.assertEqual(self.row(tid)['status'], 'OPEN')

    def test_invalid_close_sign_and_incoherent_r_are_rejected(self):
        tid = self.trade()
        for status, price, pnl in [('WIN', 99, -1), ('LOSS', 102, 2), ('WIN', 102, 5)]:
            with self.subTest(status=status, price=price, pnl=pnl):
                with self.assertRaises(ValueError):
                    self.ledger.close_trade(tid, status, price, pnl, 'bad')
        self.assertEqual(self.row(tid)['status'], 'OPEN')

    def test_expiry_realized_loss_hits_weekly_limit(self):
        tid = self.trade()
        self.ledger.close_trade(tid, 'EXPIRED', 90, -10, 'EXPIRED')
        result = self.guard()
        self.assertFalse(result.allowed)
        self.assertIn('Weekly loss', result.reason)
        self.assertEqual(result.weekly_pnl_pct, -5)

    def test_expiry_losses_count_toward_cooldown(self):
        for i in range(3):
            self.ledger.close_trade(self.trade(name=str(i)), 'EXPIRED', 99.5, -0.5, 'EXPIRED')
        result = self.guard()
        self.assertFalse(result.allowed)
        self.assertEqual(result.consecutive_losses, 3)
        self.assertIn('cooldown', result.reason)

    def test_utc_session_limit_does_not_depend_on_caller_timezone(self):
        when = datetime(2026, 10, 6, 22, 30, tzinfo=timezone.utc)
        tid = self.trade()
        with self.ledger.db:
            self.ledger.db.execute('UPDATE trades SET opened_utc=?, session=? WHERE id=?',
                (when.isoformat(), 'OFF_HOURS', tid))
        guard = PortfolioRiskGuard(self.ledger, PortfolioRiskConfig(max_trades_per_session=1))
        for now in [when, when.astimezone(timezone(timedelta(hours=5)))]:
            result = guard.evaluate(self.plan, now)
            self.assertFalse(result.allowed)
            self.assertIn('trades in OFF_HOURS', result.reason)

    def test_null_negative_and_sign_corrupt_risk_rows_fail_closed(self):
        tid = self.trade()
        for risk in [None, -0.5, math.inf]:
            with self.subTest(risk=risk), self.ledger.db:
                self.ledger.db.execute('UPDATE trades SET risk_pct=? WHERE id=?', (risk, tid))
                result = self.guard()
                self.assertFalse(result.allowed)
                self.assertIn('Stored portfolio', result.reason)
        with self.ledger.db:
            self.ledger.db.execute("UPDATE trades SET status='WIN',risk_pct=.5,pnl_r=-1,closed_utc=? WHERE id=?", (self.now.isoformat(),tid))
        self.assertFalse(self.guard().allowed)

    def test_invalid_config_and_plan_types_return_blocked_decision(self):
        for value in [None, 'bad', True]:
            with self.subTest(value=value):
                result = self.guard(max_weekly_loss_pct=value)
                self.assertFalse(result.allowed)
                self.plan.risk_pct = value
                self.assertFalse(PortfolioRiskGuard(self.ledger).evaluate(self.plan).allowed)
                self.plan.risk_pct = 0.5

    def test_size_api_caps_on_volume_step(self):
        result, status = calculate_position_size(10000, 1, 100, 99, 1, 1, .1, .95, .1)
        self.assertEqual(status, 200)
        self.assertAlmostEqual(result['lot_size'], .9)

    def test_risk_manager_caps_on_volume_step(self):
        p = SimpleNamespace(signal='BUY', _grade='A', entry=100, stop_loss=99, take_profit=103, rr=3)
        spec = {'trade_tick_size': 1, 'trade_tick_value_loss': 1,
                'volume_min': .1, 'volume_max': .95, 'volume_step': .1}
        rm = RiskManager(RiskConfig(), Path(self.tmp.name)/'risk.json')
        plan = rm.build_plan(p, symbol='BTCUSD', equity=10000, spread=0, symbol_spec=spec)
        self.assertTrue(plan.approved)
        self.assertAlmostEqual(plan.lots, .9)

    def test_size_api_invalid_types_and_overflow_are_rejected(self):
        for balance in [True, None, 'bad', 1e308]:
            with self.subTest(balance=balance):
                result, status = calculate_position_size(balance, 10, 100, 99, 1, 1, .1, 100, .1)
                self.assertNotEqual(status, 200)
                self.assertIn('error', result)

    def test_checker_rejects_boolean_and_malformed_controls(self):
        for expiry in [True, None, 'bad']:
            with self.subTest(expiry=expiry), self.assertRaises(ValueError):
                TradeChecker(self.ledger, expiry)
        for checked in ['bad', 1]:
            with self.subTest(checked=checked), self.assertRaises(ValueError):
                TradeChecker(self.ledger).check_tick({'bid': 100, 'ask': 101}, checked)

    def test_expiry_positive_and_zero_returns_are_valid_realized_outcomes(self):
        self.ledger.close_trade(self.trade(name='gain'), 'EXPIRED', 100.5, .5, 'EXPIRED')
        self.ledger.close_trade(self.trade(name='flat'), 'EXPIRED', 100, 0, 'EXPIRED')
        result = self.guard()
        self.assertTrue(result.allowed)
        self.assertEqual(result.weekly_pnl_pct, .25)
        self.assertEqual(self.ledger.summary()['completed'], 0)

    def test_utc_week_boundary_excludes_previous_sunday_loss(self):
        tid = self.trade()
        with self.ledger.db:
            self.ledger.db.execute("UPDATE trades SET status='LOSS',opened_utc=?,closed_utc=?,pnl_r=-10,exit_price=90,mfe_r=0,mae_r=10 WHERE id=?",
                ('2026-10-04T20:00:00+00:00', '2026-10-04T22:00:00+00:00', tid))
        result = self.guard(datetime(2026, 10, 5, 6, tzinfo=timezone(timedelta(hours=5))))
        self.assertTrue(result.allowed)
        self.assertEqual(result.weekly_pnl_pct, 0)

    def test_future_and_reversed_stored_timestamps_fail_closed(self):
        tid = self.trade()
        for opened, closed in [(self.now+timedelta(days=1), None),
                               (self.now-timedelta(hours=2), self.now-timedelta(hours=3))]:
            with self.ledger.db:
                self.ledger.db.execute('UPDATE trades SET opened_utc=?,closed_utc=?,status=?,pnl_r=? WHERE id=?',
                    (opened.isoformat(), closed.isoformat() if closed else None,
                     'LOSS' if closed else 'OPEN', -1 if closed else None, tid))
            self.assertFalse(self.guard().allowed)

    def test_summary_rejects_corrupt_sign_before_aggregation(self):
        tid = self.trade()
        with self.ledger.db:
            self.ledger.db.execute("UPDATE trades SET status='WIN',pnl_r=-1 WHERE id=?", (tid,))
        with self.assertRaisesRegex(ValueError, 'completed trade'):
            self.ledger.summary()

    def test_corrupt_excursions_quarantine_and_block_portfolio(self):
        tid = self.trade()
        with self.ledger.db:
            self.ledger.db.execute("UPDATE trades SET mfe_r='bad' WHERE id=?", (tid,))
        TradeChecker(self.ledger).check_tick({'bid': 100, 'ask': 101}, self.now)
        self.assertEqual(self.row(tid)['status'], 'ERROR')
        result = self.guard()
        self.assertFalse(result.allowed)
        self.assertIn('reconciliation', result.reason)

    def test_monitor_persists_provided_timestamp_and_preserves_excursions(self):
        tid = self.trade()
        checker = TradeChecker(self.ledger)
        checker.check_tick({'bid': 101, 'ask': 101.1}, self.now)
        checker.check_tick({'bid': 100.5, 'ask': 100.6}, self.now+timedelta(seconds=1))
        self.assertEqual(self.row(tid)['mfe_r'], 1)
        first = self.ledger.db.execute('SELECT checked_utc FROM trade_checks ORDER BY id LIMIT 1').fetchone()[0]
        self.assertEqual(datetime.fromisoformat(first), self.now)

    def test_cross_connection_terminal_close_is_exactly_once(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        tid = self.trade()
        barrier = threading.Barrier(4)
        def close(i):
            ledger = TradeLedger(self.ledger.path)
            try:
                barrier.wait(timeout=5)
                if i % 2:
                    return ledger.close_trade(tid, 'WIN', 102, 2, 'TARGET')
                return ledger.close_trade(tid, 'LOSS', 95, -5, 'STOP')
            finally:
                ledger.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(close, range(4)))
        self.assertEqual(sum(results), 1)
        count = self.ledger.db.execute('SELECT COUNT(*) FROM trade_checks WHERE trade_id=?', (tid,)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_cross_connection_admission_enforces_open_trade_limit(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        inputs = []
        for i in range(4):
            p = SimpleNamespace(signal='BUY', timeframe='M15', timestamp=self.now,
                name=f'admit-{i}', confidence=80, _grade='A', entry=100, stop_loss=99, take_profit=102)
            plan = SimpleNamespace(approved=True, reason='test', entry=100,
                stop_loss=99, take_profit=102, lots=.1, risk_amount=1, risk_pct=.5)
            inputs.append((self.ledger.record_signal('BTCUSD', p, plan, {}), p, plan))
        barrier = threading.Barrier(4)
        def admit(args):
            sid, p, plan = args
            ledger = TradeLedger(self.ledger.path)
            try:
                guard = PortfolioRiskGuard(ledger, PortfolioRiskConfig(max_open_trades=1))
                barrier.wait(timeout=5)
                return guard.admit_paper_trade(sid, 'BTCUSD', p, plan)
            finally:
                ledger.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(admit, inputs))
        self.assertEqual(sum(tid is not None for tid, _ in results), 1)
        self.assertEqual(len(self.ledger.open_trades()), 1)

    def test_scanner_uses_atomic_admission_before_alerts(self):
        source = Path('scanner.py').read_text()
        self.assertIn('self.portfolio_risk.admit_paper_trade(', source)
        self.assertNotIn('self.ledger.open_paper_trade(', source)
        self.assertLess(source.index('self.portfolio_risk.admit_paper_trade('), source.index('                                fire_alert('))

    def test_risk_manager_bad_numeric_config_is_blocked_not_exception(self):
        p = SimpleNamespace(signal='BUY', _grade='A', entry=100, stop_loss=99, take_profit=103, rr=3)
        for value in [True, None, 'bad']:
            manager = RiskManager(RiskConfig(max_spread_bps=value), Path(self.tmp.name)/'risk.json')
            plan = manager.build_plan(p, symbol='BTCUSD', equity=10000, spread=0, symbol_spec={})
            self.assertFalse(plan.approved)
            self.assertIn('finite numbers', plan.reason)

    def test_risk_precision_is_not_rounded_to_zero(self):
        p = SimpleNamespace(signal='BUY', _grade='A', entry=100, stop_loss=99, take_profit=103, rr=3)
        spec = {'trade_tick_size': 1, 'trade_tick_value_loss': 1,
                'volume_min': .0001, 'volume_max': .0001, 'volume_step': .0001}
        manager = RiskManager(RiskConfig(), Path(self.tmp.name)/'risk.json')
        plan = manager.build_plan(p, symbol='BTCUSD', equity=10000, spread=0, symbol_spec=spec)
        self.assertTrue(plan.approved)
        self.assertGreater(plan.risk_amount, 0)
        self.assertGreater(plan.risk_pct, 0)

    def test_failed_admission_rolls_back_and_releases_sqlite_reservation(self):
        p = SimpleNamespace(signal='BUY', timeframe='M15', name='missing',
                            timestamp=self.now, entry=100, stop_loss=99, take_profit=102)
        plan = SimpleNamespace(approved=True, entry=100, stop_loss=99,
                               take_profit=102, risk_pct=.5, lots=.1, risk_amount=1)
        import sqlite3
        guard = PortfolioRiskGuard(self.ledger)
        with self.assertRaises(ValueError):
            guard.admit_paper_trade('not-recorded', 'BTCUSD', p, plan)
        self.assertFalse(self.ledger.db.in_transaction)
        self.assertEqual(len(self.ledger.open_trades()), 0)
