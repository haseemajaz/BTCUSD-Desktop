import io
import ast
import sys
import math
import tempfile
import unittest
from contextlib import redirect_stdout, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from trade_ledger import TradeLedger, validate_paper_record
from trade_checker import TradeChecker
# Execute the exact scanner class AST without importing Windows-only MT5.
# Runtime resources are supplied by tests; no broker methods are substituted.
_tree=ast.parse((Path(__file__).resolve().parents[1]/'scanner.py').read_text())
_class=next(n for n in _tree.body if isinstance(n,ast.ClassDef) and n.name=='BTCUSDScanner')
_env={'sys':sys,'__name__':'scanner_under_test'}
exec(compile(ast.Module(body=[_class],type_ignores=[]),'scanner.py','exec'),_env)
BTCUSDScanner=_env['BTCUSDScanner']

class LedgerBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
        self.now=datetime.now(timezone.utc);self.tid=self.trade()
    def trade(self,side='BUY',name='probe'):
        p=NS(timeframe='M15',timestamp=self.now,name=name,signal=side,confidence=80.,entry=100.,stop_loss=99. if side=='BUY' else 101.,take_profit=102. if side=='BUY' else 98.)
        plan=NS(approved=True,reason='approved',entry=p.entry,stop_loss=p.stop_loss,take_profit=p.take_profit,lots=.01,risk_amount=1.,risk_pct=.5)
        sid=self.ledger.record_signal('BTCUSD',p,plan,{});tid=self.ledger.open_paper_trade(sid,'BTCUSD',p,plan)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',((self.now-timedelta(hours=1)).isoformat(),tid))
        return tid
    def row(self,tid=None):return dict(self.ledger.db.execute('SELECT * FROM trades WHERE id=?',(self.tid if tid is None else tid,)).fetchone())
    def count(self,table):return self.ledger.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
    def test_boolean_id_cannot_update_trade_one(self):
        with self.assertRaises(ValueError):self.ledger.update_check(True,100,0,0,'MONITOR',checked_at=self.now)
        self.assertEqual(self.count('trade_checks'),0)
    def test_boolean_id_cannot_close_trade_one(self):
        with self.assertRaises(ValueError):self.ledger.close_trade(True,'EXPIRED',100,0,'EXPIRED',checked_at=self.now)
        self.assertEqual(self.row()['status'],'OPEN')
    def test_boolean_id_cannot_inspect_trade_one(self):
        with self.assertRaises(ValueError):self.ledger.can_check_trade(True,self.now)
    def test_boolean_id_cannot_add_event_to_trade_one(self):
        with self.assertRaises(ValueError):self.ledger.add_event_once(True,'PROBE','text')
        self.assertEqual(self.count('trade_events'),0)
    def test_other_invalid_ids_rejected_before_sql(self):
        for value in (1.,'1',None,0,-1,10**400):
            calls=[lambda:self.ledger.update_check(value,100,0,0,'MONITOR',checked_at=self.now),lambda:self.ledger.close_trade(value,'EXPIRED',100,0,'EXPIRED',checked_at=self.now),lambda:self.ledger.can_check_trade(value,self.now),lambda:self.ledger.add_event_once(value,'PROBE','text')]
            for number,call in enumerate(calls):
                with self.subTest(value=str(value)[:20],method=number),self.assertRaises(ValueError):call()
    def test_can_check_validates_naive_time(self):
        with self.assertRaises(ValueError):self.ledger.can_check_trade(self.tid,self.now.replace(tzinfo=None))
    def test_can_check_validates_unrepresentable_utc_time(self):
        when=datetime.max.replace(tzinfo=timezone(-timedelta(hours=1)))
        with self.assertRaises(ValueError):self.ledger.can_check_trade(self.tid,when)
    def test_record_validator_validates_asof_utc_range(self):
        when=datetime.max.replace(tzinfo=timezone(-timedelta(hours=1)))
        with self.assertRaises(ValueError):validate_paper_record(self.row(),as_of=when)
    def test_buy_monitor_records_observed_mfe_lower_bound(self):
        self.assertTrue(self.ledger.update_check(self.tid,101.5,0,0,'MONITOR',checked_at=self.now))
        self.assertEqual(self.row()['mfe_r'],1.5)
    def test_buy_monitor_records_observed_mae_lower_bound(self):
        self.ledger.update_check(self.tid,98.5,0,0,'MONITOR',checked_at=self.now);self.assertEqual(self.row()['mae_r'],1.5)
    def test_sell_monitor_records_observed_mfe_lower_bound(self):
        tid=self.trade('SELL','sell');self.ledger.update_check(tid,98.5,0,0,'MONITOR',checked_at=self.now)
        self.assertEqual(self.row(tid)['mfe_r'],1.5)
    def test_sell_monitor_records_observed_mae_lower_bound(self):
        tid=self.trade('SELL','sell');self.ledger.update_check(tid,101.5,0,0,'MONITOR',checked_at=self.now)
        self.assertEqual(self.row(tid)['mae_r'],1.5)
    def test_monitor_overflow_rejected_without_partial_write(self):
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET entry=1,stop_loss=?,take_profit=2 WHERE id=?',(math.nextafter(1.,0.),self.tid))
        saved=self.row()
        with self.assertRaises(ValueError):self.ledger.update_check(self.tid,1e308,0,0,'MONITOR',checked_at=self.now)
        self.assertEqual(self.row(),saved);self.assertEqual(self.count('trade_checks'),0);self.assertFalse(self.ledger.db.in_transaction)
    def test_monitor_action_requires_nonblank_text(self):
        for value in (None,False,'',{},[]):
            with self.subTest(value=value),self.assertRaises(ValueError):self.ledger.update_check(self.tid,100,0,0,value,checked_at=self.now)
    def test_monitor_details_require_text(self):
        with self.assertRaises(ValueError):self.ledger.update_check(self.tid,100,0,0,'MONITOR',details=None,checked_at=self.now)
    def test_close_reason_requires_nonblank_text(self):
        for value in (None,False,''):
            with self.subTest(value=value),self.assertRaises(ValueError):self.ledger.close_trade(self.tid,'EXPIRED',100,0,value,checked_at=self.now)
    def test_close_status_is_not_object_string_coercion(self):
        class Status:
            def __str__(self):return 'EXPIRED'
        with self.assertRaises(ValueError):self.ledger.close_trade(self.tid,Status(),100,0,'EXPIRED',checked_at=self.now)
    def test_event_identity_requires_nonblank_text(self):
        for value in (None,False,''):
            with self.subTest(value=value),self.assertRaises(ValueError):self.ledger.add_event_once(self.tid,value,'details')
    def test_event_details_require_text(self):
        with self.assertRaises(ValueError):self.ledger.add_event_once(self.tid,'PROBE',None)
    def test_valid_missing_id_remains_false(self):
        tid=2**63-1
        self.assertFalse(self.ledger.can_check_trade(tid,self.now));self.assertFalse(self.ledger.update_check(tid,100,0,0,'MONITOR',checked_at=self.now))
        self.assertFalse(self.ledger.close_trade(tid,'EXPIRED',100,0,'EXPIRED',checked_at=self.now));self.assertFalse(self.ledger.add_event_once(tid,'PROBE',''))
    def test_older_observation_still_ignored_without_mutation(self):
        self.ledger.update_check(self.tid,101,1,0,'MONITOR',checked_at=self.now);saved=self.row()
        self.assertFalse(self.ledger.update_check(self.tid,98,0,2,'MONITOR',checked_at=self.now-timedelta(seconds=1)))
        self.assertEqual(self.row(),saved)
    def test_extrema_monotonic_and_check_row_matches_trade(self):
        self.ledger.update_check(self.tid,100,2,3,'MONITOR',checked_at=self.now)
        self.ledger.update_check(self.tid,101,0,0,'MONITOR',checked_at=self.now+timedelta(seconds=1))
        r=self.row();c=self.ledger.db.execute('SELECT * FROM trade_checks ORDER BY id DESC LIMIT 1').fetchone()
        self.assertEqual((r['mfe_r'],r['mae_r']),(2,3));self.assertEqual((c['mfe_r'],c['mae_r']),(2,3))
    def test_zero_return_expiry_and_lowercase_status_preserved(self):
        self.assertTrue(self.ledger.close_trade(self.tid,'expired',100,0,'EXPIRED',checked_at=self.now));self.assertEqual(self.row()['pnl_r'],0)
    def test_event_once_semantics_preserved(self):
        self.assertTrue(self.ledger.add_event_once(self.tid,'PROBE',''));self.assertFalse(self.ledger.add_event_once(self.tid,'PROBE','again'))
    def test_exact_expiry_boundary_preserved(self):
        result=TradeChecker(self.ledger,1).check_tick({'bid':100,'ask':100.1},self.now)
        self.assertIn((self.tid,'EXPIRED'),result);self.assertEqual(self.row()['pnl_r'],0)

