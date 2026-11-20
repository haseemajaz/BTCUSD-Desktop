"""Legacy SQLite boundaries, canonical dedup and owned-connection failures.

Temporary SQLite only; no MT5, broker account, production history or real fills.
"""
import copy
import io
import math
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
import database


def setup(**kwargs):
    row=dict(name='audit setup',direction='BUY',timeframe='M1',entry=100.,sl=99.,tp=102.,confidence=85.,grade='A',confluence_cats=['trend'],notes='valid')
    row.update(kwargs);return row


def signal(**kwargs):
    row=setup(direction='BULLISH',signal='BUY');row.update(kwargs);return row


class SpyConnection:
    def __init__(self,conn,fail_at=1):
        self.conn=conn;self.calls=0;self.fail_at=fail_at;self.closed=False;self.rolled_back=False
    def execute(self,*args,**kwargs):
        self.calls+=1
        if self.calls==self.fail_at:raise sqlite3.OperationalError('injected SQL failure')
        return self.conn.execute(*args,**kwargs)
    def __getattr__(self,name):return getattr(self.conn,name)
    def rollback(self):self.rolled_back=True;return self.conn.rollback()
    def close(self):self.closed=True;return self.conn.close()


class LegacyPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.paths=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'test.db',DATA_DIR=Path(self.tmp.name));self.paths.start();self.addCleanup(self.paths.stop)
        with redirect_stdout(io.StringIO()):database.init_db()
    def rows(self,table='setups'):
        conn=database.get_conn()
        try:return [dict(r) for r in conn.execute('SELECT * FROM '+table)]
        finally:conn.close()
    def test_typed_ids_do_not_alias_existing_setup(self):
        sid=database.save_setup(setup())
        for value in [True,float(sid),str(sid),sid+.9]:
            with self.subTest(value=value),self.assertRaises(ValueError):database.resolve_setup(value,'win',102,2)
        self.assertEqual(self.rows()[0]['outcome'],'pending')
    def test_outcome_sign_rejected_before_transition(self):
        sid=database.save_setup(setup())
        for outcome,r in [('win',-1),('win',0),('loss',1),('loss',0)]:
            with self.subTest(outcome=outcome,r=r),self.assertRaises(ValueError):database.resolve_setup(sid,outcome,100,r)
        self.assertEqual(self.rows()[0]['outcome'],'pending')
    def test_boolean_numeric_writes_rejected(self):
        for field in ['entry','sl','tp','confidence']:
            values=dict(entry=2.,sl=.5,tp=4.,confidence=80.);values[field]=True
            with self.subTest(field=field),self.assertRaises(ValueError):database.save_setup(setup(**values))
        with self.assertRaises(ValueError):database.save_tick(True)
    def test_infinite_derived_rr_rejected(self):
        with self.assertRaises(ValueError):database.save_setup(setup(entry=1.,sl=.5,tp=1e308))
        with self.assertRaises(ValueError):database.save_all_signal(signal(entry=1.,sl=.5,tp=1e308))
    def test_nested_nonfinite_categories_rejected(self):
        with self.assertRaises(ValueError):database.save_setup(setup(confluence_cats=[math.nan]))
        self.assertEqual(self.rows(),[])
    def test_blank_identity_rejected(self):
        with self.assertRaises(ValueError):database.save_setup(setup(name='   '))
        with self.assertRaises(ValueError):database.save_all_signal(signal(name=''))
    def test_canonical_signal_deduplication(self):
        database.save_all_signal(signal(direction='bullish',timeframe='m1',signal='buy'))
        database.save_all_signal(signal(direction='bullish',timeframe='m1',signal='buy'))
        self.assertEqual(len(self.rows('all_signals')),1)
    def test_malformed_dedup_identity_rejected_before_query(self):
        for name in ['',None,[]]:
            with self.subTest(name=name),self.assertRaises(ValueError):database.setup_already_fired(name,'BUY','M1',100)
    def test_invalid_tick_query_time_rejected(self):
        for ts in [True,math.nan,math.inf,-1,'not timestamp']:
            with self.subTest(ts=ts),self.assertRaises(ValueError):database.get_ticks_since(ts)
    def test_resolution_bool_fields_rejected(self):
        sid=database.save_setup(setup())
        for kwargs in [{'exit_price':True},{'pnl_r':True},{'max_fav':True},{'max_adv':True}]:
            values=dict(exit_price=102,pnl_r=2);values.update(kwargs)
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):database.resolve_setup(sid,'win',**values)
    def test_failed_write_rolls_back_and_closes_connection(self):
        spy=SpyConnection(database.get_conn(),fail_at=2);self.addCleanup(lambda:None if spy.closed else spy.conn.close())
        with patch.object(database,'get_conn',return_value=spy),self.assertRaises(sqlite3.OperationalError):database.save_tick(100,99,101)
        self.assertTrue(spy.closed);self.assertTrue(spy.rolled_back)
        self.assertEqual(self.rows('price_ticks'),[])
    def test_failed_read_closes_connection(self):
        spy=SpyConnection(database.get_conn());self.addCleanup(lambda:None if spy.closed else spy.conn.close())
        with patch.object(database,'get_conn',return_value=spy),self.assertRaises(sqlite3.OperationalError):database.get_pending_setups()
        self.assertTrue(spy.closed)

    def test_sqlite_range_ids_and_counts_are_validated(self):
        sid=database.save_setup(setup())
        for value in [0,-1,2**63,[],None]:
            with self.subTest(value=value),self.assertRaises(ValueError):database.resolve_setup(value,'win',102,2)
        for bars in [True,1.,'1',-1,2**63]:
            with self.subTest(bars=bars),self.assertRaises(ValueError):database.resolve_setup(sid,'win',102,2,bars=bars)
        self.assertEqual(self.rows()[0]['outcome'],'pending')
    def test_valid_missing_id_is_noop(self):
        self.assertFalse(database.resolve_setup(2**63-1,'loss',99,-1))
        self.assertEqual(self.rows(),[])
    def test_valid_pending_only_transition_preserved(self):
        sid=database.save_setup(setup());self.assertTrue(database.resolve_setup(sid,'WIN',102,2,bars=3,max_fav=2,max_adv=.5))
        self.assertFalse(database.resolve_setup(sid,'loss',99,-1));row=self.rows()[0]
        self.assertEqual((row['outcome'],row['pnl_r'],row['bars_to_exit']),('win',2.,3))
    def test_valid_zero_return_expiry_and_error_preserved(self):
        for outcome in ['expired','error']:
            sid=database.save_setup(setup(name=outcome));self.assertTrue(database.resolve_setup(sid,outcome,0,0))
        self.assertEqual(len(self.rows()),2)
    def test_valid_sell_gap_resolution_preserved(self):
        sid=database.save_setup(setup(direction='SELL',sl=101,tp=98))
        self.assertTrue(database.resolve_setup(sid,'loss',103,-3,method='live_gap'));self.assertEqual(self.rows()[0]['pnl_r'],-3)
    def test_metadata_rejected_before_opening_database(self):
        changes=[{'notes':None},{'notes':[]},{'name':object()},{'name':'x'*161},{'pattern_type':[]},{'session_name':1},{'grade':True},{'confluence_score':True},{'confluence_score':2**63},{'confluence_cats':'trend'},{'confluence_cats':[['trend']]},{'confluence_cats':[' ']},{'confluence_cats':[1]}]
        with patch.object(database,'get_conn',side_effect=AssertionError('opened too early')):
            for values in changes:
                with self.subTest(values=values),self.assertRaises(ValueError):database.save_setup(setup(**values))
    def test_signal_metadata_rejected_before_opening_database(self):
        with patch.object(database,'get_conn',side_effect=AssertionError('opened too early')):
            for values in [{'type':{}},{'notes':None},{'signal':True},{'direction':None},{'timeframe':[]},{'name':'x'*161}]:
                with self.subTest(values=values),self.assertRaises(ValueError):database.save_all_signal(signal(**values))
    def test_payload_shape_and_missing_fields_have_domain_errors(self):
        for value in [None,[],{},'signal']:
            for call in [database.save_setup,database.save_all_signal]:
                with self.subTest(value=value,call=call),self.assertRaises(ValueError):call(value)
    def test_valid_metadata_and_numeric_compatibility(self):
        from decimal import Decimal
        row=setup(name='  audit setup  ',entry='100',sl=Decimal('99'),tp='102',confidence='85',direction=' buy ',timeframe='m1',notes='x'*250,session_name='Asia')
        before=copy.deepcopy(row);sid=database.save_setup(row);stored=self.rows()[0]
        self.assertEqual(row,before);self.assertEqual(stored['name'],'audit setup');self.assertEqual(stored['rr'],2.)
        self.assertEqual(len(stored['notes']),200);self.assertEqual(stored['session_name'],'Asia')
        self.assertTrue(database.setup_already_fired(' audit setup ',' buy ','m1','100'))
    def test_tick_uses_one_timestamp_for_insert_and_retention(self):
        with patch.object(database.time,'time',return_value=100000.) as clock:database.save_tick('100','99','101')
        self.assertEqual(clock.call_count,1);self.assertEqual(self.rows('price_ticks')[0]['ts'],100000.)
        self.assertEqual(database.get_ticks_since(99999.)[0]['price'],100.)
    def test_boolean_and_malformed_tick_components_rejected(self):
        for kwargs in [{'bid':True},{'ask':True},{'bid':{}},{'ask':[]},{'bid':math.inf}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):database.save_tick(100,**kwargs)
        self.assertEqual(self.rows('price_ticks'),[])
    def test_bad_resolution_metadata_rejected_before_query(self):
        with patch.object(database,'get_conn',side_effect=AssertionError('opened too early')):
            for kwargs in [{'outcome':None},{'outcome':True},{'method':None},{'method':''},{'method':[]}]:
                values=dict(outcome='win',method='live');values.update(kwargs)
                with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):database.resolve_setup(1,exit_price=102,pnl_r=2,**values)
    def test_failed_operations_release_all_owned_connections(self):
        calls=[lambda:database.save_setup(setup()),lambda:database.save_all_signal(signal()),lambda:database.setup_already_fired('audit','BUY','M1',100),lambda:database.resolve_setup(1,'win',102,2),lambda:database.get_ticks_since(0),database.get_backtest_analytics,database.get_db_stats,database.export_to_json,database.init_db]
        for call in calls:
            spy=SpyConnection(database.get_conn())
            try:
                with self.subTest(call=call),patch.object(database,'get_conn',return_value=spy),self.assertRaises(sqlite3.OperationalError):call()
                self.assertTrue(spy.closed);self.assertTrue(spy.rolled_back)
            finally:
                if not spy.closed:spy.conn.close()
    def test_commit_failure_rolls_back_and_releases_write(self):
        spy=SpyConnection(database.get_conn(),fail_at=-1)
        with patch.object(spy,'commit',side_effect=sqlite3.OperationalError('commit')),patch.object(database,'get_conn',return_value=spy),self.assertRaisesRegex(sqlite3.OperationalError,'commit'):database.save_setup(setup())
        self.assertTrue(spy.closed);self.assertTrue(spy.rolled_back);self.assertEqual(self.rows(),[])
    def test_setup_pragmas_failure_closes_new_connection(self):
        spy=SpyConnection(database.get_conn())
        with patch.object(database.sqlite3,'connect',return_value=spy),self.assertRaises(sqlite3.OperationalError):database.get_conn()
        self.assertTrue(spy.closed)
    def test_rollback_and_close_failures_preserve_primary_error(self):
        spy=SpyConnection(database.get_conn())
        real_close=spy.close
        def failed_close():real_close();raise OSError('close')
        with patch.object(spy,'rollback',side_effect=RuntimeError('rollback')),patch.object(spy,'close',side_effect=failed_close),patch.object(database,'get_conn',return_value=spy),self.assertRaisesRegex(sqlite3.OperationalError,'injected') as caught:database.save_setup(setup())
        self.assertTrue(spy.closed);self.assertTrue(any('rollback failed' in note for note in caught.exception.__notes__));self.assertTrue(any('cleanup failed' in note for note in caught.exception.__notes__))
    def test_normal_close_failure_is_not_silently_successful(self):
        spy=SpyConnection(database.get_conn(),fail_at=-1);real_close=spy.close
        def failed_close():real_close();raise OSError('close')
        with patch.object(spy,'close',side_effect=failed_close),patch.object(database,'get_conn',return_value=spy),self.assertRaisesRegex(OSError,'close'):database.get_pending_setups()
        self.assertTrue(spy.closed)
    def test_interrupted_transaction_rolls_back_before_close(self):
        spy=SpyConnection(database.get_conn(),fail_at=-1)
        with patch.object(database,'get_conn',return_value=spy),self.assertRaises(KeyboardInterrupt):
            with database._owned_connection() as conn:
                conn.execute('INSERT INTO price_ticks (ts,price,bid,ask) VALUES (1,100,99,101)');raise KeyboardInterrupt()
        self.assertTrue(spy.rolled_back);self.assertTrue(spy.closed);self.assertEqual(self.rows('price_ticks'),[])
    def test_invalid_resolution_does_not_poison_analytics(self):
        sid=database.save_setup(setup())
        with self.assertRaises(ValueError):database.resolve_setup(sid,'win',102,-2)
        self.assertTrue(database.resolve_setup(sid,'win',102,2));report=database.get_backtest_analytics()
        self.assertTrue(report['ready']);self.assertEqual(report['total_trades'],1);self.assertEqual(report['total_r'],2)
    def test_duplicate_valid_signal_closes_reserved_transaction(self):
        database.save_all_signal(signal());database.save_all_signal(signal())
        conn=database.get_conn()
        try:conn.execute('BEGIN IMMEDIATE');conn.rollback()
        finally:conn.close()
        self.assertEqual(len(self.rows('all_signals')),1)
    def test_canonical_dedup_does_not_merge_different_identities(self):
        for kwargs in [{},{'name':'another'},{'timeframe':'M5'},{'direction':'BEARISH','signal':'SELL','sl':101,'tp':98}]:database.save_all_signal(signal(**kwargs))
        self.assertEqual(len(self.rows('all_signals')),4)
    def test_numeric_numpy_booleans_rejected(self):
        import numpy as np
        with self.assertRaises(ValueError):database.save_tick(np.bool_(True))
        with self.assertRaises(ValueError):database.save_setup(setup(confidence=np.bool_(True)))
    def test_write_reservation_precedes_dedup_read(self):
        import threading
        from contextlib import nullcontext
        acquired=threading.Event();release=threading.Event();second_attempt=threading.Event();second_read=threading.Event();errors=[]
        original=database.get_conn
        class Traced(SpyConnection):
            def execute(self,sql,*args):
                name=threading.current_thread().name
                if sql=='BEGIN IMMEDIATE' and name=='writer-b':second_attempt.set()
                result=self.conn.execute(sql,*args)
                if sql=='BEGIN IMMEDIATE' and name=='writer-a':
                    acquired.set()
                    if not release.wait(3):raise RuntimeError('test release timeout')
                if sql.startswith('SELECT id FROM all_signals') and name=='writer-b':second_read.set()
                return result
        def write():
            try:database.save_all_signal(signal())
            except BaseException as exc:errors.append(exc)
        threads=[threading.Thread(target=write,name=name) for name in ['writer-a','writer-b']]
        # Remove only the per-process Python mutex to exercise independent
        # connections as separate processes would, retaining real SQLite locks.
        with patch.object(database,'_lock',nullcontext()),patch.object(database,'get_conn',side_effect=lambda:Traced(original(),fail_at=-1)):
            try:
                threads[0].start();self.assertTrue(acquired.wait(2));threads[1].start();self.assertTrue(second_attempt.wait(2))
                self.assertFalse(second_read.wait(.05),'dedup read ran before reserved writer released')
            finally:
                release.set()
                for t in threads:
                    if t.ident is not None:t.join(4)
        self.assertFalse(any(t.is_alive() for t in threads));self.assertEqual(errors,[])
        self.assertEqual(len(self.rows('all_signals')),1);self.assertTrue(second_read.is_set())
    def test_four_process_signal_deduplication(self):
        import subprocess,sys,time
        script=r'''
import database,sys,time
from pathlib import Path
database.DB_PATH=Path(sys.argv[1]);gate=Path(sys.argv[2]);Path(sys.argv[3]).write_text('ready')
deadline=time.monotonic()+10
while not gate.exists():
    if time.monotonic()>deadline:raise RuntimeError('test start timeout')
    time.sleep(.01)
database.save_all_signal(dict(name='process race',direction='bullish',signal='buy',timeframe='m1',entry=100,sl=99,tp=102,confidence=85))
'''
        root=Path(__file__).resolve().parents[1];gate=Path(self.tmp.name)/'go';ready=[Path(self.tmp.name)/f'ready{i}' for i in range(4)];workers=[]
        try:
            for flag in ready:workers.append(subprocess.Popen([sys.executable,'-c',script,str(database.DB_PATH),str(gate),str(flag)],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            deadline=time.monotonic()+10
            while not all(p.exists() for p in ready) and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(all(p.exists() for p in ready));gate.write_text('go')
            for worker in workers:
                out,err=worker.communicate(timeout=15);self.assertEqual(worker.returncode,0,err)
        finally:
            for worker in workers:
                if worker.poll() is None:worker.kill()
                worker.communicate()
        self.assertEqual(len(self.rows('all_signals')),1)
