"""Feed identity drift tests. Native and server boundaries use doubles only."""
import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import live_history as lh
from test_v3_9_21_live_history import candles
import test_v3_9_21_live_history as webtests
import test_v3_9_42_backtest_lifecycle as bttests
from test_v3_9_22_live_boundaries import native_class
from test_mt5_feed_safety import FakeMT5, load_feed


def refresh_fixture_clock(case):
    """Keep synthetic closed candles current when the suite takes >1 minute."""
    previous=webtests.FIXTURE_ANCHOR
    case.addCleanup(setattr,webtests,'FIXTURE_ANCHOR',previous)
    webtests.FIXTURE_ANCHOR=webtests.pd.Timestamp.now(tz='UTC')


class CollectionTests(unittest.TestCase):
    def setUp(self):refresh_fixture_clock(self)
    def feed(self, change=None, token=True):
        feed=NS(symbol='BTCUSDm', generation=1, revision=0)
        def fetch(tf, **kw):
            if change:change(feed,tf)
            return candles(tf)
        feed.get_ohlcv=fetch
        if token:feed.snapshot_identity=lambda:(feed.generation,feed.revision,feed.symbol)
        return feed
    def blocked(self,feed):
        frames,reports=lh.collect_live_histories(feed,['M1','M5'])
        self.assertEqual(frames,{})
        self.assertTrue(lh.history_signal_gate(reports)['blocked'])
        self.assertEqual(set(reports),{'M1','M5'})
        self.assertTrue(all(r['status']=='FEED_CHANGED' for r in reports.values()))
    def test_alias_change_cannot_mix_timeframes(self):
        self.blocked(self.feed(lambda f,tf:setattr(f,'symbol','BTCUSD.') if tf=='M5' else None))
    def test_same_symbol_reinitialize_cannot_mix_timeframes(self):
        self.blocked(self.feed(lambda f,tf:setattr(f,'generation',2) if tf=='M5' else None))
    def test_revision_detects_alias_change_and_return(self):
        self.blocked(self.feed(lambda f,tf:setattr(f,'revision',2) if tf=='M5' else None))
    def test_symbol_only_legacy_feed_still_detects_alias_change(self):
        self.blocked(self.feed(lambda f,tf:setattr(f,'symbol','BTCUSD.') if tf=='M5' else None,token=False))
    def test_change_during_first_read_rejects_entire_batch(self):
        self.blocked(self.feed(lambda f,tf:setattr(f,'generation',2)))
    def test_decode_failure_cannot_hide_identity_change(self):
        f=self.feed()
        def fetch(tf,**kw):
            if tf=='M5':f.generation=2;raise ValueError('decode')
            return candles(tf)
        f.get_ohlcv=fetch;self.blocked(f)
    def test_stable_batch_preserves_both_frames(self):
        frames,reports=lh.collect_live_histories(self.feed(),['M1','M5'])
        self.assertEqual(set(frames),{'M1','M5'});self.assertFalse(lh.history_signal_gate(reports)['blocked'])
    def test_stable_decode_failure_remains_per_timeframe(self):
        f=self.feed()
        def fetch(tf,**kw):
            if tf=='M5':raise ValueError('decode')
            return candles(tf)
        f.get_ohlcv=fetch
        frames,reports=lh.collect_live_histories(f,['M1','M5'])
        self.assertEqual(set(frames),{'M1'});self.assertEqual(reports['M5']['status'],'INVALID')
    def test_native_io_error_is_not_reclassified_as_history_fault(self):
        f=self.feed();f.get_ohlcv=Mock(side_effect=OSError('native transport'))
        with self.assertRaisesRegex(OSError,'native transport'):lh.collect_live_histories(f,['M1'])
    def test_change_during_validation_discards_already_validated_frames(self):
        f=self.feed();original=lh.prepare_live_history
        def validate(df,tf,**kw):
            result=original(df,tf,**kw)
            if tf=='M5':f.generation=2
            return result
        with patch.object(lh,'prepare_live_history',side_effect=validate):self.blocked(f)
    def test_malformed_native_identity_fails_closed(self):
        f=self.feed();f.snapshot_identity=lambda:(True,0,'BTCUSDm')
        with self.assertRaises(ValueError):lh.collect_live_histories(f,['M1'])


class NativeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.fake=FakeMT5();self.m=load_feed(self.fake);self.feeds=[]
        self.out=redirect_stdout(io.StringIO());self.out.__enter__();self.addCleanup(self.out.__exit__,None,None,None)
        self.addCleanup(lambda:[f.disconnect() for f in self.feeds])
    def feed(self,symbol='BTCUSD'):
        f=self.m.MT5Feed(symbol,1);self.feeds.append(f);f.connect();return f
    def test_identity_read_has_no_native_side_effects(self):
        f=self.feed();before=(self.fake.initialize_calls,self.fake.shutdown_calls)
        first=f.snapshot_identity();self.assertEqual(first,f.snapshot_identity())
        self.assertEqual(before,(self.fake.initialize_calls,self.fake.shutdown_calls))
    def test_peer_reinitialization_changes_same_symbol_token(self):
        a=self.feed();b=self.feed();first=a.snapshot_identity();self.fake.terminal_up=False;b.ensure_connected()
        self.assertNotEqual(first,a.snapshot_identity());self.assertEqual(first[-1],a.snapshot_identity()[-1])
    def test_symbol_revision_tracks_change_and_return(self):
        f=self.feed();original=f.snapshot_identity()
        for symbol in ['BTCUSD.','BTCUSD']:
            self.fake.symbol_info_tick=lambda s:self.fake.tick if s==symbol else None
            f._symbol_ok=False;self.assertTrue(f.ensure_symbol())
        current=f.snapshot_identity();self.assertEqual(original[-1],current[-1]);self.assertGreater(current[1],original[1])
    def test_healthy_join_does_not_change_snapshot_identity(self):
        a=self.feed();first=a.snapshot_identity();self.feed();self.assertEqual(first,a.snapshot_identity())


class WebIdentityTests(unittest.TestCase):
    def setUp(self):refresh_fixture_clock(self)
    def runner(self):
        r=webtests.WebScannerHistoryTests();self.addCleanup(r.doCleanups);return r
    def test_live_history_alias_change_blocks_publication(self):
        def hook(feed):
            def fetch(tf,**kw):
                if tf=='M5':feed.symbol='BTCUSD.'
                return candles(tf)
            feed.get_ohlcv=fetch
        _,_,state=self.runner().run_cycle({'M1':candles(),'M5':candles('M5')},feed_hook=hook)
        self.assertNotEqual(state['publication_state'],'READY');self.assertEqual(state['signals'],[])
        self.assertTrue(state['history_signal_gate']['blocked'])
    def test_new_cycle_identity_refreshes_identical_chart_cache(self):
        saved=[]
        def switch():saved[0].symbol='BTCUSD.'
        self.runner().run_cycle({'M1':candles(),'M5':candles('M5')},cycles=2,
            cycle_hook=switch,feed_hook=saved.append)
        self.assertEqual(webtests.server.terminal_cache['symbol'],'BTCUSD.')
    def test_live_account_phase_alias_change_blocks_ready_state(self):
        saved=[]
        def account():saved[0].symbol='BTCUSD.';return {}
        _,_,state=self.runner().run_cycle({'M1':candles(),'M5':candles('M5')},account_hook=account,feed_hook=saved.append)
        self.assertNotEqual(state['publication_state'],'READY');self.assertIn('identity',state['error'].lower())
    def test_live_persistence_phase_change_cannot_publish_ready(self):
        saved=[]
        def persist(feed):feed.symbol='BTCUSD.';return {}
        _,_,state=self.runner().run_cycle({'M1':candles(),'M5':candles('M5')},persistence_hook=persist,feed_hook=saved.append)
        self.assertNotEqual(state['publication_state'],'READY');self.assertEqual(state['signals'],[])