class ExpiryTests(unittest.TestCase):
    def test_oversized_expiry_duration_rejected(self):
        with self.assertRaises(ValueError):TradeChecker(Mock(),1e308)
    def test_subprecision_expiry_duration_rejected(self):
        with self.assertRaises(ValueError):TradeChecker(Mock(),1e-20)
    def test_mutated_expiry_rejected_before_ledger_read(self):
        for value in (True,'24',None,math.nan,math.inf,-1,0,10**400):
            ledger=Mock();ledger.open_trades.return_value=[];checker=TradeChecker(ledger);checker.expiry_hours=value
            with self.subTest(value=str(value)[:20]),self.assertRaises(ValueError):checker.check_tick({'bid':100,'ask':101})
            ledger.open_trades.assert_not_called()

class ShutdownRequestTests(unittest.TestCase):
    def scanner(self):
        s=BTCUSDScanner.__new__(BTCUSDScanner);s._running=True;s._shutdown_requested=False;s.dash=None
        s.public_data=NS(start=Mock(),stop=Mock());s.feed=NS(connect=Mock(return_value=False),disconnect=Mock());s.ledger=NS(close=Mock())
        s.cfg={'symbol':'BTCUSD','timeframes':['M15'],'htf_timeframes':['H1'],'min_confidence':72,'min_grade':'B','scan_interval':10}
        s._loop=Mock();return s
    def test_signal_handler_requests_stop_without_closing_resources(self):
        s=self.scanner()
        with redirect_stdout(io.StringIO()),patch.object(sys,'exit') as exit_fn:s._shutdown(2,None)
        s.public_data.stop.assert_not_called();s.feed.disconnect.assert_not_called();s.ledger.close.assert_not_called();exit_fn.assert_not_called()
    def test_shutdown_request_is_remembered(self):
        s=self.scanner()
        with redirect_stdout(io.StringIO()),patch.object(sys,'exit'):s._shutdown()
        self.assertFalse(s._running);self.assertTrue(s._shutdown_requested)
    def test_repeated_signal_does_not_repeat_cleanup(self):
        s=self.scanner()
        with redirect_stdout(io.StringIO()),patch.object(sys,'exit'):s._shutdown();s._shutdown()
        s.ledger.close.assert_not_called()
    def test_signal_request_does_not_close_active_sqlite_transaction(self):
        s=self.scanner()
        with tempfile.TemporaryDirectory() as td:
            ledger=TradeLedger(Path(td)/'db');s.ledger=ledger
            try:
                with redirect_stdout(io.StringIO()),patch.object(sys,'exit'):
                    with ledger.db:
                        ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('probe',?)",(datetime.now(timezone.utc).isoformat(),))
                        s._shutdown(2,None)
                self.assertEqual(ledger.db.execute('SELECT COUNT(*) FROM signals').fetchone()[0],1)
            finally:ledger.close()
    def test_stop_requested_before_start_is_not_resurrected(self):
        s=self.scanner();s._shutdown_requested=True;s._running=False
        with redirect_stdout(io.StringIO()):s.start()
        s.public_data.start.assert_not_called();s._loop.assert_not_called()

