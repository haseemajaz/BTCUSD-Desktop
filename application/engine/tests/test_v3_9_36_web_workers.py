"""Web-worker ownership/boundary tests.

Round 80 Bundle 2 (steady suite): the load-coupled WAIT budgets
in this file were widened (subprocess timeouts 15/30 -> 60,
outcome joins/waits 1-2s -> 10s) after Round 79's packaging runs
flaked here under concurrent load. No assertion changed; the
budgets that are themselves the subject (stop(0) drain
semantics, the mocked-clock join budgets) are untouched.
"""
import ast
import copy
import io
import json
import subprocess
import sys
import threading
import unittest
from contextlib import ExitStack,redirect_stdout
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import server

class StopWorker(BaseException):pass

class ExistingWorkerBoundaryTests(unittest.TestCase):
    def setUp(self):
        from test_v3_9_21_live_history import fresh_anchor
        fresh_anchor(self)
        self.saved=copy.deepcopy(server.state)
        self.addCleanup(self.restore)
        if hasattr(server,'_server_stop'):server._server_stop.clear()
        server.state.update(diag={},error='',connected=True,signals=[{'name':'old'}],publication_state='READY',last_success_monotonic=__import__('time').monotonic(),quote_time_utc=datetime.now(timezone.utc).isoformat())
        self.feed=NS(symbol='BTCUSD',connect=Mock(return_value=True),disconnect=Mock(),get_tick=Mock(return_value={}))
    def restore(self):
        server.state.clear();server.state.update(self.saved)
        if hasattr(server,'_server_stop'):server._server_stop.clear()
    def patches(self):
        stack=ExitStack();stack.enter_context(patch.object(server,'MT5_AVAILABLE',True));stack.enter_context(patch.object(server,'MT5Feed',return_value=self.feed,create=True));stack.enter_context(redirect_stdout(io.StringIO()));return stack
    def pause(self,stack,side_effect):
        if hasattr(server,'_wait_for_stop'):stack.enter_context(patch.object(server,'_wait_for_stop',side_effect=side_effect))
        else:stack.enter_context(patch.object(server.time,'sleep',side_effect=side_effect))
    def test_initial_connect_retry_unwinds_owned_feed(self):
        self.feed.connect.return_value=False
        with self.patches() as stack:
            self.pause(stack,StopWorker())
            with self.assertRaises(StopWorker):server.scanner_loop()
        self.feed.disconnect.assert_called_once()
    def test_news_setup_failure_unwinds_owned_feed(self):
        with self.patches(),patch.object(server.NewsGate,'from_csv',side_effect=ValueError('bad calendar')),self.assertRaises(ValueError):server.scanner_loop()
        self.feed.disconnect.assert_called_once()
    def test_router_setup_failure_unwinds_owned_feed(self):
        with self.patches(),patch.object(server,'RegimeRouter',side_effect=RuntimeError('router')),self.assertRaises(RuntimeError):server.scanner_loop()
        self.feed.disconnect.assert_called_once()
    def test_news_setup_failure_does_not_leave_fresh_publication(self):
        with self.patches(),patch.object(server.NewsGate,'from_csv',side_effect=ValueError('bad calendar')),self.assertRaises(ValueError):server.scanner_loop()
        self.assertFalse(server._publication_gate()['ready']);self.assertEqual(server.state['signals'],[])
    def test_tick_failure_boundary_unwinds_owned_feed(self):
        with self.patches() as stack:
            self.pause(stack,StopWorker())
            with self.assertRaises(StopWorker):server.scanner_loop()
        self.feed.disconnect.assert_called_once()
    def test_keyboard_interrupt_unwinds_owned_feed(self):
        self.feed.get_tick.side_effect=KeyboardInterrupt()
        with self.patches():server.scanner_loop()
        self.feed.disconnect.assert_called_once();self.assertFalse(server._publication_gate()['ready'])
    def test_server_import_does_not_launch_background_jobs(self):
        root=Path(__file__).resolve().parents[1]
        script="import server,threading,json;print('IMPORT_THREADS:'+json.dumps([t.name for t in threading.enumerate() if t is not threading.main_thread()]))"
        result=subprocess.run([sys.executable,'-c',script],cwd=root,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr)
        line=next(line for line in result.stdout.splitlines() if line.startswith('IMPORT_THREADS:'))
        self.assertEqual(json.loads(line.split(':',1)[1]),[])
    def test_export_failure_is_retried_not_worker_termination(self):
        waits=[None,StopWorker()]
        def pause(*args):
            value=waits.pop(0)
            if isinstance(value,BaseException):raise value
            return value
        with redirect_stdout(io.StringIO()),ExitStack() as stack:
            self.pause(stack,pause)
            # Baseline invokes auto_export_json; the revised loop invokes the
            # throwing export_to_json rather than its exception-swallowing wrapper.
            if hasattr(server,'_server_stop'):stack.enter_context(patch.object(server,'export_to_json',side_effect=OSError('disk')))
            else:stack.enter_context(patch.object(server,'auto_export_json',side_effect=OSError('disk')))
            with self.assertRaises(StopWorker):server._auto_export_loop()
    def test_detector_exception_is_not_silently_empty_evidence(self):
        # Round 76: the web loop's detector pass moved into the shared
        # scan_cycle.scan_timeframes call. The invariant is unchanged: a
        # detector exception aborts with ValueError and produces NO
        # (partial) scan results — evidence is never silently empty.
        tree=ast.parse((Path(__file__).resolve().parents[1]/'server.py').read_text())
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='scan_timeframes')
        def broken(*args):raise RuntimeError('detector failed')
        import scan_cycle
        env={'chart_data':{'M1':object()},'scan_all':broken,'detect_playbooks':lambda *a:[],'error_text':getattr(server,'error_text',str),'scan_timeframes':scan_cycle.scan_timeframes}
        with redirect_stdout(io.StringIO()),self.assertRaises(ValueError):exec(compile(ast.Module(body=[node],type_ignores=[]),'server.py','exec'),env)
        self.assertNotIn('raw_scan_results',env)


    def test_explicit_stopped_event_does_not_create_native_feed(self):
        event=threading.Event();event.set()
        with self.patches(),patch.object(server,'MT5Feed') as factory:server.scanner_loop(event)
        factory.assert_not_called()
    def test_cleanup_error_does_not_mask_setup_error(self):
        self.feed.disconnect.side_effect=OSError('native cleanup')
        with self.patches(),patch.object(server.NewsGate,'from_csv',side_effect=ValueError('calendar')),self.assertRaisesRegex(ValueError,'calendar'):server.scanner_loop()
        self.assertIn('native cleanup',server.state['diag']['scanner_cleanup_worker_error'])
    def test_cleanup_error_on_normal_exit_is_not_success(self):
        self.feed.disconnect.side_effect=OSError('native cleanup');event=threading.Event()
        def connect():event.set();return True
        self.feed.connect.side_effect=connect
        with self.patches(),self.assertRaisesRegex(OSError,'native cleanup'):server.scanner_loop(event)
        self.assertFalse(server._publication_gate()['ready'])
    def test_remembered_custom_stop_prevents_reconnect(self):
        event=threading.Event();event.set()
        with self.patches():self.assertEqual(server._web_feed_failure(self.feed,'bad quote',4,event),5)
        self.feed.connect.assert_not_called();self.feed.disconnect.assert_not_called()
    def test_actual_detector_failure_blocks_cycle_without_reconnect(self):
        from test_v3_9_21_live_history import WebScannerHistoryTests,candles
        helper=WebScannerHistoryTests();self.addCleanup(helper.doCleanups)
        def fail(*args):raise RuntimeError('detector unavailable')
        feed,checked,snapshot=helper.run_cycle({'M1':candles(),'M5':candles('M5')},detector_hook=fail)
        self.assertEqual(snapshot['scan_count'],0);self.assertEqual(snapshot['signals'],[])
        self.assertEqual(snapshot['publication_state'],'BLOCKED');self.assertIn('Pattern detection failed',snapshot['error'])
        self.assertEqual(feed.disconnects_at_cycle_boundary,0);self.assertEqual(feed.connect.call_count,1)

