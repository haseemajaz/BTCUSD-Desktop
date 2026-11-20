"""Regression probes for quote derivation, broker inputs and decision metadata."""
import copy
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from live_safety import validate_live_quote
from test_mt5_feed_safety import FakeMT5, load_feed
from test_v3_9_23_persistence_publication import pattern, plan, packet, NOW
from trade_ledger import TradeLedger
from fib_fvg_tracker import update_zone_tracker

class QuoteTests(unittest.TestCase):
    def tick(self,**kwargs):return {'bid':100.,'ask':101.,'mid':100.5,'spread':1.,'time':datetime.now(timezone.utc),**kwargs}
    def test_mid_outside_bid_ask_rejected(self):
        self.assertFalse(validate_live_quote(self.tick(mid=999.))['accepted'])
    def test_inconsistent_spread_rejected(self):
        self.assertFalse(validate_live_quote(self.tick(spread=0.))['accepted'])
    def test_large_quote_does_not_hide_real_spread_difference(self):
        self.assertFalse(validate_live_quote(self.tick(bid=1e12,ask=1e12+1,mid=1e12+.5,spread=.5))['accepted'])
    def test_fp_subtraction_residue_accepted(self):
        self.assertTrue(validate_live_quote(self.tick(bid=100.1,ask=100.2,mid=100.15,spread=.1))['accepted'])
    def test_missing_derived_fields_remain_valid(self):
        t=self.tick();del t['mid'];del t['spread'];self.assertTrue(validate_live_quote(t)['accepted'])
    def test_scanner_risk_uses_actual_quote_width_when_spread_missing(self):
        from test_v3_9_20_recovery_publication import bind_method
        obj=NS(feed=NS(symbol='BTCUSD',get_symbol_spec=lambda:{}),_refresh_account=lambda:{'equity':100},risk=NS(build_plan=MagicMock()))
        bind_method(obj,'_build_current_plan');t=self.tick();del t['spread'];obj._build_current_plan(pattern(),t)
        self.assertEqual(obj.risk.build_plan.call_args.kwargs['spread'],1.)

class FeedTests(unittest.TestCase):
    def setUp(self):
        self.fake=FakeMT5();self.module=load_feed(self.fake);self.feed=self.module.MT5Feed(retries=1)
        self.feed._connected=True;self.feed._symbol_ok=True
    def test_boolean_tick_fields_rejected(self):
        for key in ('bid','ask','time'):
            self.fake.tick=NS(bid=.5,ask=2.,time=1700000000);setattr(self.fake.tick,key,True)
            self.feed._symbol_ok=True
            with self.subTest(key=key):self.assertEqual(self.feed.get_tick(),{})
    def test_numeric_string_tick_fields_rejected(self):
        self.fake.tick=NS(bid='100',ask='101',time='1700000000')
        self.assertEqual(self.feed.get_tick(),{})
    def test_unrepresentable_tick_timestamp_fails_closed(self):
        self.fake.tick=NS(bid=100.,ask=101.,time=1e30)
        self.assertEqual(self.feed.get_tick(),{})
    def test_large_finite_mid_does_not_overflow(self):
        self.fake.tick=NS(bid=1e308,ask=1.1e308,time=1700000000)
        t=self.feed.get_tick();self.assertTrue(math.isfinite(t['mid']));self.assertTrue(t['bid']<=t['mid']<=t['ask'])
    def test_rounding_does_not_create_inconsistent_spread(self):
        self.fake.tick=NS(bid=100.004,ask=100.006,time=1700000000)
        t=self.feed.get_tick();self.assertAlmostEqual(t['spread'],t['ask']-t['bid'])
    def test_positive_quotes_rounding_to_zero_rejected(self):
        self.fake.tick=NS(bid=.0001,ask=.0002,time=1700000000)
        self.assertEqual(self.feed.get_tick(),{})
    def test_invalid_precision_rejected(self):
        for digits in (True,'2',2.5,-1,11,None):
            self.fake.symbol_info=lambda symbol: NS(digits=digits)
            self.feed._symbol_ok=True
            with self.subTest(digits=digits):self.assertEqual(self.feed.get_tick(),{})
    def test_invalid_symbol_type_rejected(self):
        for value in (None,123,True):
            with self.subTest(value=value),self.assertRaises(ValueError):self.module.MT5Feed(value,1)
    def test_invalid_history_epoch_returns_unavailable(self):
        self.fake.rates[0]['time']=1e30
        self.assertIsNone(self.feed.get_ohlcv('M1',bars=2))
    def test_boolean_history_numbers_rejected(self):
        for key in ('time','open','tick_volume'):
            self.fake.rates[0]={'time':1700000000,'open':100,'high':102,'low':.5,'close':101,'tick_volume':10}
            self.fake.rates[0][key]=True
            with self.subTest(key=key):self.assertIsNone(self.feed.get_ohlcv('M1',bars=2))
    def test_numeric_string_history_numbers_rejected(self):
        self.fake.rates[0]['open']='100';self.assertIsNone(self.feed.get_ohlcv('M1',bars=2))
    def test_unknown_nonstring_timeframe_returns_unavailable(self):
        self.assertIsNone(self.feed.get_ohlcv([],bars=2))
    def test_malformed_symbol_spec_returns_unavailable(self):
        self.fake.symbol_info=lambda symbol:NS(digits=2)
        self.assertEqual(self.feed.get_symbol_spec(),{})
    def spec(self,**kwargs):return NS(digits=2,trade_tick_size=.01,trade_tick_value=1.,trade_tick_value_loss=1.,volume_min=.01,volume_max=10.,volume_step=.01,**kwargs)
    def test_bad_symbol_spec_numeric_metadata_rejected(self):
        for key,value in [('trade_tick_size',True),('trade_tick_value_loss',float('nan')),('volume_min',-.01),('volume_step',0),('volume_max',.001),('digits',True)]:
            info=self.spec();setattr(info,key,value);self.fake.symbol_info=lambda symbol:info
            with self.subTest(key=key):self.assertEqual(self.feed.get_symbol_spec(),{})

class DecisionMetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
    def test_nonboolean_approval_not_permission_to_open(self):
        p=pattern();sid=self.ledger.record_signal('BTCUSD',p,plan(),{})
        for approved in ('false',1,[],None):
            bad=plan();bad.approved=approved
            with self.subTest(approved=approved),self.assertRaises(ValueError):self.ledger.open_paper_trade(sid,'BTCUSD',p,bad)
    def test_boolean_trade_sizing_rejected(self):
        p=pattern();sid=self.ledger.record_signal('BTCUSD',p,plan(),{})
        for field in ('lots','risk_amount','risk_pct'):
            bad=plan();setattr(bad,field,True)
            with self.subTest(field=field),self.assertRaises(ValueError):self.ledger.open_paper_trade(sid,'BTCUSD',p,bad)
    def test_boolean_signal_confidence_rejected(self):
        p=pattern();p.confidence=True
        with self.assertRaises(ValueError):self.ledger.record_signal('BTCUSD',p,plan(),{})
    def test_nonboolean_signal_approval_rejected(self):
        bad=plan();bad.approved=1
        with self.assertRaises(ValueError):self.ledger.record_signal('BTCUSD',pattern(),bad,{})

class ZoneChronologyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name)/'state.json';self.events=Path(self.tmp.name)/'events.json'
    def run_tracker(self,p,now=NOW):return update_zone_tracker(p,self.state,self.events,now=now)
    def test_future_formed_zone_not_admitted(self):
        self.assertEqual(self.run_tracker(packet(),now=NOW-timedelta(hours=2))['state']['active_count'],0)
    def test_backwards_cycle_rejected_without_writes(self):
        self.run_tracker(packet());previous=self.state.read_bytes()
        with self.assertRaises(ValueError):self.run_tracker(packet(),now=NOW-timedelta(minutes=1))
        self.assertEqual(previous,self.state.read_bytes())
    def test_conflicting_duplicate_zone_rows_not_published(self):
        p=packet();rows=p['timeframes']['H1']['fair_value_gaps'];rows.append({**rows[0],'status':'FILLED'})
        with self.assertRaises(ValueError):self.run_tracker(p)
        self.assertFalse(self.state.exists())
    def test_nonboolean_inversion_not_treated_as_true(self):
        p=packet(inverted='false')
        self.assertEqual(self.run_tracker(p)['state']['active_count'],0)