class OwnerCleanupTests(unittest.TestCase):
    scanner=ShutdownRequestTests.scanner
    def quiet(self):
        from contextlib import redirect_stderr
        return redirect_stderr(io.StringIO())
    def test_normal_return_cleans_each_resource_once(self):
        s=self.scanner()
        with redirect_stdout(io.StringIO()),self.quiet():s.start();self.assertEqual(s._cleanup(),0)
        s.public_data.stop.assert_called_once();s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()
    def test_public_stop_failure_does_not_skip_other_resources(self):
        s=self.scanner();s.public_data.stop.side_effect=OSError('stop failed')
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(SystemExit) as caught:s.start()
        self.assertEqual(caught.exception.code,1);s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()
        self.assertEqual(s._shutdown_errors[0]['component'],'public_data')
    def test_feed_disconnect_failure_does_not_skip_ledger(self):
        s=self.scanner();s.feed.disconnect.side_effect=OSError('disconnect failed')
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(SystemExit):s.start()
        s.ledger.close.assert_called_once()
    def test_ledger_close_failure_is_not_successful_exit(self):
        s=self.scanner();s.ledger.close.side_effect=OSError('close failed')
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(SystemExit) as caught:s.start()
        self.assertEqual(caught.exception.code,1)
    def test_broken_console_does_not_bypass_cleanup(self):
        s=self.scanner()
        with patch('builtins.print',side_effect=BrokenPipeError('pipe')):result=s._cleanup()
        self.assertEqual(result,1);s.public_data.stop.assert_called_once();s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()
    def test_startup_error_preserved_after_cleanup(self):
        s=self.scanner();error=ValueError('connect invalid');s.feed.connect.side_effect=error
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(ValueError) as caught:s.start()
        self.assertIs(caught.exception,error);s.public_data.stop.assert_called_once();s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()
    def test_runtime_error_preserved_after_cleanup(self):
        s=self.scanner();error=ValueError('loop invalid');s._loop.side_effect=error
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(ValueError) as caught:s.start()
        self.assertIs(caught.exception,error);s.ledger.close.assert_called_once()
    def test_cleanup_error_does_not_mask_startup_error(self):
        s=self.scanner();error=RuntimeError('startup');s.feed.connect.side_effect=error;s.public_data.stop.side_effect=OSError('stop')
        with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(RuntimeError) as caught:s.start()
        self.assertIs(caught.exception,error);self.assertEqual(s._cleanup_status,1);s.ledger.close.assert_called_once()
    def test_stop_during_connect_does_not_enter_loop(self):
        s=self.scanner()
        def connect():s._shutdown();return False
        s.feed.connect.side_effect=connect
        with redirect_stdout(io.StringIO()),self.quiet():s.start()
        s._loop.assert_not_called();s.ledger.close.assert_called_once()
    def test_stop_during_public_start_does_not_connect(self):
        s=self.scanner();s.public_data.start.side_effect=s._shutdown
        with redirect_stdout(io.StringIO()),self.quiet():s.start()
        s.feed.connect.assert_not_called();s._loop.assert_not_called();s.ledger.close.assert_called_once()
    def test_active_transaction_commits_before_owner_cleanup(self):
        import sqlite3
        s=self.scanner()
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'ledger';ledger=TradeLedger(path);s.ledger=ledger
            def run():
                with ledger.db:
                    ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('probe',?)",(datetime.now(timezone.utc).isoformat(),))
                    s._shutdown()
            s._loop.side_effect=run
            with redirect_stdout(io.StringIO()),self.quiet():s.start()
            with closing(sqlite3.connect(path)) as db, db:self.assertEqual(db.execute('SELECT COUNT(*) FROM signals').fetchone()[0],1)
    def test_active_transaction_rolls_back_before_owner_cleanup(self):
        import sqlite3
        s=self.scanner()
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'ledger';ledger=TradeLedger(path);s.ledger=ledger
            def run():
                with ledger.db:
                    ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('probe',?)",(datetime.now(timezone.utc).isoformat(),))
                    s._shutdown();raise ValueError('unwind')
            s._loop.side_effect=run
            with redirect_stdout(io.StringIO()),self.quiet(),self.assertRaises(ValueError):s.start()
            with closing(sqlite3.connect(path)) as db, db:self.assertEqual(db.execute('SELECT COUNT(*) FROM signals').fetchone()[0],0)
    @unittest.skipUnless(__import__('os').name=='posix','POSIX signal integration; native Windows remains a deployment gate')
    def test_real_sigint_and_sigterm_do_not_close_active_transaction(self):
        import subprocess,signal,textwrap
        root=Path(__file__).resolve().parents[1]
        script=textwrap.dedent('''
            import ast,sys,os,signal,sqlite3,json
            from contextlib import closing
            from pathlib import Path
            from types import SimpleNamespace as NS
            from datetime import datetime,timezone
            from trade_ledger import TradeLedger
            tree=ast.parse(Path('scanner.py').read_text())
            node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BTCUSDScanner')
            env={'sys':sys,'__name__':'scanner_signal_test'}
            exec(compile(ast.Module(body=[node],type_ignores=[]),'scanner.py','exec'),env)
            s=env['BTCUSDScanner'].__new__(env['BTCUSDScanner']);s._running=False;s._shutdown_requested=False;s.dash=None
            path=Path(sys.argv[1]);ledger=TradeLedger(path);s.ledger=ledger;closed=[]
            s.public_data=NS(start=lambda:None,stop=lambda:closed.append('public'))
            s.feed=NS(connect=lambda:False,disconnect=lambda:closed.append('feed'))
            s.cfg={'symbol':'BTCUSD','timeframes':['M15'],'htf_timeframes':['H1'],'min_confidence':72,'min_grade':'B','scan_interval':10}
            sig=int(sys.argv[2]);signal.signal(sig,s._shutdown)
            def run():
                with ledger.db:
                    ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('a',?)",(datetime.now(timezone.utc).isoformat(),))
                    os.kill(os.getpid(),sig)
                    ledger.db.execute("INSERT INTO signals(signal_id,created_utc) VALUES ('b',?)",(datetime.now(timezone.utc).isoformat(),))
            s._loop=run;s.start()
            with closing(sqlite3.connect(path)) as db, db:count=db.execute('SELECT COUNT(*) FROM signals').fetchone()[0]
            assert count==2 and closed==['public','feed'] and s._shutdown_requested
            print('SIGNAL_TEST_OK')
        ''')
        for sig in (signal.SIGINT,signal.SIGTERM):
            with tempfile.TemporaryDirectory() as td,self.subTest(sig=sig):
                result=subprocess.run([sys.executable,'-W','always::ResourceWarning','-c',script,str(Path(td)/'ledger'),str(int(sig))],cwd=root,capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stderr);self.assertIn('SIGNAL_TEST_OK',result.stdout);self.assertNotIn('ResourceWarning',result.stderr)
    def test_reentrant_cleanup_cannot_repeat_closers(self):
        s=self.scanner();nested=[];s.public_data.stop.side_effect=lambda:nested.append(s._cleanup())
        with redirect_stdout(io.StringIO()),self.quiet():self.assertEqual(s._cleanup(),0)
        self.assertEqual(nested,[1]);s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()

