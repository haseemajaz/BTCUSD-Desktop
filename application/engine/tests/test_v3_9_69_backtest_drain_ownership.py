"""Auxiliary reservations cover native cleanup and delayed diagnostics."""
import copy
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
import server
from web_workers import WebWorkers,error_text

class BrokenFormat(RuntimeError):
    def __str__(self):raise KeyboardInterrupt('secondary format')
class BrokenExitFormat(RuntimeError):
    def __str__(self):raise SystemExit('secondary format')
class BrokenNotesError(RuntimeError):
    def add_note(self,text):raise KeyboardInterrupt('secondary note')

class AuxiliaryReservationTests(unittest.TestCase):
    def owner(self,**kwargs):
        owner=WebWorkers({'scanner':lambda event:event.wait()},**kwargs)
        self.addCleanup(owner.stop,1);return owner
    def block(self):
        release=threading.Event();self.addCleanup(release.set);return release
    def test_busy_flag_covers_running_target(self):
        owner=self.owner();release=self.block();thread=owner.start_auxiliary(lambda:release.wait(3))
        self.assertTrue(getattr(owner,'auxiliary_busy',False));release.set();thread.join(1);self.assertFalse(owner.auxiliary_busy)
    def test_overlapping_auxiliary_start_is_rejected(self):
        owner=self.owner();release=self.block();thread=owner.start_auxiliary(lambda:release.wait(3))
        try:
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        finally:release.set();thread.join(1)
    def test_busy_flag_covers_delayed_failure_callback(self):
        entered=threading.Event();release=self.block()
        def callback(*args):entered.set();release.wait(3)
        owner=self.owner(on_failure=callback);thread=owner.start_auxiliary(lambda:1/0)
        try:
            self.assertTrue(entered.wait(1));self.assertTrue(getattr(owner,'auxiliary_busy',False))
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        finally:release.set();thread.join(1)
        self.assertFalse(owner.auxiliary_busy)
    def test_new_auxiliary_is_allowed_after_full_drain(self):
        owner=self.owner();thread=owner.start_auxiliary(lambda:None);thread.join(1)
        second=owner.start_auxiliary(lambda:None);second.join(1);self.assertFalse(owner.auxiliary_busy)
    def test_constructor_failure_releases_reservation_and_reports_startup(self):
        owner=self.owner()
        with patch('web_workers.threading.Thread',side_effect=RuntimeError('construct')):
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        self.assertFalse(owner.auxiliary_busy);self.assertEqual(owner.failures[-1][0],'backtest_startup')
    def test_start_failure_before_native_thread_releases_reservation(self):
        owner=self.owner()
        with patch.object(threading.Thread,'start',side_effect=RuntimeError('start')):
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        self.assertFalse(owner.auxiliary_busy);self.assertEqual(owner.failures[-1][0],'backtest_startup')
    def test_start_failure_after_native_thread_starts_retains_reservation(self):
        owner=self.owner();release=self.block();original=threading.Thread.start
        def start(thread):original(thread);raise RuntimeError('post-start')
        with patch.object(threading.Thread,'start',start):
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:release.wait(3))
        try:
            self.assertTrue(getattr(owner,'auxiliary_busy',False))
            with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        finally:release.set();owner.threads[-1].join(1)
        self.assertFalse(owner.auxiliary_busy)
    def test_unknown_post_start_thread_state_preserves_failure_and_busy(self):
        owner=self.owner();primary=RuntimeError('start failure')
        thread=NS(start=Mock(side_effect=primary),is_alive=Mock(side_effect=OSError('unknown native state')),name='unknown')
        with patch('web_workers.threading.Thread',return_value=thread):
            with self.assertRaises(RuntimeError) as caught:owner.start_auxiliary(lambda:None)
        self.assertIs(caught.exception,primary);self.assertTrue(getattr(owner,'auxiliary_busy',False))
        self.assertTrue(any('worker-state check' in note for note in getattr(primary,'__notes__',[])))
        thread.is_alive=Mock(return_value=False)  # Fixture verifies drain before recovery.
        owner.stop();self.assertTrue(owner.start());self.assertTrue(owner.stop(1));self.assertFalse(owner.auxiliary_busy)
    def test_invalid_target_does_not_reserve(self):
        owner=self.owner()
        with self.assertRaises(ValueError):owner.start_auxiliary(None)
        self.assertFalse(owner.auxiliary_busy)
    def test_stop_during_auxiliary_work_prevents_another_job(self):
        owner=self.owner();release=self.block();thread=owner.start_auxiliary(lambda:release.wait(3))
        self.assertFalse(owner.stop(0));self.assertTrue(getattr(owner,'auxiliary_busy',False))
        with self.assertRaises(RuntimeError):owner.start_auxiliary(lambda:None)
        release.set();thread.join(1);self.assertFalse(owner.auxiliary_busy)
    def test_error_text_secondary_keyboard_interrupt_does_not_escape(self):self.assertIn('unavailable',error_text(BrokenFormat('primary')))
    def test_error_text_secondary_system_exit_does_not_escape(self):self.assertIn('unavailable',error_text(BrokenExitFormat('primary')))
    def test_fatal_failure_callback_is_recorded_and_requests_stop(self):
        def callback(*args):raise KeyboardInterrupt('secondary callback')
        owner=self.owner(on_failure=callback);owner._run('scanner',lambda event:1/0)
        self.assertTrue(owner.stop_event.is_set());self.assertEqual(owner.failures[-1][0],'failure_callback')
    def test_bad_format_worker_failure_remains_diagnosed(self):
        owner=self.owner()
        def fail():raise BrokenFormat('primary')
        owner._run('backtest',fail,auxiliary=True)
        self.assertIn('BrokenFormat',owner.failures[-1][1]);self.assertFalse(owner.stop(1))

