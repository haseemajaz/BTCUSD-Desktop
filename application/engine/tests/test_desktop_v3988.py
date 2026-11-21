"""Fake MT5 only: no terminal login, real quotes, credentials or real orders."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
import copy
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP))
from auto_trader import AutoTrader, Limits, Journal, Blocked, MAGIC, account_key
from desktop_host import PublicationSource, DesktopHost
# desktop_app historically switches cwd at import; keep test discovery's cwd.
_prior = os.getcwd()
from desktop_app import SingleInstance, SetupAPI
os.chdir(_prior)
UTC = timezone.utc


class FakeBroker:
    ACCOUNT_TRADE_MODE_DEMO=0
    SYMBOL_TRADE_MODE_FULL=4
    SYMBOL_FILLING_FOK=1
    ORDER_TYPE_BUY=0
    ORDER_TYPE_SELL=1
    TRADE_ACTION_DEAL=1
    ORDER_TIME_GTC=0
    ORDER_FILLING_FOK=0
    TRADE_RETCODE_DONE=10009
    def __init__(self, now):
        self.api=self;self.symbol='BTCUSD';self.lock=threading.RLock();self.now=now
        self.account=NS(login=123,server='Fake-Demo',currency='USD',trade_mode=0,
                        trade_allowed=True,trade_expert=True,equity=10000.,margin_free=9000.)
        self.terminal=NS(connected=True,trade_allowed=True,tradeapi_disabled=False)
        self.info=NS(currency_base="BTC",currency_profit="USD",trade_mode=4,filling_mode=1,point=.01,trade_tick_size=.01,
          trade_tick_value=.01,trade_tick_value_loss=.01,volume_min=.01,volume_max=100.,volume_step=.01,
          digits=2,trade_stops_level=10,trade_freeze_level=0)
        self.positions=();self.orders=();self.sends=[];self.check=NS(retcode=0)
        self.response='DONE';self.margin=10.;self.on_check=lambda:None
        self.on_send=lambda:None;self.unprotected=False
    def generation(self):return 1
    def tick(self):return dict(bid=100.,ask=100.1,time=self.now(),mid=100.05,spread=100.1-100.)
    def account_info(self):return self.account
    def terminal_info(self):return self.terminal
    def symbol_info(self,s):return self.info
    def positions_get(self,**kw):return self.positions
    def orders_get(self,**kw):return self.orders
    def order_calc_profit(self,typ,symbol,vol,entry,stop):return (stop-entry)*vol if typ==0 else (entry-stop)*vol
    def order_calc_margin(self,*args):return self.margin
    def order_check(self,req):self.on_check();return self.check
    def order_send(self,req):
        self.sends.append(copy.deepcopy(req));self.on_send()
        if self.response=='ERROR':raise OSError('fake native timeout')
        if self.response=='NONE':return None
        code=10009 if self.response=='DONE' else 10010
        self.positions=(NS(magic=MAGIC,type=req['type'],volume=req['volume'],sl=0 if self.unprotected else req['sl'],tp=req['tp']),)
        return NS(retcode=code,volume=req['volume'],order=99,deal=88)
    def close(self):pass


class FakeSource:
    def __init__(self, snapshot):self.snapshot=snapshot;self.ready=True;self.change=False
    def capture(self):return copy.deepcopy(self.snapshot)
    def valid(self,s):return self.ready
    @contextmanager
    def guard(self,s):
        if self.change or not self.ready:raise Blocked('Publication changed')
        yield lambda:self.ready and not self.change


class DemoExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);(self.path/'news_calendar.csv').write_text('time_utc,currency,impact,title\n')
        self.when=datetime(2026,10,20,12,0,0,tzinfo=UTC)
        self.clock=lambda:self.when
        self.b=FakeBroker(self.clock)
        self.s=FakeSource(dict(symbol='BTCUSD',feed_generation=1,account=dict(login=123,server='Fake-Demo',currency='USD'),
            diag=dict(final_vote=dict(side='BUY',conflict=False,agreeing_groups=2)),signals=[]))
        self.j=Journal(self.path/'journal.sqlite3')
        self.t=AutoTrader(self.b,self.s,self.j,self.path,clock=self.clock)
        self.limits=Limits(.25,1.,1.,3)
    def arm(self):return self.t.arm(self.limits,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
    def signal(self,**changes):
        # New M1 confirmation closes one second AFTER arming.
        self.when+=timedelta(seconds=2)
        row=dict(event_id='M1:BUY:test:'+self.when.isoformat(),grade='A',confidence=90,
                 signal_time=(self.when-timedelta(seconds=61)).isoformat(),expires_utc=(self.when+timedelta(seconds=10)).isoformat(),
                 timeframe='M1',lifecycle_status='ACTIONABLE',direction='BULLISH',signal='BUY',
                 name='Hammer',type='CANDLE',setup_entry=100.,sl=90.,tp=125.,setup_atr=5.,entry_mode='CONFIRMED_MARKET')
        row.update(changes);self.s.snapshot['signals']=[row];return row
    def test_default_disarmed(self):self.assertFalse(self.t.step());self.assertEqual(self.b.sends,[])
    def test_happy_path_sends_one_protected_demo_order(self):
        self.arm();self.signal();self.assertTrue(self.t.step());self.assertEqual(len(self.b.sends),1)
        req=self.b.sends[0];self.assertEqual(req['sl'],90);self.assertEqual(req['tp'],125)
        self.assertLessEqual(req['volume'],self.limits.lot_cap);self.assertFalse(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_lot_risk_and_rounding_cap(self):
        self.limits=Limits(.01,.073,1.,3);self.arm();self.signal();self.assertTrue(self.t.step())
        req=self.b.sends[0];self.assertEqual(req['volume'],.07);self.assertLessEqual(req['volume']*10.3,1.)
    def test_cannot_round_up_to_minimum(self):
        self.limits=Limits(.001,.001,1.,3);self.arm();self.signal();self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_live_and_contest_never_arm(self):
        for mode in (1,2,True,'0',None):
            with self.subTest(mode=mode):
                self.b.account.trade_mode=mode
                with self.assertRaises((Blocked,TypeError)):self.arm()
                self.assertFalse(self.t.armed)
    def test_live_switch_after_arm_blocks(self):
        self.arm();self.signal();self.b.account.trade_mode=2;self.assertFalse(self.t.step());self.assertFalse(self.t.armed)
    def test_account_pin_changes(self):
        for field,value in [('login',124),('server','Other-Demo'),('currency','EUR')]:
            with self.subTest(field=field):
                self.setUp();self.arm();self.signal();setattr(self.b.account,field,value)
                self.assertFalse(self.t.step());self.assertFalse(self.t.armed);self.assertFalse(self.b.sends)
    def test_confirmation_required(self):
        for confirm,review in [('123',True),(dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),False),(dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),1),('',True)]:
            with self.subTest(confirm=confirm,review=review):
                with self.assertRaises(Blocked):self.t.arm(self.limits,confirmation=confirm,news_reviewed=review)
    def test_missing_or_malformed_news_blocks(self):
        for content in [None,'bad\n','time_utc,currency,impact,title\ninvalid,USD,HIGH,event\n']:
            with self.subTest(content=content):
                p=self.path/'news_calendar.csv'
                if content is None:p.unlink(missing_ok=True)
                else:p.write_text(content)
                with self.assertRaises((Blocked,ValueError)):self.arm()
    def test_news_window_blocks(self):
        self.arm();self.signal();(self.path/'news_calendar.csv').write_text('time_utc,currency,impact,title\n'+self.when.isoformat()+',USD,HIGH,Fake event\n')
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_expired_prearm_and_malformed_candidates_skip(self):
        for changes in [dict(expires_utc='2020-01-01T00:00:00+00:00'),dict(signal_time='2026-10-20T11:58:00+00:00'),dict(lifecycle_status='WATCHLIST'),dict(grade='C'),dict(confidence=20),dict(type='INVALID'),dict(entry_mode='WATCHLIST'),dict(direction='BEARISH'),dict(signal_time='2026-10-20T12:00:00'),dict(setup_entry=float('nan'))]:
            with self.subTest(changes=changes):
                self.setUp();self.arm();self.signal(**changes);self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_signal_future_unclosed_blocks(self):
        self.arm();self.signal(signal_time=self.when.isoformat());self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_existing_positions_orders_or_unknown_state(self):
        for attr,value in [('positions',(NS(magic=0),)),('orders',(NS(ticket=1),)),('positions',None),('orders',None)]:
            with self.subTest(attr=attr,value=value):
                self.setUp();self.arm();self.signal();setattr(self.b,attr,value);self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_failed_order_check_never_sends(self):
        for value in [None,NS(retcode=10019),NS(retcode=True),NS(retcode='0')]:
            with self.subTest(value=value):
                self.setUp();self.arm();self.signal();self.b.check=value;self.assertFalse(self.t.step());self.assertFalse(self.b.sends);self.assertFalse(self.t.armed)
    def test_uncertain_results_persist_and_never_retry(self):
        for response in ['NONE','ERROR','PARTIAL']:
            with self.subTest(response=response):
                self.setUp();self.arm();self.signal();self.b.response=response
                self.assertFalse(self.t.step());self.assertEqual(len(self.b.sends),1);self.assertFalse(self.t.armed)
                self.t.step();self.assertEqual(len(self.b.sends),1)
                self.b.positions=()
                with self.assertRaises(Blocked):self.arm()
    def test_unverified_protection_blocks_rearm(self):
        self.arm();self.signal();self.b.unprotected=True;self.assertFalse(self.t.step());self.assertFalse(self.t.armed)
        self.b.positions=()
        with self.assertRaises(Blocked):self.arm()
    def test_intent_is_durable_before_native_send(self):
        def verify():
            with self.j.db() as db:self.assertEqual(db.execute('SELECT status FROM intents').fetchone()[0],'INTENT')
        self.b.on_send=verify;self.arm();self.signal();self.assertTrue(self.t.step())
    def test_durable_reservation_failure_never_sends(self):
        self.arm();self.signal()
        with patch.object(self.j,'reserve',side_effect=OSError('disk full')):self.assertFalse(self.t.step())
        self.assertFalse(self.b.sends);self.assertFalse(self.t.armed)
    def test_durable_outcome_failure_blocks_rearm(self):
        self.arm();self.signal()
        with patch.object(self.j,'finish',side_effect=OSError('disk full')):self.assertFalse(self.t.step())
        self.assertEqual(len(self.b.sends),1);self.b.positions=()
        with self.assertRaises(Blocked):self.arm()
    def test_duplicate_event_across_restart(self):
        self.arm();row=self.signal();self.assertTrue(self.t.step());self.b.positions=()
        replacement=AutoTrader(self.b,self.s,Journal(self.j.path),self.path,clock=self.clock)
        replacement.arm(self.limits,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
        self.assertFalse(replacement.step());self.assertEqual(len(self.b.sends),1)
    def test_daily_count_and_reserved_budget_do_not_reset(self):
        self.limits=Limits(.25,1.,1.,1);self.arm();self.signal();self.assertTrue(self.t.step());self.b.positions=()
        self.arm();self.signal();self.assertFalse(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_same_day_limit_cannot_be_loosened(self):
        self.limits=Limits(.25,1.,1.,1);self.arm();self.signal();self.assertTrue(self.t.step());self.b.positions=()
        self.limits=Limits(.25,1.,5.,10);self.arm();self.signal();self.assertFalse(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_equity_drawdown_stops_even_without_signal(self):
        self.arm();self.b.account.equity=9900;self.assertFalse(self.t.step());self.assertFalse(self.t.armed)
    def test_session_expiry_day_rollover_clock_backwards(self):
        for delta in [timedelta(hours=5),timedelta(days=1),timedelta(seconds=-1)]:
            with self.subTest(delta=delta):
                self.setUp();self.arm();self.when+=delta;self.assertFalse(self.t.step());self.assertFalse(self.t.armed)
    def test_permission_checks(self):
        for obj,attr in [('account','trade_allowed'),('account','trade_expert'),('terminal','trade_allowed'),('terminal','connected'),('terminal','tradeapi_disabled')]:
            with self.subTest(attr=attr):
                self.setUp();self.arm();self.signal();setattr(getattr(self.b,obj),attr,attr=='tradeapi_disabled')
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_symbol_and_account_publication_pin(self):
        self.arm();self.signal();self.s.snapshot['account']['login']=124;self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_stale_or_wrong_symbol_publication_waits(self):
        self.arm();self.signal();self.s.ready=False;self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
        self.s.ready=True;self.s.snapshot['symbol']='ETHUSD';self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_vote_must_be_final_independent_and_unconflicted(self):
        self.arm();self.signal()
        for vote in [{},dict(side='BUY',conflict=True,agreeing_groups=2),dict(side='BUY',conflict=False,agreeing_groups=1),dict(side='WAIT',conflict=False,agreeing_groups=4)]:
            self.s.snapshot['diag']['final_vote']=vote;self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_quote_and_analysis_changed_during_check(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.s,'change',True)
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_account_changed_during_check(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b.account,'trade_mode',2)
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_slow_preflight_never_sends(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self,'when',self.when+timedelta(seconds=3))
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_new_position_during_check_blocks(self):
        self.arm();self.signal();self.b.on_check=lambda:setattr(self.b,'positions',(NS(magic=0),))
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_margin_or_grid_or_filling_invalid(self):
        for changes in [('margin',10000),('filling_mode',0),('trade_stops_level',2000),('trade_tick_size',3)]:
            with self.subTest(changes=changes):
                self.setUp();self.arm();self.signal()
                if changes[0]=='margin':self.b.margin=changes[1]
                else:setattr(self.b.info,*changes)
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_invalid_loss_calculation(self):
        for v in [None,0,float('nan'),1]:
            with self.subTest(value=v):
                self.setUp();self.arm();self.signal();self.b.order_calc_profit=lambda *a:v
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_stop_prevents_new_entries_without_closing_positions(self):
        self.arm();self.signal();self.t.stop();self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_stop_waits_for_inflight_submission_then_disarms(self):
        self.arm();self.signal();entered=threading.Event();release=threading.Event();stopped=threading.Event()
        def wait():entered.set();release.wait(3)
        self.b.on_send=wait
        thread=threading.Thread(target=self.t.step);thread.start();self.assertTrue(entered.wait(2))
        other=threading.Thread(target=lambda:(self.t.stop(),stopped.set()));other.start()
        self.assertFalse(stopped.wait(.05));release.set();thread.join(3);other.join(3)
        self.assertTrue(stopped.is_set());self.assertFalse(self.t.armed);self.assertEqual(len(self.b.sends),1)
    def test_corrupt_database_fails_closed(self):
        p=self.path/'corrupt.sqlite3';p.write_bytes(b'not a database')
        with self.assertRaises(sqlite3.DatabaseError):Journal(p)
    def test_limits_reject_malformed_values(self):
        for params in [(True,1,1,3),(.25,float('nan'),1,3),(.25,1,1,True),(.25,1,1,3.),(3,1,4,3),(.25,1,6,3),(.25,1,1,11),(.5,1,.1,3),(.25,0,1,3)]:
            with self.subTest(params=params):
                with self.assertRaises(Blocked):Limits(*params)


    def test_sell_uses_bid_and_directional_stop_target(self):
        self.arm();self.s.snapshot['diag']['final_vote']['side']='SELL'
        self.signal(direction='BEARISH',signal='SELL',sl=110.,tp=75.)
        self.assertTrue(self.t.step());req=self.b.sends[0]
        self.assertEqual(req['type'],1);self.assertEqual(req['price'],100.)
        self.assertEqual(req['sl'],110.);self.assertEqual(req['tp'],75.)
    def test_exact_btc_usd_contract_metadata_required(self):
        self.arm();self.signal();self.b.info.currency_base='ETH'
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_stale_future_missing_and_crossed_tick_rejected(self):
        for changes in [dict(time=self.when-timedelta(seconds=30)),dict(time=self.when+timedelta(minutes=5)),dict(time=None),dict(bid=102.,ask=100.),dict(ask=float('nan')),dict(bid=0.)]:
            with self.subTest(changes=changes):
                self.setUp();self.arm();self.signal();original=self.b.tick()
                self.b.tick=lambda:{**original,**changes}
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_quote_changed_during_preflight_never_sends(self):
        self.arm();self.signal();original=self.b.tick
        self.b.on_check=lambda:setattr(self.b,'tick',lambda:{**original(),'bid':100.01})
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_equity_and_margin_rechecked_after_preflight(self):
        for attr,value in [('equity',9999.),('margin_free',8999.),('margin_free',float('nan')),('margin_free',float('inf')),('margin_free',True),('margin_free',-1)]:
            with self.subTest(attr=attr,value=value):
                self.setUp();self.arm();self.signal()
                self.b.on_check=lambda:setattr(self.b.account,attr,value)
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_lifecycle_entry_window_rechecked_after_preflight(self):
        self.arm();self.signal()
        self.when+=timedelta(seconds=13)  # confirmation delay becomes 14 seconds
        self.s.snapshot['signals'][0]['expires_utc']=(self.when+timedelta(minutes=1)).isoformat()
        self.b.on_check=lambda:setattr(self,'when',self.when+timedelta(seconds=2))
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_rejected_order_is_never_retried_or_filling_fallback(self):
        self.arm();self.signal();self.b.response='REJECTED'
        self.assertFalse(self.t.step());self.assertFalse(self.t.step())
        self.assertEqual(len(self.b.sends),1)
        self.assertEqual(self.b.sends[0]['type_filling'],self.b.ORDER_FILLING_FOK)
    def test_grid_alignment_does_not_quietly_move_levels(self):
        self.arm();row=self.signal(sl=90.001);before=row.copy()
        self.assertFalse(self.t.step());self.assertFalse(self.b.sends);self.assertEqual(row,before)
    def test_zero_missing_negative_nonfinite_margin_rejected(self):
        for margin in [None,-1,float('nan'),float('inf')]:
            with self.subTest(margin=margin):
                self.setUp();self.arm();self.signal();self.b.margin=margin
                self.assertFalse(self.t.step());self.assertFalse(self.b.sends)
    def test_worker_start_close_stays_disarmed(self):
        self.t.start_worker();self.assertTrue(self.t.thread.is_alive());self.t.close()
        self.assertFalse(self.t.thread.is_alive());self.assertFalse(self.t.armed)
    def test_journal_account_namespace_prevents_cross_account_reset(self):
        self.arm();row=self.signal();self.assertTrue(self.t.step())
        self.assertTrue(self.j.seen(self.t.key,row['event_id']))
        self.b.account.login=124;self.assertNotEqual(account_key(self.b.account),self.t.key)
    def test_reserved_risk_caps_total_even_if_equity_is_unchanged(self):
        self.limits=Limits(.25,100.,.3,10);self.arm();self.signal();self.assertTrue(self.t.step())
        self.b.positions=();self.signal();self.assertFalse(self.t.step());self.assertEqual(len(self.b.sends),1)
    def test_confirming_without_news_file_never_reuses_previous_armed_state(self):
        self.arm();(self.path/'news_calendar.csv').unlink()
        with self.assertRaises(Blocked):self.arm()
        self.assertFalse(self.t.armed)


class DesktopIntegrationTests(unittest.TestCase):
    def test_single_instance_nonblocking_and_releasable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'app.lock'
            with SingleInstance(p):
                with self.assertRaises(RuntimeError):
                    with SingleInstance(p):pass
            with SingleInstance(p):pass
    def test_popup_bridge_exposes_only_three_intended_operations(self):
        api=SetupAPI(lambda:None)
        self.assertEqual([n for n in dir(api) if not n.startswith('_')],['arm','cancel','preview'])
    def test_popup_policy_allows_native_bridge_dynamic_function_construction(self):
        text=(APP/'trade_setup.html').read_text()
        self.assertIn("script-src 'unsafe-inline' 'unsafe-eval'",text)
        self.assertIn("connect-src 'none'",text)
        self.assertIn("default-src 'none'",text)
    def test_setup_requires_exact_fields_and_is_single_use(self):
        trader=NS(preview=lambda:dict(login=123),arm=lambda *a,**k:dict(armed=True))
        stop=[];api=SetupAPI(lambda:trader,lambda:stop.append(True))
        self.assertTrue(api.preview()['ok']);self.assertFalse(api.arm({})['ok'])
        payload=dict(risk_pct=.25,lot_cap=.01,daily_loss_pct=1.,max_trades=3,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
        self.assertTrue(api.arm(payload)['ok']);self.assertFalse(api.arm(payload)['ok'])
        api._deactivate();self.assertFalse(stop);self.assertFalse(api.preview()['ok'])
    def test_closing_setup_cancels_pending_arm(self):
        started=threading.Event();release=threading.Event();stopped=[]
        def arm(*a,**kw):started.set();release.wait(3);return dict(armed=True)
        api=SetupAPI(lambda:NS(arm=arm),lambda:stopped.append(True));out=[]
        payload=dict(risk_pct=.25,lot_cap=.01,daily_loss_pct=1.,max_trades=3,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
        worker=threading.Thread(target=lambda:out.append(api.arm(payload)));worker.start();self.assertTrue(started.wait(2))
        closer=threading.Thread(target=api._deactivate);closer.start();self.assertTrue(api._cancelled.wait(2));release.set();worker.join(3);closer.join(3)
        self.assertFalse(out[0]['ok']);self.assertTrue(stopped)
    def test_publication_guard_pins_cycle_and_stale_state(self):
        now=datetime.now(UTC)
        server=NS(state_lock=threading.Lock(),_server_stop=threading.Event(),SCAN_INTERVAL=8,
            state=dict(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=now.isoformat(),symbol='BTCUSD',signals=[],account={}))
        source=PublicationSource(server);snap=copy.deepcopy(server.state)
        with source.guard(snap):pass
        server.state['symbol']='OTHER'
        with self.assertRaises(Blocked):
            with source.guard(snap):pass
    def test_host_health_cookie_and_origin_boundary(self):
        from flask import Flask
        app=Flask('desktop-test');app.add_url_rule('/',view_func=lambda:'<html><body>Dashboard</body></html>')
        app.add_url_rule('/api/system/status',endpoint='system_status',view_func=lambda:dict(mode='RESEARCH / SHADOW',execution_enabled=False,protections=['No automatic order execution','Daily and portfolio risk limits']))
        workers=NS(start=lambda:None,stop=lambda:True)
        server=NS(app=app,_web_workers=workers)
        host=DesktopHost(server,lambda:dict(armed=False,reason='test'))
        try:
            client=app.test_client();base=host.origin
            self.assertEqual(client.get('/',base_url=base).status_code,403)
            self.assertEqual(client.get('/desktop/health',base_url=base,headers={'X-Desktop-Secret':host.secret}).status_code,200)
            self.assertEqual(client.get('/desktop/health',base_url='http://attacker.invalid',headers={'X-Desktop-Secret':host.secret}).status_code,403)
            self.assertEqual(client.get('/desktop/bootstrap/wrong',base_url=base).status_code,403)
            response=client.get('/desktop/bootstrap/'+host.bootstrap_code,base_url=base)
            self.assertEqual(response.status_code,302);self.assertIn('HttpOnly',response.headers['Set-Cookie']);self.assertIn('SameSite=Strict',response.headers['Set-Cookie'])
            # Round 76: the cookie is a distinct session secret — neither the
            # bootstrap code nor the internal health secret — and the code is
            # single-use.
            self.assertNotIn(host.bootstrap_code,response.headers['Set-Cookie']);self.assertNotIn(host.secret,response.headers['Set-Cookie'])
            self.assertEqual(client.get('/desktop/bootstrap/'+host.bootstrap_code,base_url=base).status_code,403)
            response=client.get('/',base_url=base);self.assertEqual(response.status_code,200);self.assertIn(b'DEMO execution only',response.data)
            self.assertEqual(client.get('/',base_url=base,headers={'Origin':'https://attacker.invalid'}).status_code,403)
            self.assertEqual(client.get('/desktop/execution-status',base_url=base).json['armed'],False)
            payload=client.get('/api/system/status',base_url=base).json
            self.assertFalse(payload['execution_enabled']);self.assertEqual(payload['mode'],'DEMO AUTO / RESEARCH')
            self.assertNotIn('No automatic order execution',payload['protections'])
            host.start();self.assertTrue(host.thread.is_alive());self.assertNotEqual(host.http.server_port,5000)
        finally:host.close()
        self.assertFalse(host.thread.is_alive())
    def test_host_worker_start_failure_closes_socket(self):
        from flask import Flask
        def fail():raise RuntimeError('fake worker startup failure')
        host=DesktopHost(NS(app=Flask('failure'),_web_workers=NS(start=fail,stop=lambda:True)),lambda:{})
        with self.assertRaisesRegex(RuntimeError,'startup failure'):host.start()
        self.assertEqual(host.http.socket.fileno(),-1)
    def test_root_has_exactly_one_runner(self):
        # Round 74: root gained documentation files (README.md, LICENSE,
        # THIRD-PARTY-NOTICES.md, pyproject.toml, requirements-dev.txt).
        # The invariant that matters is unchanged: exactly one RUNNER.
        files=[p.name for p in APP.parent.iterdir() if p.is_file()]
        self.assertEqual([f for f in files if f.endswith('.bat')],['RUN_BTCUSD.bat'])
    def test_no_http_execution_or_external_browser_launch(self):
        for file in ('desktop_app.py','desktop_host.py','bootstrap.py'):
            text=(APP/file).read_text()
            self.assertNotIn('webbrowser.open',text)
        self.assertNotIn('@app.post', (APP/'desktop_host.py').read_text())
    def test_desktop_startup_requires_main_thread_backend_and_no_auto_arm(self):
        text=(APP/'desktop_app.py').read_text();self.assertIn("gui='edgechromium'",text)
        self.assertIn('private_mode=True',text)
        self.assertNotIn('trader.arm(',text)


class NativeBuilderDoubleTests(unittest.TestCase):
    """Real controller/host + window/backend doubles, NOT native GUI evidence."""
    def exercise(self, backend_failure=False):
        from flask import Flask
        import desktop_app
        import auto_trader
        import types
        windows=[];menus=[];calls=[]
        class Event:
            def __init__(self):self.callbacks=[]
            def __iadd__(self,fn):self.callbacks.append(fn);return self
            def fire(self):
                for fn in self.callbacks:fn()
        class Window:
            def __init__(self,title,url=None,**kw):
                self.title,self.url,self.kw=title,url,kw;self.destroyed=False
                self.events=NS(closing=Event(),closed=Event());self.exposed={}
            def expose(self,*functions):self.exposed.update({f.__name__:f for f in functions})
            def destroy(self):
                if not self.destroyed:
                    self.events.closing.fire();self.destroyed=True;self.events.closed.fire()
            def show(self):pass
            def create_confirmation_dialog(self,*a):return False
        def create(title,url=None,**kw):
            window=Window(title,url,**kw);windows.append(window);return window
        class Menu:
            def __init__(self,title,items):self.title,self.items=title,items
        class Action:
            def __init__(self,title,fn):self.title,self.function=title,fn
        def start(**kw):
            self.assertEqual(threading.current_thread(),threading.main_thread())
            self.assertEqual(kw['gui'],'edgechromium');self.assertTrue(kw['private_mode'])
            self.assertTrue(windows[0].url.startswith('http://127.0.0.1:'))
            self.assertNotIn('js_api',windows[0].kw)
            if backend_failure:raise RuntimeError('fake WebView2 missing')
            menu=kw['menu'][0];menu.items[0].function()
            self.assertEqual(len(windows),2);api=NS(**windows[1].exposed)
            self.assertNotIn('js_api',windows[1].kw)
            self.assertEqual(set(windows[1].exposed),{'preview','arm','cancel'})
            self.assertTrue(api.preview()['ok'])
            payload=dict(risk_pct=.25,lot_cap=.01,daily_loss_pct=1.,max_trades=3,confirmation=dict(login=123,server='Fake-Demo',currency='USD',symbol='BTCUSD'),news_reviewed=True)
            self.assertTrue(api.arm(payload)['ok'])
            self.assertTrue(traders[0].armed)
            windows[1].destroy();self.assertTrue(traders[0].armed)
            menu.items[1].function();self.assertFalse(traders[0].armed)
            menu.items[0].function();self.assertEqual(len(windows),3)
            self.assertTrue(windows[2].exposed['preview']()['ok'])
            windows[0].events.closing.fire()
        fakeweb=types.ModuleType('webview');fakeweb.create_window=create;fakeweb.start=start
        fakemenu=types.ModuleType('webview.menu');fakemenu.Menu=Menu;fakemenu.MenuAction=Action;fakemenu.MenuSeparator=lambda:None
        now=lambda:datetime.now(UTC)
        fake_server=types.ModuleType('server');fake_server.app=Flask('native-builder');fake_server.SCAN_INTERVAL=8
        fake_server._server_stop=threading.Event();fake_server.state_lock=threading.Lock()
        fake_server.state=dict(connected=True,publication_state='READY',symbol='BTCUSD',feed_generation=1,last_success_monotonic=time.monotonic(),
                              quote_time_utc=now().isoformat(),signals=[],account=dict(login=123,server='Fake-Demo',currency='USD'))
        fake_server._capture_publication=lambda:(copy.deepcopy(fake_server.state),dict(ready=True))
        fake_server._publication_gate=lambda s:dict(ready=True)
        fake_server._finish_publication=lambda s,g:dict(ready=True)
        fake_server._web_workers=NS(start=lambda:calls.append('start'),stop=lambda:(calls.append('stop') or True))
        traders=[];real=auto_trader.AutoTrader
        def make(*a,**kw):
            obj=real(*a,**kw);traders.append(obj);return obj
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);app=root/'application';engine=app/'engine';(engine/'data').mkdir(parents=True)
            (engine/'data/news_calendar.csv').write_text('time_utc,currency,impact,title\n')
            (app/'trade_setup.html').write_text((APP/'trade_setup.html').read_text())
            with patch.dict(sys.modules,{'webview':fakeweb,'webview.menu':fakemenu,'server':fake_server}), \
                 patch.object(desktop_app,'ROOT',root),patch.object(desktop_app,'APP',app),patch.object(desktop_app,'ENGINE',engine), \
                 patch.object(desktop_app,'os',NS(name='nt',startfile=lambda p:None,chdir=lambda p:None)), \
                 patch.object(desktop_app,'SingleInstance',lambda p:__import__('contextlib').nullcontext()), \
                 patch.object(auto_trader,'MT5Broker',lambda s:FakeBroker(now)),patch.object(auto_trader,'AutoTrader',make):
                if backend_failure:
                    with self.assertRaisesRegex(RuntimeError,'WebView2 missing'):desktop_app.run()
                else:desktop_app.run()
            self.assertEqual(calls,['start','stop'])
            for trader in traders:
                self.assertFalse(trader.armed);self.assertFalse(trader.thread.is_alive());self.assertFalse(trader.broker.sends)
    def test_full_controller_constructs_popup_and_closes_cleanly_with_doubles(self):self.exercise()
    def test_backend_failure_stops_server_and_never_opens_browser_with_doubles(self):self.exercise(backend_failure=True)
    def test_native_mode_explicitly_refused_on_non_windows(self):
        import desktop_app
        with patch.object(desktop_app,'os',NS(name='posix')):
            with self.assertRaisesRegex(RuntimeError,'Windows only'):desktop_app.run()


if __name__=='__main__':unittest.main()