class AdditionalLedgerTests(unittest.TestCase):
    setUp=LedgerBoundaryTests.setUp
    trade=LedgerBoundaryTests.trade
    row=LedgerBoundaryTests.row
    count=LedgerBoundaryTests.count
    def test_two_connections_preserve_both_observed_excursions(self):
        import threading
        other=TradeLedger(self.ledger.path);self.addCleanup(other.close);barrier=threading.Barrier(2);errors=[]
        def run(ledger,price):
            try:barrier.wait(3);ledger.update_check(self.tid,price,0,0,'MONITOR',checked_at=self.now)
            except Exception as exc:errors.append(str(exc))
        workers=[threading.Thread(target=run,args=(self.ledger,101.5)),threading.Thread(target=run,args=(other,98.5))]
        for worker in workers:worker.start()
        for worker in workers:worker.join(4)
        self.assertFalse(any(worker.is_alive() for worker in workers));self.assertEqual(errors,[])
        self.assertEqual((self.row()['mfe_r'],self.row()['mae_r']),(1.5,1.5));self.assertEqual(self.count('trade_checks'),2)
    def test_equivalent_timezone_check_preserves_chronology(self):
        self.assertTrue(self.ledger.can_check_trade(self.tid,self.now.astimezone(timezone(timedelta(hours=5)))))
    def test_microsecond_expiry_is_representable(self):
        checker=TradeChecker(self.ledger,1/3_600_000_000)
        self.assertEqual(checker._expiry_duration(checker.expiry_hours),timedelta(microseconds=1))