class BacktestDrainApiTests(unittest.TestCase):
    def setUp(self):
        self.saved_state=copy.deepcopy(server.state);self.saved_bt=copy.deepcopy(server.bt_state);self.saved_stop=server._server_stop.is_set();self.saved_token=server.api_token
        server._server_stop.clear();server.api_token='';server.bt_state.update(running=False,error='',step='idle',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'results.json';self.path.write_text('{"old":true}')
        self.owner=WebWorkers({'scanner':lambda event:event.wait()},stop_event=server._server_stop,on_failure=server._worker_failure)
        self.owner_patch=patch.object(server,'_web_workers',self.owner);self.owner_patch.start()
        self.mt5_patch=patch.object(server,'MT5_AVAILABLE',True);self.mt5_patch.start()
        self.path_patch=patch.object(server,'RESULTS_FILE',self.path);self.path_patch.start()
        self.addCleanup(self.restore)
    def restore(self):
        self.owner.stop(1);self.path_patch.stop();self.mt5_patch.stop();self.owner_patch.stop();self.tmp.cleanup()
        server.state.clear();server.state.update(self.saved_state);server.bt_state.clear();server.bt_state.update(self.saved_bt);server.api_token=self.saved_token
        server._server_stop.set() if self.saved_stop else server._server_stop.clear()
    def post(self):
        with server.app.test_client() as client:return client.post('/api/backtest/run')
    def blocking_feed(self,error=None,cleanup_error=None):
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def disconnect():
            entered.set();release.wait(3)
            if cleanup_error is not None:raise cleanup_error
        feed=NS(connect=Mock(side_effect=error) if error is not None else Mock(return_value=False),disconnect=Mock(side_effect=disconnect),symbol='BTCUSDm')
        return feed,entered,release
    def test_cleanup_in_progress_blocks_second_request(self):
        feed,entered,release=self.blocking_feed()
        with patch.object(server,'MT5Feed',return_value=feed,create=True):
            first=self.post();self.assertEqual(first.status_code,200)
            try:
                self.assertTrue(entered.wait(1));second=self.post();self.assertEqual(second.status_code,409)
                self.assertEqual(feed.connect.call_count,1)
            finally:release.set();[thread.join(1) for thread in self.owner.threads]
    def test_status_exposes_busy_native_cleanup(self):
        feed,entered,release=self.blocking_feed()
        with patch.object(server,'MT5Feed',return_value=feed,create=True):
            self.post()
            try:
                self.assertTrue(entered.wait(1))
                with server.app.test_client() as client:status=client.get('/api/backtest/status').get_json()
                self.assertTrue(status['worker_busy']);self.assertEqual(status['step'],'error')
            finally:release.set();[thread.join(1) for thread in self.owner.threads]
    def test_failed_job_does_not_serve_persisted_old_results_while_draining(self):
        feed,entered,release=self.blocking_feed()
        with patch.object(server,'MT5Feed',return_value=feed,create=True):
            self.post()
            try:
                self.assertTrue(entered.wait(1))
                with server.app.test_client() as client:response=client.get('/api/backtest/results')
                self.assertEqual(response.status_code,503);self.assertFalse(response.get_json()['ready']);self.assertEqual(self.path.read_text(),'{"old":true}')
            finally:release.set();[thread.join(1) for thread in self.owner.threads]
    def test_retry_allowed_after_cleanup_and_diagnostics_drain(self):
        feed,entered,release=self.blocking_feed()
        with patch.object(server,'MT5Feed',return_value=feed,create=True):
            self.post();self.assertTrue(entered.wait(1));release.set();[thread.join(1) for thread in self.owner.threads]
            self.assertEqual(self.post().status_code,200);[thread.join(1) for thread in self.owner.threads]
            self.assertEqual(feed.connect.call_count,2)
    def test_delayed_fatal_callback_cannot_contaminate_new_job(self):
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def callback(name,message):entered.set();release.wait(3);server._worker_failure(name,message)
        self.owner.on_failure=callback
        feed=NS(connect=Mock(side_effect=SystemExit('native exit')),disconnect=Mock(),symbol='BTCUSDm')
        with patch.object(server,'MT5Feed',return_value=feed,create=True):
            self.post()
            try:
                self.assertTrue(entered.wait(1));self.assertEqual(self.post().status_code,409)
                self.assertEqual(feed.connect.call_count,1)
            finally:release.set();[thread.join(1) for thread in self.owner.threads]
    def capture_worker(self,primary,cleanup):
        captured=[]
        fake_owner=NS(auxiliary_busy=False,start_auxiliary=lambda target:captured.append(target))
        feed=NS(connect=Mock(side_effect=primary),disconnect=Mock(side_effect=cleanup),symbol='BTCUSDm')
        with patch.object(server,'_web_workers',fake_owner),patch.object(server,'MT5Feed',return_value=feed,create=True):
            self.assertEqual(self.post().status_code,200)
        def invoke():
            with patch.object(server,'MT5Feed',return_value=feed,create=True):captured[0]()
        return invoke,feed
    def test_primary_connect_failure_survives_secondary_disconnect_error(self):
        primary=RuntimeError('primary connect');target,feed=self.capture_worker(primary,OSError('secondary disconnect'))
        target();self.assertIn('primary connect',server.bt_state['error']);self.assertNotIn('secondary disconnect',server.bt_state['error']);feed.disconnect.assert_called_once()
    def test_primary_system_exit_identity_survives_disconnect_error(self):
        primary=SystemExit('primary exit');target,feed=self.capture_worker(primary,OSError('secondary disconnect'))
        with self.assertRaises(SystemExit) as caught:target()
        self.assertIs(caught.exception,primary);feed.disconnect.assert_called_once()
    def test_primary_keyboard_interrupt_survives_secondary_disconnect_interruption(self):
        primary=KeyboardInterrupt('primary interrupt');target,feed=self.capture_worker(primary,SystemExit('secondary disconnect'))
        with self.assertRaises(KeyboardInterrupt) as caught:target()
        self.assertIs(caught.exception,primary);feed.disconnect.assert_called_once()
    def test_bad_note_handler_does_not_replace_primary_diagnosis(self):
        primary=BrokenNotesError('primary connect');target,feed=self.capture_worker(primary,OSError('secondary disconnect'))
        target();self.assertIn('primary connect',server.bt_state['error']);feed.disconnect.assert_called_once()
    def test_broken_primary_format_does_not_leave_running_state(self):
        primary=BrokenFormat('primary connect');target,feed=self.capture_worker(primary,None)
        target();self.assertFalse(server.bt_state['running']);self.assertEqual(server.bt_state['step'],'error');self.assertIn('BrokenFormat',server.bt_state['error'])
    def test_startup_error_publication_keeps_admission_lock_owned(self):
        observed=[];original=server.error_text
        def diagnostic(exc):
            observed.append(getattr(server.bt_lock,'_is_owned',lambda:False)())
            return original(exc)
        fake_owner=NS(auxiliary_busy=False,start_auxiliary=Mock(side_effect=RuntimeError('allocation')))
        with patch.object(server,'_web_workers',fake_owner),patch.object(server,'error_text',side_effect=diagnostic):
            response=self.post()
        self.assertEqual(response.status_code,503);self.assertEqual(observed,[True]);self.assertFalse(server.bt_state['running'])
    def test_auth_and_origin_checks_still_precede_admission(self):
        server.api_token='a'*32
        with server.app.test_client() as client:
            self.assertEqual(client.post('/api/backtest/run').status_code,401)
            self.assertEqual(client.post('/api/backtest/run',headers={'X-BTCUSD-API-Token':'a'*32,'Origin':'https://evil.example'}).status_code,403)

class BacktestDrainPageTests(unittest.TestCase):
    def run_js(self,names,commands,payload=None):
        import test_v3_9_42_backtest_lifecycle as fixture
        path=Path(server.__file__).resolve().parent/'tests'/'test_v3_9_42_backtest_lifecycle.py'
        with patch.object(fixture,'__file__',str(path)):
            fixture.BacktestPageTests().run_js(names,commands,payload)
    def test_failed_but_draining_poll_keeps_controls_disabled(self):
        self.run_js(['startPolling'],"startPolling();await timers[0]();if(!document.getElementById('run-btn').disabled||timers.length!==2||rendered.length)throw Error('drain released controls');",{'running':False,'worker_busy':True,'step':'error','error':'connect failed'})
    def test_initial_draining_status_does_not_read_old_results(self):
        self.run_js(['checkRunningStatus','startPolling','loadResults'],"let calls=0;fetch=async()=>{calls++;return {ok:true,json:async()=>({running:false,worker_busy:true,step:'error',error:'connect failed'})}};await checkRunningStatus();if(calls!==1||!timers.length||!document.getElementById('run-btn').disabled||rendered.length)throw Error('drain fetched old results');")
    def test_error_is_finalized_only_after_worker_drain(self):
        self.run_js(['startPolling'],"let calls=0;fetch=async()=>({ok:true,json:async()=>({running:false,worker_busy:++calls===1,step:'error',error:'connect failed'})});startPolling();await timers[0]();if(!document.getElementById('run-btn').disabled)throw Error('early retry');await timers[1]();if(document.getElementById('run-btn').disabled||rendered.length)throw Error('drained failure stuck');")

if __name__=='__main__':unittest.main()
