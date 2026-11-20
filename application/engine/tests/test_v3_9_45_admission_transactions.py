"""Caller-owned transaction and paper-entry linkage boundary regressions."""
import copy,sqlite3,tempfile,unittest
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from trade_ledger import TradeLedger
from portfolio_risk import PortfolioRiskGuard

class AdmissionTransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'ledger.db';self.l=TradeLedger(self.path);self.addCleanup(self.l.close)
        self.p=NS(signal='BUY',timeframe='M1',timestamp=datetime.now(timezone.utc)-timedelta(minutes=1),name='probe',confidence=85.,_grade='A',entry=100.,stop_loss=99.,take_profit=103.)
        self.plan=NS(approved=True,reason='test',symbol='BTCUSD',side='BUY',entry=100.,stop_loss=99.,take_profit=103.,lots=.1,risk_amount=1.,risk_pct=.01)
    def signal(self):return self.l.record_signal('BTCUSD',self.p,self.plan,{})
    def open(self,sid=None):return self.l.open_paper_trade(sid or self.signal(),'BTCUSD',self.p,self.plan)
    def count(self,table):return self.l.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
    def test_open_preserves_caller_transaction_and_rollback(self):
        sid=self.signal();self.l.db.execute('BEGIN IMMEDIATE');self.open(sid);self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.count('trades'),0)
    def test_signal_write_preserves_caller_transaction(self):
        self.l.db.execute('BEGIN IMMEDIATE');self.signal();self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.count('signals'),0)
    def test_check_write_preserves_caller_transaction(self):
        tid=self.open();self.l.db.execute('BEGIN IMMEDIATE');self.l.update_check(tid,100.5,0,0,'MONITOR');self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.count('trade_checks'),0)
    def test_close_preserves_caller_transaction(self):
        tid=self.open();self.l.db.execute('BEGIN IMMEDIATE');self.l.close_trade(tid,'WIN',103,3,'TARGET');self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.l.db.execute('SELECT status FROM trades').fetchone()[0],'OPEN')
    def test_event_write_preserves_caller_transaction(self):
        tid=self.open();self.l.db.execute('BEGIN IMMEDIATE');self.l.add_event_once(tid,'NOTE','test');self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.count('trade_events'),0)
    def test_candle_write_preserves_caller_transaction(self):
        opened=datetime.now(timezone.utc)-timedelta(minutes=2);self.l.db.execute('BEGIN IMMEDIATE');self.l.record_candle('BTCUSD','M1',opened,opened+timedelta(minutes=1),{'Open':100.,'High':102.,'Low':99.,'Close':101.,'Volume':10.},[]);self.assertTrue(self.l.db.in_transaction);self.l.db.rollback();self.assertEqual(self.count('candles'),0)
    def test_helper_failure_does_not_rollback_unrelated_caller_work(self):
        self.l.db.executescript("CREATE TABLE markers(x TEXT); CREATE TRIGGER reject_signal BEFORE INSERT ON signals BEGIN SELECT RAISE(ABORT,'injected'); END;")
        self.l.db.execute('BEGIN IMMEDIATE');self.l.db.execute("INSERT INTO markers VALUES ('keep')")
        with self.assertRaises(sqlite3.IntegrityError):self.signal()
        self.assertTrue(self.l.db.in_transaction);self.assertEqual(self.count('markers'),1);self.assertEqual(self.count('signals'),0);self.l.db.commit()
    def test_post_insert_admission_failure_is_not_durable(self):
        sid=self.signal();original=self.l.open_paper_trade
        def fail(*args):original(*args);raise RuntimeError('after insert')
        with patch.object(self.l,'open_paper_trade',side_effect=fail),self.assertRaisesRegex(RuntimeError,'after insert'):PortfolioRiskGuard(self.l).admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.assertEqual(self.count('trades'),0);self.assertFalse(self.l.db.in_transaction)
    def test_fatal_entry_callback_releases_admission_transaction(self):
        sid=self.signal()
        def fail():raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):PortfolioRiskGuard(self.l).admit_paper_trade(sid,'BTCUSD',self.p,self.plan,entry_check=fail)
        self.assertFalse(self.l.db.in_transaction);self.assertEqual(self.count('trades'),0)
    def test_plan_prices_must_match_pattern(self):
        sid=self.signal();bad=copy.copy(self.plan);bad.entry=101.;bad.stop_loss=100.;bad.take_profit=104.
        with self.assertRaises(ValueError):self.l.open_paper_trade(sid,'BTCUSD',self.p,bad)
        self.assertEqual(self.count('trades'),0)
    def test_stored_signal_prices_cannot_disagree_with_admission(self):
        sid=self.signal();self.l.db.execute('UPDATE signals SET entry=101,stop_loss=100,take_profit=104');self.l.db.commit()
        with self.assertRaises(ValueError):self.open(sid)
        self.assertEqual(self.count('trades'),0)
    def test_signal_timestamp_cannot_follow_opening_time(self):
        self.p.timestamp=datetime.now(timezone.utc)+timedelta(days=1);sid=self.signal()
        with self.assertRaises(ValueError):self.open(sid)
        self.assertEqual(self.count('trades'),0)
    def test_stored_creation_time_cannot_follow_opening(self):
        sid=self.signal();self.l.db.execute('UPDATE signals SET created_utc=?',((datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),));self.l.db.commit()
        with self.assertRaises(ValueError):self.open(sid)
    def test_naive_stored_creation_time_blocks_admission(self):
        sid=self.signal();self.l.db.execute("UPDATE signals SET created_utc='2025-01-01T00:00:00'");self.l.db.commit()
        with self.assertRaises(ValueError):self.open(sid)
    def test_standalone_open_commits_for_independent_reader(self):
        self.open()
        with closing(sqlite3.connect(self.path)) as other:self.assertEqual(other.execute('SELECT COUNT(*) FROM trades').fetchone()[0],1)
        self.assertFalse(self.l.db.in_transaction)
    def test_caller_commit_controls_external_visibility(self):
        sid=self.signal();self.l.db.execute('BEGIN IMMEDIATE');self.open(sid)
        with closing(sqlite3.connect(self.path)) as other:self.assertEqual(other.execute('SELECT COUNT(*) FROM trades').fetchone()[0],0)
        self.l.db.commit()
        with closing(sqlite3.connect(self.path)) as other:self.assertEqual(other.execute('SELECT COUNT(*) FROM trades').fetchone()[0],1)
    def test_duplicate_admission_does_not_commit_caller(self):
        sid=self.signal();self.open(sid);self.l.db.execute('BEGIN IMMEDIATE');self.assertIsNone(self.open(sid));self.assertTrue(self.l.db.in_transaction);self.l.db.rollback()
    def test_blocked_plan_does_not_touch_caller_transaction(self):
        sid=self.signal();self.plan.approved=False;self.l.db.execute('BEGIN IMMEDIATE');self.assertIsNone(self.open(sid));self.assertTrue(self.l.db.in_transaction);self.l.db.rollback()
    def test_unknown_signal_failure_preserves_caller_transaction(self):
        sid=self.l.make_signal_id('BTCUSD',self.p);self.l.db.execute('BEGIN IMMEDIATE')
        with self.assertRaises(ValueError):self.open(sid)
        self.assertTrue(self.l.db.in_transaction);self.l.db.rollback()
    def test_nonfinite_stored_geometry_is_not_repaired_or_admitted(self):
        sid=self.signal();self.l.db.execute('UPDATE signals SET entry=?',(float('inf'),));self.l.db.commit()
        with self.assertRaises(ValueError):self.open(sid)
        self.assertEqual(self.count('trades'),0);self.assertEqual(self.l.db.execute('SELECT entry FROM signals').fetchone()[0],float('inf'))
    def test_same_id_changed_geometry_cannot_hide_behind_insert_ignore(self):
        sid=self.signal();self.p.entry=101.;self.p.stop_loss=100.;self.p.take_profit=104.;self.plan.entry=101.;self.plan.stop_loss=100.;self.plan.take_profit=104.;self.assertEqual(self.signal(),sid)
        with self.assertRaises(ValueError):self.open(sid)
        self.assertEqual(self.count('trades'),0)
    def test_offset_timestamp_keeps_existing_identity_and_admits(self):
        sid=self.signal();self.p.timestamp=self.p.timestamp.astimezone(timezone(timedelta(hours=5)));self.assertIsNotNone(self.open(sid))
    def test_valid_sell_geometry_admits(self):
        self.p.signal='SELL';self.p.stop_loss=101.;self.p.take_profit=97.;self.plan.side='SELL';self.plan.stop_loss=101.;self.plan.take_profit=97.;self.assertIsNotNone(self.open())
    def test_session_and_open_time_share_one_captured_clock(self):
        self.p.timestamp=datetime(2025,1,1,tzinfo=timezone.utc);clock='2025-01-02T06:59:59.999999+00:00'
        with patch('trade_ledger.utc_now',return_value=clock):sid=self.signal()
        with patch('trade_ledger.utc_now',return_value=clock) as now:self.open(sid)
        row=self.l.db.execute('SELECT * FROM trades').fetchone();self.assertEqual(row['opened_utc'],clock);self.assertEqual(row['session'],'ASIA');self.assertEqual(now.call_count,1)
    def test_stored_initial_approval_is_not_substituted_for_current_plan(self):
        self.plan.approved=False;sid=self.signal();self.plan.approved=True;self.assertIsNotNone(self.open(sid))
    def test_fatal_post_insert_failure_rolls_back_admission(self):
        sid=self.signal();original=self.l.open_paper_trade
        def fail(*args):original(*args);raise SystemExit('after insert')
        with patch.object(self.l,'open_paper_trade',side_effect=fail),self.assertRaises(SystemExit):PortfolioRiskGuard(self.l).admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
        self.assertEqual(self.count('trades'),0);self.assertFalse(self.l.db.in_transaction)
    def test_fatal_helper_failure_rolls_back_own_transaction(self):
        with patch('trade_ledger.utc_now',side_effect=KeyboardInterrupt()),self.assertRaises(KeyboardInterrupt):self.signal()
        self.assertEqual(self.count('signals'),0);self.assertFalse(self.l.db.in_transaction)
    def test_successful_portfolio_admission_commits_once_and_deduplicates(self):
        sid=self.signal();guard=PortfolioRiskGuard(self.l);tid,d=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan);self.assertIsNotNone(tid);self.assertTrue(d.allowed);tid,d=guard.admit_paper_trade(sid,'BTCUSD',self.p,self.plan);self.assertIsNone(tid);self.assertFalse(d.allowed);self.assertEqual(self.count('trades'),1)
    def test_standalone_commit_failure_rolls_back_before_acknowledgement(self):
        sid=self.signal();real=self.l.db
        class Proxy:
            def __getattr__(self,k):return getattr(real,k)
            def commit(self):raise sqlite3.OperationalError('before commit')
        self.l.db=Proxy()
        try:
            with self.assertRaisesRegex(sqlite3.OperationalError,'before commit'):self.open(sid)
            self.assertEqual(self.count('trades'),0);self.assertFalse(real.in_transaction)
        finally:self.l.db=real
    def test_nested_savepoint_release_failure_rolls_back_local_work(self):
        sid=self.signal();real=self.l.db;real.execute('BEGIN IMMEDIATE');failed=[]
        class Proxy:
            def __getattr__(self,k):return getattr(real,k)
            def execute(self,sql,*args):
                if sql.startswith('RELEASE SAVEPOINT') and not failed:failed.append(True);raise sqlite3.OperationalError('release')
                return real.execute(sql,*args)
        self.l.db=Proxy()
        try:
            with self.assertRaisesRegex(sqlite3.OperationalError,'release'):self.open(sid)
            self.assertTrue(real.in_transaction);self.assertEqual(self.count('trades'),0)
        finally:self.l.db=real;real.rollback()
    def test_rollback_failure_preserves_primary_exception_and_reports_note(self):
        self.l.db.executescript("CREATE TRIGGER reject_signal BEFORE INSERT ON signals BEGIN SELECT RAISE(ABORT,'primary'); END;");real=self.l.db
        class Proxy:
            def __getattr__(self,k):return getattr(real,k)
            def rollback(self):raise OSError('rollback failed')
        self.l.db=Proxy()
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError,'primary') as caught:self.signal()
            self.assertTrue(any('cleanup failed' in n for n in caught.exception.__notes__))
        finally:self.l.db=real;real.rollback()
    def test_portfolio_commit_failure_does_not_leave_durable_trade(self):
        sid=self.signal();real=self.l.db
        class Proxy:
            def __getattr__(self,k):return getattr(real,k)
            def commit(self):raise sqlite3.OperationalError('portfolio commit')
        self.l.db=Proxy()
        try:
            with self.assertRaisesRegex(sqlite3.OperationalError,'portfolio commit'):PortfolioRiskGuard(self.l).admit_paper_trade(sid,'BTCUSD',self.p,self.plan)
            self.assertEqual(self.count('trades'),0);self.assertFalse(real.in_transaction)
        finally:self.l.db=real