class CleanupDiagnosticTests(unittest.TestCase):
    scanner=ShutdownRequestTests.scanner
    def test_bad_exception_string_cannot_skip_later_closers(self):
        from contextlib import redirect_stderr
        class BrokenError(Exception):
            def __str__(self):raise ValueError('bad diagnostic')
        s=self.scanner();s.public_data.stop.side_effect=BrokenError()
        with redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):self.assertEqual(s._cleanup(),1)
        s.feed.disconnect.assert_called_once();s.ledger.close.assert_called_once()

class AdmissionStopTests(unittest.TestCase):
    scanner=ShutdownRequestTests.scanner
    def test_final_entry_check_blocks_requested_shutdown_before_other_work(self):
        s=self.scanner();s._shutdown()
        decision=s._final_entry_check(None,{})
        self.assertIs(decision['accepted'],False);self.assertEqual(decision['reason'],'Scanner shutdown requested')
    def test_candidate_loop_does_not_reserve_after_stop_request(self):
        tree=ast.parse((Path(__file__).resolve().parents[1]/'scanner.py').read_text())
        loop=next(n for n in ast.walk(tree) if isinstance(n,ast.For) and ast.unparse(n.target)=='(tf, patterns)' and ast.unparse(n.iter)=='filtered.items()')
        s=NS(_shutdown_requested=True,dedup=NS(reserve=Mock()))
        env={'self':s,'filtered':{'M15':[NS(_grade='A')]}}
        exec(compile(ast.Module(body=[loop],type_ignores=[]),'scanner.py','exec'),env)
        s.dedup.reserve.assert_not_called()