from web_workers import WebWorkers,error_text
import os
import time

class WorkerOwnershipTests(unittest.TestCase):
    def owner(self,jobs=None,**kwargs):
        owner=WebWorkers(jobs or {'scanner':lambda e:e.wait()},**kwargs)
        self.addCleanup(owner.stop,1)
        return owner
    def test_start_stop_restart_and_duplicate_start(self):
        w=self.owner();self.assertTrue(w.start());threads=list(w.threads)
        self.assertFalse(w.start());self.assertEqual(w.threads,threads)
        self.assertTrue(w.stop(10));self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertTrue(w.start());self.assertNotEqual(w.threads,threads);self.assertTrue(w.stop(10))
    def test_unexpected_worker_return_is_degraded(self):
        w=self.owner({'scanner':lambda e:None});w.start();w.threads[0].join(10)
        self.assertFalse(w.stop(1));self.assertIn('exited unexpectedly',w.failures[0][1])
    def test_system_exit_worker_is_diagnosed(self):
        def fail(e):raise SystemExit('native wrapper exited')
        w=self.owner({'scanner':fail});w.start();w.threads[0].join(10)
        self.assertFalse(w.stop(1));self.assertIn('SystemExit',w.failures[0][1])
    def test_failure_callback_error_requests_stop(self):
        def callback(*a):raise RuntimeError('diagnostic unavailable')
        w=self.owner(on_failure=callback);w._run('scanner',lambda e:1/0)
        self.assertTrue(w.stop_event.is_set());self.assertEqual(w.failures[1][0],'failure_callback')
    def test_partial_startup_handles_remain_owned(self):
        w=self.owner({'scanner':lambda e:e.wait(),'export':lambda e:e.wait()})
        original=threading.Thread.start;calls=[]
        def start(t):
            calls.append(t)
            if len(calls)==2:raise RuntimeError('thread allocation')
            original(t)
        with patch.object(threading.Thread,'start',start),self.assertRaisesRegex(RuntimeError,'allocation'):w.start()
        self.assertEqual(len(w.threads),2);self.assertTrue(w.stop_event.is_set())
        self.assertFalse(w.stop(10));self.assertFalse(w.threads[0].is_alive())
    def test_timeout_prevents_restart_until_old_worker_drains(self):
        release=threading.Event();w=self.owner({'scanner':lambda e:release.wait()})
        self.addCleanup(release.set);w.start();self.assertFalse(w.stop(0))
        with self.assertRaises(RuntimeError):w.start()
        self.assertTrue(any('still alive' in m for n,m in w.stop_errors))
        release.set();self.assertTrue(w.stop(1));release.clear();self.assertTrue(w.start());w.stop_event.set();release.set();self.assertTrue(w.stop(1))
    def test_auxiliary_worker_is_owned_and_joined(self):
        w=self.owner();w.start();entered=threading.Event()
        def job():entered.set();w.stop_event.wait()
        t=w.start_auxiliary(job);self.assertTrue(entered.wait(10));self.assertIn(t,w.threads)
        self.assertTrue(w.stop(10));self.assertFalse(t.is_alive())
    def test_auxiliary_rejects_after_stop(self):
        w=self.owner();w.stop()
        with self.assertRaises(RuntimeError):w.start_auxiliary(lambda:None)
    def test_auxiliary_normal_completion_not_a_failure(self):
        w=self.owner();t=w.start_auxiliary(lambda:None);t.join(10)
        self.assertEqual(w.failures,[]);self.assertTrue(w.stop(10))
    def test_auxiliary_start_failure_is_diagnosed(self):
        w=self.owner()
        with patch.object(threading.Thread,'start',side_effect=RuntimeError('start')),self.assertRaises(RuntimeError):w.start_auxiliary(lambda:None)
        self.assertEqual(w.failures[0][0],'backtest_startup')
    def test_join_does_not_hold_owner_lock(self):
        w=self.owner();observed=[]
        def join(timeout):
            def probe():
                with w.lock:observed.append(True)
            t=threading.Thread(target=probe);t.start();t.join(.5)
            self.assertFalse(t.is_alive(),'owner lock held during join')
        t=NS(name='probe',is_alive=Mock(side_effect=[True,False]),join=join)
        w.threads=[t];self.assertTrue(w.stop(1));self.assertEqual(observed,[True]);w.threads=[]
    def test_single_shared_join_budget(self):
        w=self.owner();a=NS(name='a',is_alive=Mock(side_effect=[True,False]),join=Mock());b=NS(name='b',is_alive=Mock(side_effect=[True,False]),join=Mock());w.threads=[a,b]
        with patch.object(w,'_clock',side_effect=[10.,10.5,12.]):self.assertTrue(w.stop(3))
        a.join.assert_called_once_with(2.5);b.join.assert_called_once_with(1.);w.threads=[]
    def test_join_failure_still_checks_other_workers(self):
        w=self.owner();a=NS(name='a',is_alive=Mock(side_effect=[True,False]),join=Mock(side_effect=RuntimeError('join')));b=NS(name='b',is_alive=Mock(side_effect=[True,False]),join=Mock());w.threads=[a,b]
        self.assertFalse(w.stop(1));b.join.assert_called_once();self.assertEqual(w.stop_errors[0][0],'a');w.threads=[]
    def test_regressed_clock_diagnosed_not_used_as_join_budget(self):
        w=self.owner();t=NS(name='a',is_alive=Mock(return_value=True),join=Mock());w.threads=[t]
        with patch.object(w,'_clock',side_effect=[10.,9.]):self.assertFalse(w.stop(1))
        t.join.assert_not_called();self.assertIn('regressed',w.stop_errors[0][1]);w.threads=[]
    def test_invalid_clock_diagnosed(self):
        w=self.owner()
        with patch('web_workers.time.monotonic',return_value=float('nan')):self.assertFalse(w.stop())
        self.assertEqual(w.stop_errors[0][0],'clock')
    def test_invalid_timeout_rejected_without_setting_stop(self):
        w=self.owner()
        for value in [True,'5',None,-1,61,float('nan'),float('inf')]:
            with self.subTest(value=value),self.assertRaises(ValueError):w.stop(value)
        self.assertFalse(w.stop_event.is_set())
    def test_invalid_configuration(self):
        for jobs in [{},{' ':lambda e:None},{1:lambda e:None},{'s':4},[]]:
            with self.subTest(jobs=jobs),self.assertRaises(ValueError):WebWorkers(jobs)
        for kwargs in [{'stop_event':object()},{'on_failure':4},{'on_stop':4}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):WebWorkers({'s':lambda e:None},**kwargs)
    def test_stop_callback_failure_is_degraded(self):
        def fail():raise OSError('publication')
        w=self.owner(on_stop=fail);self.assertFalse(w.stop());self.assertEqual(w.stop_errors[0][0],'stop_callback')
    def test_error_message_formatting_failure_is_safe(self):
        class Broken(Exception):
            def __str__(self):raise RuntimeError('format')
        self.assertIn('unavailable',error_text(Broken()))
        self.assertLess(len(error_text(ValueError('x'*1000))),260)