class BacktestIdentityTests(unittest.TestCase):
    def fixture(self):
        f=bttests.BacktestWorkerTests();f.setUp();self.addCleanup(f.doCleanups)
        f.feed.generation=1;f.feed.snapshot_identity=lambda:(f.feed.generation,0,f.feed.symbol)
        return f
    def launch(self,f):return f.launch(NS(auxiliary_busy=False,start_auxiliary=lambda target:target()))
    def test_research_alias_change_preserves_previous_report(self):
        f=self.fixture();f.path.write_bytes(b'previous report')
        def fetch(tf,**kw):
            if tf=='M15':f.feed.symbol='BTCUSD.'
            return bttests.candles()
        f.feed.get_ohlcv.side_effect=fetch;self.launch(f)
        self.assertEqual(bttests.server.bt_state['step'],'error');self.assertEqual(f.path.read_bytes(),b'previous report')
        f.feed.disconnect.assert_called_once()
    def test_research_quote_generation_change_aborts_report(self):
        f=self.fixture();tick=f.feed.get_tick.return_value
        def quote():f.feed.generation+=1;return tick
        f.feed.get_tick.side_effect=quote;self.launch(f)
        self.assertEqual(bttests.server.bt_state['step'],'error');self.assertFalse(f.path.exists())
        f.feed.disconnect.assert_called_once()
    def test_stable_research_identity_remains_supported(self):
        f=self.fixture();self.launch(f);self.assertEqual(bttests.server.bt_state['step'],'done');self.assertTrue(f.path.exists())


class StandaloneIdentityTests(unittest.TestCase):
    def setUp(self):refresh_fixture_clock(self)
    def fixture(self):
        from signal_lifecycle import qualify_live_pattern
        obj,env=native_class({'qualify_live_pattern':qualify_live_pattern});obj.feed=NS(symbol='BTCUSDm',generation=1)
        obj.feed.snapshot_identity=lambda:(obj.feed.generation,0,obj.feed.symbol)
        obj._cycle_feed_identity=('native',1,0,'BTCUSDm')
        return obj,env
    def test_research_cache_resets_across_identity_change_with_identical_bars(self):
        obj,_=self.fixture();obj.feed.get_ohlcv=lambda tf,**kw:candles(tf)
        obj._refresh_live_history();obj._fib_research_report={'old':True}
        obj.feed.generation=2
        obj._refresh_live_history()
        self.assertEqual(obj._fib_research_report,{})
    def test_late_publication_rejects_changed_generation(self):
        obj,_=self.fixture();obj.feed.generation=2;obj.cfg['min_vote_groups']=2
        with self.assertRaises(ValueError):obj._qualify_publication({'bid':100,'ask':101,'time':datetime.now(timezone.utc)},{})
    def test_sizing_cannot_mix_prior_quote_with_reconnected_spec(self):
        obj,_=self.fixture();obj.risk=NS(build_plan=Mock())
        obj._refresh_account=lambda:{'equity':100}
        def spec():obj.feed.generation=2;return {}
        obj.feed.get_symbol_spec=spec
        with self.assertRaises(ValueError):obj._build_current_plan(None,{'bid':100,'ask':101})
        obj.risk.build_plan.assert_not_called()
    def test_final_admission_rejects_changed_identity(self):
        obj,_=self.fixture();obj.feed.symbol='BTCUSD.'
        from test_v3_9_23_persistence_publication import pattern
        p=pattern();p.timeframe='M1';p.timestamp=datetime.now(timezone.utc)-timedelta(minutes=1)
        result=obj._final_entry_check(p,{'bid':100,'ask':100.1,'time':datetime.now(timezone.utc)})
        self.assertFalse(result['accepted']);self.assertIn('identity',result['reason'].lower())
