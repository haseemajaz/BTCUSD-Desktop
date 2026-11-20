"""v89 safety regressions; fake broker only, never native financial execution."""
from test_desktop_v3988 import DemoExecutionTests as _Fixture, FakeBroker, FakeSource, NS, UTC, APP
from auto_trader import AutoTrader, Limits, Journal, Blocked
from desktop_app import SetupAPI, SetupControl, expose_setup
from desktop_host import DesktopHost, safe_token_equal
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
import unittest, threading, tempfile, subprocess, sys, os, json

# Reuse fixture functions, not inherited old test methods/counts.
class SendBoundaryTests(unittest.TestCase):
    setUp= _Fixture.setUp
    arm= _Fixture.arm
    signal= _Fixture.signal
    def after_reserve(self,fn):
        reserve=self.j.reserve
        def wrapped(*args):reserve(*args);fn()
        self.j.reserve=wrapped
    def assert_not_sent(self):
        self.assertFalse(self.t.step());self.assertEqual(self.b.sends,[]);self.assertFalse(self.t.armed)
        with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'NOT_SENT')
    def test_storage_delay_never_sends_stale_order(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self,'when',self.when+timedelta(seconds=20)));self.assert_not_sent()
    def test_stop_after_reservation_never_sends(self):
        self.arm();self.signal();self.after_reserve(lambda:self.t._session_cancel.set());self.assert_not_sent()
    def test_equity_deterioration_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b.account,'equity',9900.));self.assert_not_sent()
    def test_margin_deterioration_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b.account,'margin_free',8999.));self.assert_not_sent()
    def test_account_switch_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b.account,'login',124));self.assert_not_sent()
    def test_real_account_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b.account,'trade_mode',2));self.assert_not_sent()
    def test_quote_movement_after_reservation_blocks(self):
        self.arm();self.signal();tick=self.b.tick
        self.after_reserve(lambda:setattr(self.b,'tick',lambda:{**tick(),'bid':99.9}));self.assert_not_sent()
    def test_position_created_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b,'positions',(NS(ticket=1),)));self.assert_not_sent()
    def test_pending_order_created_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b,'orders',(NS(ticket=1),)));self.assert_not_sent()
    def test_expired_publication_lease_after_reservation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.s,'ready',False));self.assert_not_sent()
    def test_reconnected_feed_generation_blocks(self):
        self.arm();self.signal();self.after_reserve(lambda:setattr(self.b,'generation',lambda:2));self.assert_not_sent()
    def test_boolean_generation_cannot_authorize_send(self):
        self.s.snapshot['feed_generation']=True;self.arm();self.signal();self.assert_not_sent()
    def test_boolean_agreement_not_two_independent_groups(self):
        self.arm();self.signal();self.s.snapshot['diag']['final_vote']['agreeing_groups']=True
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_not_sent_event_is_not_retried_after_rearm(self):
        self.arm();self.signal();self.after_reserve(lambda:self.t._session_cancel.set());self.assert_not_sent()
        self.arm();self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_daily_tightening_survives_reopen_and_higher_request(self):
        self.arm();self.t.arm(Limits(.25,1.,.3,1),confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
        reopened=Journal(self.j.path);row=reopened.day(self.t.key,self.t.day_key,10000,self.limits)
        self.assertEqual(row,(10000.,.3,1))
    def test_finish_missing_intent_fails_closed(self):
        with self.assertRaises(Blocked):self.j.finish('key','missing','DONE',{})
    def test_finish_duplicate_transition_fails_closed(self):
        self.arm();self.signal();self.assertTrue(self.t.step())
        with self.assertRaises(Blocked):self.j.finish(self.t.key,self.s.snapshot['signals'][0]['event_id'],'DONE',{})
    def test_corrupt_stored_daily_controls_fail_closed(self):
        self.arm()
        with self.j.db() as db:db.execute('UPDATE days SET loss_pct=-1')
        with self.assertRaises(Blocked):self.j.day(self.t.key,self.t.day_key,10000,self.limits)
    def test_negative_stored_risk_fails_closed(self):
        self.arm();self.signal();self.assertTrue(self.t.step())
        with self.j.db() as db:db.execute('UPDATE intents SET risk=-1')
        with self.assertRaises(Blocked):self.j.reserve(self.t.key,'next',self.t.day_key,1,{},10000,self.limits)
    def test_closed_trader_cannot_rearm(self):
        self.arm();self.t.close()
        with self.assertRaises(Blocked):self.arm()
        self.assertFalse(self.t.armed)
    def test_closed_trader_cannot_start_worker(self):
        self.t.close()
        with self.assertRaises(RuntimeError):self.t.start_worker()
    def test_failed_worker_start_can_be_closed(self):
        with patch('threading.Thread.start',side_effect=RuntimeError('start failed')):
            with self.assertRaisesRegex(RuntimeError,'start failed'):self.t.start_worker()
        self.t.close();self.assertTrue(self.t.shutdown.is_set());self.assertFalse(self.t.armed)
    def test_old_setup_stop_cannot_disarm_new_session(self):
        old=threading.Event();new=threading.Event()
        self.t.arm(self.limits,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True,cancel_event=old)
        self.t.arm(self.limits,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True,cancel_event=new)
        self.t.stop_if_session(old);self.assertTrue(self.t.armed);self.assertFalse(new.is_set())
    def test_stop_revokes_before_waiting_for_owner_lock(self):
        self.arm();entered=threading.Event()
        def stop():entered.set();self.t.stop()
        with self.t.lock:
            thread=threading.Thread(target=stop);thread.start();self.assertTrue(entered.wait(2))
            self.assertTrue(self.t._session_cancel.wait(2))
        thread.join(2);self.assertFalse(thread.is_alive());self.assertFalse(self.t.armed)
    def test_cancel_during_arm_cannot_commit(self):
        permit=threading.Event();original=self.t._news
        def news(now):original(now);permit.set()
        self.t._news=news
        with self.assertRaises(Blocked):self.t.arm(self.limits,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True,cancel_event=permit)
        self.assertFalse(self.t.armed)

class ControlAndHostTests(unittest.TestCase):
    def test_global_stop_revokes_pending_popup(self):
        control=SetupControl();permit=control.new();control.revoke();called=[]
        api=SetupAPI(lambda:called.append(1),cancel_event=permit)
        self.assertFalse(api.arm({})['ok']);self.assertEqual(called,[])
    def test_replacement_revokes_previous_popup_only(self):
        control=SetupControl();old=control.new();new=control.new()
        self.assertTrue(old.is_set());self.assertFalse(new.is_set())
    def test_closed_control_refuses_new_setup(self):
        control=SetupControl();control.revoke(closing=True)
        with self.assertRaises(RuntimeError):control.new()
    def test_exposes_only_three_wrappers_no_controller_object(self):
        exposed=[];window=NS(expose=lambda *f:exposed.extend(f));api=SetupAPI(lambda:NS(preview=lambda:{'mode':'DEMO'}))
        expose_setup(window,api);self.assertEqual({f.__name__ for f in exposed},{'preview','arm','cancel'})
        self.assertFalse(hasattr(window,'_js_api'));self.assertTrue(exposed[0]()['ok'])
    def test_ascii_tokens_constant_time_comparison_safe_types(self):
        for a,b in [('é','x'),('x','é'),(None,'x'),(1,'1')]:self.assertFalse(safe_token_equal(a,b))
        self.assertTrue(safe_token_equal('abc','abc'));self.assertFalse(safe_token_equal('abc','abd'))
    def test_unicode_bootstrap_path_denied_not_server_error(self):
        from flask import Flask
        server=NS(app=Flask('unicode-token'),_web_workers=NS(stop=lambda:True))
        host=DesktopHost(server,lambda:{'armed':False});self.addCleanup(host.close)
        response=server.app.test_client().get('/desktop/bootstrap/é',base_url=host.origin)
        self.assertEqual(response.status_code,403)
    def test_socket_close_failure_still_stops_scanner(self):
        calls=[];host=DesktopHost.__new__(DesktopHost);host.thread=None;host.started=True
        def fail():raise OSError('socket close')
        host.http=NS(server_close=fail);host.server=NS(_web_workers=NS(stop=lambda:calls.append('stop')))
        with self.assertRaisesRegex(RuntimeError,'socket close'):host.close()
        self.assertEqual(calls,['stop']);self.assertFalse(host.started)
    def test_start_failure_preserves_primary_with_cleanup_note(self):
        host=DesktopHost.__new__(DesktopHost);host.started=False
        def start():raise ValueError('primary startup')
        def cleanup():raise OSError('cleanup failure')
        host.server=NS(_web_workers=NS(start=start));host.close=cleanup
        with self.assertRaisesRegex(ValueError,'primary startup') as ctx:host.start()
        self.assertIn('cleanup failure',str(ctx.exception.__notes__))
    def test_import_desktop_does_not_change_working_directory(self):
        code='import os,sys;sys.path.insert(0,sys.argv[1]);before=os.getcwd();import desktop_app;assert os.getcwd()==before'
        with tempfile.TemporaryDirectory() as tmp:
            result=subprocess.run([sys.executable,'-c',code,str(APP)],cwd=tmp,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_duplicate_instance_never_opens_or_truncates_logs(self):
        import desktop_app
        with patch.object(desktop_app,'os',NS(name='nt')),patch.object(desktop_app,'SingleInstance',side_effect=RuntimeError('already running')),patch.object(desktop_app,'message'),patch('builtins.open') as opened:
            self.assertEqual(desktop_app.main(),1);opened.assert_not_called()

del _Fixture
if __name__=='__main__':unittest.main()