class PositiveAndBoundaryTests(unittest.TestCase):
    def test_zero_width_quote_requires_zero_spread(self):
        tick={'bid':100.,'ask':100.,'spread':0.,'time':datetime.now(timezone.utc)}
        self.assertTrue(validate_live_quote(tick)['accepted']);tick['spread']=1e-15
        self.assertFalse(validate_live_quote(tick)['accepted'])
    def test_feed_output_survives_live_gate_after_precision_normalization(self):
        fake=FakeMT5();module=load_feed(fake);feed=module.MT5Feed(retries=1);feed._connected=feed._symbol_ok=True
        fake.tick=NS(bid=100.004,ask=100.006,time=datetime.now(timezone.utc).timestamp())
        tick=feed.get_tick();self.assertTrue(validate_live_quote(tick)['accepted'])
    def test_symbol_resolution_does_not_select_crossed_quote(self):
        fake=FakeMT5();module=load_feed(fake);feed=module.MT5Feed(retries=1)
        fake.tick=NS(bid=102.,ask=101.,time=1700000000)
        self.assertIsNone(feed._resolve_symbol())
    def test_valid_native_history_preserved_without_reordering(self):
        fake=FakeMT5();module=load_feed(fake);feed=module.MT5Feed(retries=1);feed._connected=feed._symbol_ok=True
        df=feed.get_ohlcv('M1',2);self.assertEqual(df['Close'].tolist(),[101,102]);self.assertIsNotNone(df.index.tz)
        fake.rates.reverse();self.assertIsNone(feed.get_ohlcv('M1',2))
    def test_symbol_spec_accepts_loss_value_fallback_without_second_read(self):
        fake=FakeMT5();module=load_feed(fake);feed=module.MT5Feed(retries=1);feed._connected=feed._symbol_ok=True
        feed._symbol_generation=module.MT5Feed._connection_generation  # current-generation cached readiness
        info=NS(digits=5,trade_tick_size=.00001,trade_tick_value=1.,trade_tick_value_loss=0.,volume_min=.01,volume_max=10.,volume_step=.01)
        fake.symbol_info=MagicMock(return_value=info)
        result=feed.get_symbol_spec();self.assertEqual(result['digits'],5);self.assertEqual(result['trade_tick_value_loss'],0)
        fake.symbol_info.assert_called_once_with('BTCUSD')
    def test_missing_or_nonfinite_history_time_rejected(self):
        fake=FakeMT5();module=load_feed(fake);feed=module.MT5Feed(retries=1);feed._connected=feed._symbol_ok=True
        for value in (None,float('nan'),float('inf'),'1700000000'):
            fake.rates[0]['time']=value
            with self.subTest(value=value):self.assertIsNone(feed.get_ohlcv('M1',2))
    def test_boolean_and_string_plan_prices_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            ledger=TradeLedger(Path(td)/'ledger.db')
            try:
                p=pattern();sid=ledger.record_signal('BTCUSD',p,plan(),{})
                for key,value in [('entry','100'),('stop_loss',True),('lots','.01')]:
                    bad=plan();setattr(bad,key,value)
                    with self.subTest(key=key),self.assertRaises(ValueError):ledger.open_paper_trade(sid,'BTCUSD',p,bad)
            finally:ledger.close()
    def test_actual_false_approval_remains_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            ledger=TradeLedger(Path(td)/'ledger.db')
            try:
                p=pattern();bad=plan();bad.approved=False
                sid=ledger.record_signal('BTCUSD',p,bad,{})
                self.assertIsNone(ledger.open_paper_trade(sid,'BTCUSD',p,bad));self.assertEqual(len(ledger.open_trades()),0)
            finally:ledger.close()
    def test_identical_zone_duplicates_emit_one_event(self):
        with tempfile.TemporaryDirectory() as td:
            p=packet();rows=p['timeframes']['H1']['fair_value_gaps'];rows.append(copy.deepcopy(rows[0]))
            r=update_zone_tracker(p,Path(td)/'state',Path(td)/'events',now=NOW)
            self.assertEqual(r['latest_events']['event_count'],1);self.assertEqual(r['state']['active_count'],1)
    def test_legacy_impossible_persisted_chronology_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/'state';events=Path(td)/'events';update_zone_tracker(packet(),state,events,now=NOW)
            d=json.loads(state.read_text());next(iter(d['zones'].values()))['first_seen_utc']=(NOW-timedelta(hours=2)).isoformat();state.write_text(json.dumps(d))
            with self.assertRaises(ValueError):update_zone_tracker(packet(),state,events,now=NOW)
    def test_zone_future_observation_freezes_expiry_for_that_frame(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/'state';events=Path(td)/'events';update_zone_tracker(packet(),state,events,now=NOW,expire_after_cycles=1)
            p=packet();p['timeframes']['H1']['fair_value_gaps'][0]['formed_time']=(NOW+timedelta(hours=1)).isoformat()
            r=update_zone_tracker(p,state,events,now=NOW,expire_after_cycles=1)
            self.assertEqual(r['state']['active_count'],1)
    def test_zone_observation_cannot_exceed_generation_metadata(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td)/'state';events=Path(td)/'events';update_zone_tracker(packet(),state,events,now=NOW)
            d=json.loads(state.read_text());d['generated_utc']=(NOW-timedelta(minutes=1)).isoformat();state.write_text(json.dumps(d))
            with self.assertRaises(ValueError):update_zone_tracker(packet(),state,events,now=NOW)
