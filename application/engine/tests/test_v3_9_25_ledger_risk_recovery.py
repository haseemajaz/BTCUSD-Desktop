"""Regression probes for persisted paper outcomes and risk recovery."""
import copy
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from trade_ledger import TradeLedger
from trade_checker import TradeChecker
from portfolio_risk import PortfolioRiskGuard, PortfolioRiskConfig
from risk_manager import RiskManager, RiskConfig

class LedgerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
        self.now=datetime.now(timezone.utc)
    def trade(self,name='probe'):
        p=NS(timeframe='M15',timestamp=self.now,name=name,signal='BUY',confidence=80,entry=100.,stop_loss=99.,take_profit=102.)
        plan=NS(approved=True,reason='approved',entry=100.,stop_loss=99.,take_profit=102.,lots=.01,risk_amount=1.,risk_pct=.5)
        sid=self.ledger.record_signal('BTCUSD',p,plan,{})
        tid=self.ledger.open_paper_trade(sid,'BTCUSD',p,plan)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',((self.now-timedelta(hours=1)).isoformat(),tid))
        return tid
    def status(self,tid):return self.ledger.db.execute('SELECT status FROM trades WHERE id=?',(tid,)).fetchone()[0]
    def guard(self):return PortfolioRiskGuard(self.ledger,PortfolioRiskConfig(max_trades_per_session=20)).evaluate(NS(approved=True,risk_pct=.5),self.now+timedelta(seconds=2))
    def win(self):
        tid=self.trade();self.ledger.close_trade(tid,'WIN',102.,2.,'TARGET',checked_at=self.now);return tid
    def test_corrupt_check_time_quarantined_without_stopping_other_trade(self):
        bad=self.trade('bad');good=self.trade('good')
        self.ledger.update_check(bad,100.,0.,0.,'MONITOR',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute("UPDATE trade_checks SET checked_utc='bad' WHERE trade_id=?",(bad,))
        TradeChecker(self.ledger).check_tick({'bid':102.,'ask':102.1},self.now+timedelta(seconds=1))
        self.assertEqual(self.status(bad),'ERROR');self.assertEqual(self.status(good),'WIN')
    def test_missing_excursion_not_silently_zeroed(self):
        tid=self.trade()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET mfe_r=NULL WHERE id=?',(tid,))
        TradeChecker(self.ledger).check_tick({'bid':100.,'ask':100.1},self.now)
        self.assertEqual(self.status(tid),'ERROR')
    def test_check_before_open_time_ignored_not_quarantined(self):
        tid=self.trade();TradeChecker(self.ledger).check_tick({'bid':95.,'ask':96.},self.now-timedelta(hours=2))
        self.assertEqual(self.status(tid),'OPEN')
    def test_check_history_before_trade_open_quarantined(self):
        tid=self.trade();self.ledger.update_check(tid,100.,0.,0.,'MONITOR',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trade_checks SET checked_utc=? WHERE trade_id=?',((self.now-timedelta(hours=2)).isoformat(),tid))
        TradeChecker(self.ledger).check_tick({'bid':100.,'ask':100.1},self.now+timedelta(seconds=1))
        self.assertEqual(self.status(tid),'ERROR')
    def test_boolean_monitor_values_rejected(self):
        tid=self.trade()
        for price,mfe,mae in ((True,0.,0.),(100.,True,0.),(100.,0.,True)):
            with self.subTest(values=(price,mfe,mae)),self.assertRaises(ValueError):self.ledger.update_check(tid,price,mfe,mae,'MONITOR')
    def test_boolean_close_return_rejected(self):
        tid=self.trade()
        with self.assertRaises(ValueError):self.ledger.close_trade(tid,'WIN',101.,True,'PROBE')
    def test_boolean_close_price_rejected(self):
        tid=self.trade()
        with self.assertRaises(ValueError):self.ledger.close_trade(tid,'LOSS',True,-99.,'PROBE')
    def test_numeric_string_checker_quote_rejected(self):
        with self.assertRaises(ValueError):TradeChecker(self.ledger).check_tick({'bid':'100','ask':'101'},self.now)
    def test_summary_rejects_coherent_sign_but_wrong_return(self):
        tid=self.win()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET pnl_r=5 WHERE id=?',(tid,))
        with self.assertRaises(ValueError):self.ledger.summary()
    def test_portfolio_rejects_coherent_sign_but_wrong_return(self):
        tid=self.win()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET pnl_r=5 WHERE id=?',(tid,))
        self.assertFalse(self.guard().allowed)
    def test_summary_rejects_naive_close_time(self):
        tid=self.win()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET closed_utc=? WHERE id=?',(self.now.replace(tzinfo=None).isoformat(),tid))
        with self.assertRaises(ValueError):self.ledger.summary()
    def test_summary_validates_excluded_expiry_records(self):
        tid=self.trade();self.ledger.close_trade(tid,'EXPIRED',100.,0.,'EXPIRED',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET pnl_r=10 WHERE id=?',(tid,))
        with self.assertRaises(ValueError):self.ledger.summary()
    def test_portfolio_rejects_corrupt_open_geometry(self):
        tid=self.trade()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET stop_loss=110 WHERE id=?',(tid,))
        self.assertFalse(self.guard().allowed)
    def test_summary_rejects_missing_terminal_excursions(self):
        tid=self.win()
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET mfe_r=0 WHERE id=?',(tid,))
        with self.assertRaises(ValueError):self.ledger.summary()

class RiskRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'risk.json';self.manager=RiskManager(RiskConfig(),self.path)
        self.p=NS(signal='BUY',_grade='A',entry=100.,stop_loss=99.,take_profit=103.,rr=3.)
        self.spec={'trade_tick_size':1.,'trade_tick_value_loss':1.,'volume_min':.01,'volume_max':100.,'volume_step':.01}
    def build(self,equity=10000.):return self.manager.build_plan(self.p,symbol='BTCUSD',equity=equity,spread=0.,symbol_spec=self.spec)
    def write(self,**updates):
        d=json.loads(self.path.read_text());d.update(updates);self.path.write_text(json.dumps(d))
    def test_disappeared_known_anchor_does_not_reset_daily_loss(self):
        self.assertTrue(self.build().approved);self.path.unlink();result=self.build(9500.)
        self.assertFalse(result.approved);self.assertFalse(self.path.exists())
    def test_replaced_known_anchor_is_rejected(self):
        self.assertTrue(self.build().approved);self.write(day_start_equity=9500.)
        self.assertFalse(self.build(9500.).approved)
    def test_rolled_back_known_day_is_rejected(self):
        self.assertTrue(self.build().approved);self.write(day=(datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat(),day_start_equity=9500.)
        self.assertFalse(self.build(9500.).approved)
    def test_malformed_state_does_not_erase_known_anchor(self):
        self.assertTrue(self.build().approved);original=json.loads(self.path.read_text());self.path.write_text('{')
        self.assertFalse(self.build(9500.).approved)
        original['day_start_equity']=9500.;self.path.write_text(json.dumps(original));self.assertFalse(self.build(9500.).approved)
    def test_datetime_is_not_valid_daily_key(self):
        self.build();self.write(day=datetime.now(timezone.utc).isoformat())
        fresh=RiskManager(RiskConfig(),self.path);self.assertFalse(fresh.build_plan(self.p,symbol='BTCUSD',equity=10000,spread=0,symbol_spec=self.spec).approved)
    def test_invalid_update_time_rejected(self):
        self.build();self.write(updated_utc='not-a-time');self.assertFalse(self.build().approved)
    def test_naive_update_time_rejected(self):
        self.build();self.write(updated_utc=datetime.now().isoformat());self.assertFalse(self.build().approved)
    def test_future_update_time_rejected(self):
        self.build();self.write(updated_utc=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat());self.assertFalse(self.build().approved)
    def test_rejected_plan_is_strict_json_serializable(self):
        self.p.entry=float('nan');result=self.build();self.assertFalse(result.approved)
        json.dumps(result.to_dict(),allow_nan=False)
    def test_overflowed_ratio_rejection_is_strict_json(self):
        self.p.entry=1.;self.p.stop_loss=math.nextafter(1.,0.);self.p.take_profit=1e308;self.p.rr=3.
        result=self.build();self.assertFalse(result.approved);json.dumps(result.to_dict(),allow_nan=False)
    def test_approved_plan_risk_percentage_cannot_underflow_to_zero(self):
        self.manager=RiskManager(RiskConfig(risk_pct=1e-300),self.path)
        self.spec.update(trade_tick_value_loss=1e-200,volume_min=1e-8,volume_max=1e-8,volume_step=1e-8)
        result=self.build(1e308);self.assertFalse(result.approved)
    def test_boolean_setup_atr_rejected(self):
        self.p.setup_atr=True;self.assertFalse(self.build().approved)

class AdditionalRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'risk.json';self.manager=RiskManager(RiskConfig(),self.path)
        self.p=NS(signal='BUY',_grade='A',entry=100.,stop_loss=99.,take_profit=103.,rr=3.)
        self.spec={'trade_tick_size':1.,'trade_tick_value_loss':1.,'volume_min':.01,'volume_max':100.,'volume_step':.01}
    def build(self,equity=10000.):return self.manager.build_plan(self.p,symbol='BTCUSD',equity=equity,spread=0.,symbol_spec=self.spec)
    def test_restored_original_anchor_recovers_without_forgetting_daily_loss(self):
        self.build();original=self.path.read_text();self.path.write_text('{')
        self.assertFalse(self.build().approved);self.path.write_text(original)
        self.assertFalse(self.build(9500.).approved);self.assertTrue(self.build().approved)
    def test_new_manager_without_known_history_accepts_valid_legacy_state(self):
        self.path.write_text(json.dumps({'day':datetime.now(timezone.utc).date().isoformat(),'day_start_equity':10000.}))
        self.manager=RiskManager(RiskConfig(),self.path)
        self.assertFalse(self.build(9500.).approved);self.assertTrue(self.build().approved)
    def test_genuine_day_rollover_creates_new_anchor(self):
        from unittest.mock import patch
        self.assertTrue(self.build().approved);today=datetime.now(timezone.utc)
        class Tomorrow(datetime):
            @classmethod
            def now(cls,tz=None):return (today+timedelta(days=1)).astimezone(tz) if tz else (today+timedelta(days=1)).replace(tzinfo=None)
        with patch('risk_manager.datetime',Tomorrow):self.assertTrue(self.build(9500.).approved)
        self.assertEqual(json.loads(self.path.read_text())['day_start_equity'],9500.)
    def test_oversized_integer_price_returns_serializable_blocked_plan(self):
        self.p.entry=10**1000;result=self.build();self.assertFalse(result.approved);json.dumps(result.to_dict(),allow_nan=False)
    def test_valid_plan_remains_positive_and_strict_json(self):
        result=self.build();self.assertTrue(result.approved);self.assertGreater(result.risk_pct,0);json.dumps(result.to_dict(),allow_nan=False)
    def test_failed_anchor_write_does_not_approve_or_claim_persisted_anchor(self):
        from unittest.mock import patch
        with patch('risk_manager.atomic_json_write',side_effect=OSError('injected disk failure')):
            with self.assertRaises(OSError):self.build()
        self.assertIsNone(self.manager._known_anchor);self.assertFalse(self.path.exists())
        self.assertTrue(self.build().approved)
    def test_invalid_update_date_cannot_be_used_as_trusted_anchor(self):
        self.build();data=json.loads(self.path.read_text());data['updated_utc']=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat();self.path.write_text(json.dumps(data))
        self.assertFalse(self.build().approved)

class CheckerIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
        self.now=datetime.now(timezone.utc);p=NS(timeframe='M15',timestamp=self.now,name='probe',signal='SELL',confidence=80,entry=100.,stop_loss=101.,take_profit=98.)
        plan=NS(approved=True,reason='approved',entry=100.,stop_loss=101.,take_profit=98.,lots=.01,risk_amount=1.,risk_pct=.5)
        sid=self.ledger.record_signal('BTCUSD',p,plan,{});self.tid=self.ledger.open_paper_trade(sid,'BTCUSD',p,plan)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',((self.now-timedelta(hours=1)).isoformat(),self.tid))
    def row(self):return self.ledger.db.execute('SELECT * FROM trades WHERE id=?',(self.tid,)).fetchone()
    def test_database_errors_propagate_without_inventing_error_outcome(self):
        import sqlite3
        from unittest.mock import patch
        with patch.object(self.ledger,'update_check',side_effect=sqlite3.OperationalError('disk unavailable')):
            with self.assertRaises(sqlite3.OperationalError):TradeChecker(self.ledger).check_tick({'bid':99.9,'ask':100.},self.now)
        self.assertEqual(self.row()['status'],'OPEN')
    def test_stale_check_after_newer_check_is_ignored(self):
        checker=TradeChecker(self.ledger);checker.check_tick({'bid':99.4,'ask':99.5},self.now)
        checker.check_tick({'bid':103.,'ask':104.},self.now-timedelta(seconds=1))
        self.assertEqual(self.row()['status'],'OPEN');self.assertEqual(self.row()['mfe_r'],.5)
    def test_valid_sell_stop_gap_and_target_cap_remain_coherent(self):
        TradeChecker(self.ledger).check_tick({'bid':104.,'ask':105.},self.now)
        row=self.row();self.assertEqual(row['pnl_r'],-5);self.assertEqual(row['mae_r'],5)
        self.assertEqual(self.ledger.summary()['total_r'],-5)
    def test_error_quarantine_is_not_realized_profit_and_blocks_admission(self):
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET mae_r=NULL WHERE id=?',(self.tid,))
        TradeChecker(self.ledger).check_tick({'bid':99.9,'ask':100.},self.now)
        row=self.row();self.assertEqual(row['status'],'ERROR');self.assertEqual(row['pnl_r'],0)
        self.assertEqual(self.ledger.summary()['completed'],0)
        result=PortfolioRiskGuard(self.ledger).evaluate(NS(approved=True,risk_pct=.5),self.now+timedelta(seconds=1))
        self.assertFalse(result.allowed);self.assertIn('reconciliation',result.reason)
    def test_corrupt_monitor_excursions_cannot_be_silently_repaired(self):
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET mfe_r=NULL WHERE id=?',(self.tid,))
        with self.assertRaises(ValueError):self.ledger.update_check(self.tid,100.,0.,0.,'MONITOR',checked_at=self.now)
        self.assertIsNone(self.row()['mfe_r'])
    def test_summary_rejects_future_completed_timestamp(self):
        self.ledger.close_trade(self.tid,'WIN',98.,2.,'TARGET',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET closed_utc=? WHERE id=?',((self.now+timedelta(days=1)).isoformat(),self.tid))
        with self.assertRaises(ValueError):self.ledger.summary()
    def test_summary_aggregates_the_validated_snapshot_not_a_second_read(self):
        self.ledger.close_trade(self.tid,'WIN',98.,2.,'TARGET',checked_at=self.now)
        original=self.ledger.db;tid=self.tid
        class Connection:
            def __getattr__(self,name):return getattr(original,name)
            def execute(self,sql,*args):
                cursor=original.execute(sql,*args)
                if sql.startswith('SELECT * FROM trades'):
                    rows=cursor.fetchall()
                    original.execute('UPDATE trades SET pnl_r=9 WHERE id=?',(tid,));original.commit()
                    return NS(fetchall=lambda:rows)
                return cursor
        self.ledger.db=Connection()
        try:self.assertEqual(self.ledger.summary()['total_r'],2.)
        finally:self.ledger.db=original
        with self.assertRaises(ValueError):self.ledger.summary()