class ServerOwnerTests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.state);self.event=server._server_stop.is_set();self.token=server.api_token
        server._server_stop.clear();server.api_token='';self.addCleanup(self.restore)
    def restore(self):
        server.state.clear();server.state.update(self.saved);server.api_token=self.token
        server._server_stop.set() if self.event else server._server_stop.clear()
    def test_normal_server_return_stops_owner(self):
        owner=NS(start=Mock(return_value=True),stop=Mock(return_value=True))
        with patch.object(server,'_web_workers',owner),patch.object(server.app,'run') as run:server.serve('127.0.0.1',5000,install_signals=False)
        owner.start.assert_called_once();owner.stop.assert_called_once();self.assertFalse(run.call_args.kwargs['use_reloader'])
    def test_server_error_is_preserved_and_workers_stopped(self):
        owner=NS(start=Mock(),stop=Mock(return_value=False))
        with patch.object(server,'_web_workers',owner),patch.object(server.app,'run',side_effect=OSError('socket')),self.assertRaisesRegex(OSError,'socket'):server.serve('127.0.0.1',5000,install_signals=False)
        owner.stop.assert_called_once()
    def test_startup_error_is_preserved_and_partial_workers_stopped(self):
        owner=NS(start=Mock(side_effect=RuntimeError('start')),stop=Mock(return_value=False))
        with patch.object(server,'_web_workers',owner),patch.object(server.app,'run') as run,self.assertRaisesRegex(RuntimeError,'start'):server.serve('127.0.0.1',5000,install_signals=False)
        owner.stop.assert_called_once();run.assert_not_called()
    def test_degraded_shutdown_has_nonzero_exit(self):
        owner=NS(start=Mock(),stop=Mock(return_value=False))
        with patch.object(server,'_web_workers',owner),patch.object(server.app,'run'),self.assertRaises(SystemExit):server.serve('127.0.0.1',5000,install_signals=False)
    def test_invalid_bind_configuration_does_not_start_workers(self):
        owner=NS(start=Mock(),stop=Mock())
        with patch.object(server,'_web_workers',owner):
            for host,port,signals in [('',5000,False),('127.0.0.1',True,False),('127.0.0.1',0,False),('127.0.0.1',5000,'false'),('0.0.0.0',5000,False)]:
                with self.subTest(host=host,port=port,signals=signals),self.assertRaises(ValueError):server.serve(host,port,install_signals=signals)
        owner.start.assert_not_called();owner.stop.assert_not_called()
    def test_remote_bind_accepts_long_token(self):
        server.api_token='a'*32;owner=NS(start=Mock(),stop=Mock(return_value=True))
        with patch.object(server,'_web_workers',owner),patch.object(server.app,'run'):server.serve('0.0.0.0',5000,install_signals=False)
        owner.start.assert_called_once()
    def test_stopping_rejects_mutation_preserves_auth_and_preflight(self):
        server._server_stop.set();client=server.app.test_client()
        self.assertEqual(client.post('/api/backtest/run',json={}).status_code,503)
        self.assertIn(client.options('/api/backtest/run').status_code,[200,204])
        self.assertEqual(client.post('/api/backtest/run',headers={'Origin':'https://evil.example'},json={}).status_code,403)
        server.api_token='a'*32;self.assertEqual(client.post('/api/backtest/run',json={}).status_code,401)
    def test_stop_flag_overrides_fresh_ready_snapshot(self):
        server.state.update(publication_state='READY',connected=True,last_success_monotonic=time.monotonic(),quote_time_utc=datetime.now(timezone.utc).isoformat())
        server._server_stop.set();self.assertFalse(server._publication_gate()['ready']);self.assertIn('stopping',server._publication_gate()['reason'])
    @unittest.skipUnless(os.name=='posix','POSIX subprocess signal smoke test')
    def test_real_signals_drain_workers_and_restore_handlers(self):
        root=Path(__file__).resolve().parents[1]
        # Round 78: both signals are exercised in ONE subprocess (the
        # per-signal subprocess version paid a full server import per
        # signal — the file's dominant cost). Each round gets a fresh
        # workers instance and database, the shared stop event is
        # cleared between rounds, and every per-signal assertion from
        # the two-subprocess version is preserved per round.
        script=r'''
import server,threading,signal,os,sqlite3,tempfile,json
from contextlib import closing
from web_workers import WebWorkers
for name in ('SIGINT','SIGTERM'):
    sig=getattr(signal,name);old=signal.getsignal(sig)
    server._server_stop.clear()
    ready=threading.Event();closed=threading.Event()
    with tempfile.TemporaryDirectory() as d:
        path=d+'/worker.db'
        def job(stop):
            c=sqlite3.connect(path)
            try:
                c.execute('create table proof (n integer)');c.execute('insert into proof values (1)');ready.set();stop.wait();c.commit()
            finally:c.close();closed.set()
        server._web_workers=WebWorkers({'scanner':job},stop_event=server._server_stop)
        def run(**kwargs):
            assert ready.wait(10);os.kill(os.getpid(),sig)
        server.app.run=run
        server.serve('127.0.0.1',5000)
        assert closed.is_set() and all(not t.is_alive() for t in server._web_workers.threads)
        assert signal.getsignal(sig)==old
        with closing(sqlite3.connect(path)) as c, c:assert c.execute('select n from proof').fetchone()==(1,)
    print('SIGNAL_DRAIN_OK',name)
'''
        result=subprocess.run([sys.executable,'-W','always::ResourceWarning','-c',script],cwd=root,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('SIGNAL_DRAIN_OK SIGINT',result.stdout);self.assertIn('SIGNAL_DRAIN_OK SIGTERM',result.stdout)
        self.assertNotIn('ResourceWarning',result.stderr)
