"""Regression tests for live freshness, publication, and state-reader boundaries."""
import ast
import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pandas as pd
import server
from live_history import prepare_live_history
from test_v3_9_21_live_history import candles, fresh_anchor

NOW=datetime.now(timezone.utc)

def _fresh_now(case):
    """Round 81 Bundle 1: NOW has the same import-time aging
    defect as FIXTURE_ANCHOR (see fresh_anchor); refresh it
    per test and restore afterwards."""
    global NOW
    previous=NOW
    case.addCleanup(_restore_now,previous)
    NOW=datetime.now(timezone.utc)

def _restore_now(value):
    global NOW
    NOW=value

class LiveBoundaryTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self);_fresh_now(self)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        previous=copy.deepcopy(server.state)
        self.addCleanup(lambda:server.state.update(previous))

    def test_complete_stale_candles_are_not_live_eligible(self):
        data=candles();data.index=data.index-pd.Timedelta(days=2)
        selected,report=prepare_live_history(data,'M1',as_of=NOW)
        self.assertIsNone(selected);self.assertEqual(report['status'],'STALE')

    def test_future_or_forming_candle_is_not_closed_eligible(self):
        data=candles();data.index=pd.date_range(end=pd.Timestamp(NOW),periods=len(data),freq='min')
        selected,report=prepare_live_history(data,'M1',as_of=NOW)
        self.assertIsNone(selected);self.assertEqual(report['status'],'NOT_CLOSED')

    def test_live_freshness_rejects_naive_evaluation_time(self):
        with self.assertRaises(ValueError):prepare_live_history(candles(),'M1',as_of=NOW.replace(tzinfo=None))

    def test_stopped_service_does_not_advertise_old_packet_ready(self):
        path=Path(self.tmp.name)/'latest_radar.json';path.write_text('{"ready":true,"candidates":[]}')
        server.state.update(connected=False,history_quality={},publication_state='BLOCKED')
        packet=server._history_annotated_packet(path)
        self.assertFalse(packet['ready']);self.assertTrue(packet['cached_previous_analysis'])

    def test_stopped_service_does_not_export_old_snapshot(self):
        server.state.update(connected=False,history_quality={},publication_state='BLOCKED')
        with patch.object(server,'export_latest_to_desktop') as export,server.app.test_client() as client:
            result=client.post('/api/export-ai-analysis')
        self.assertEqual(result.status_code,409);export.assert_not_called()

    def test_state_api_hides_stale_signal_stream(self):
        server.state.update(connected=False,signals=[{'name':'stale'}],publication_state='BLOCKED')
        with server.app.test_client() as client:result=client.get('/api/state').get_json()
        self.assertEqual(result['signals'],[])

    def test_tiny_precision_signal_geometry_survives_serialization(self):
        node=next(n for n in ast.walk(ast.parse(Path('server.py').read_text()))
                  if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='signal' for t in n.targets)
                  and isinstance(n.value,ast.Dict))
        from patterns import Pattern,PatternType,Direction
        p=Pattern(name='Bullish Engulfing',ptype=PatternType.CANDLE,direction=Direction.BULLISH,
                  confidence=80,timeframe='M1',timestamp=NOW,entry=100.003,stop_loss=100.001,take_profit=100.009)
        env={'p':p,'raw_notes':'','ctx_hdr':'','getattr':getattr,'round':round}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'server.py','exec'),env)
        signal=env['signal'];self.assertLess(signal['sl'],signal['entry']);self.assertLess(signal['entry'],signal['tp'])
        self.assertEqual(signal['entry'],p.entry)

    def test_fvg_corrupt_json_does_not_silently_reset_tracking(self):
        from fib_fvg_tracker import _load
        path=Path(self.tmp.name)/'zones.json';path.write_text('{"zones":{},"x":1e309}')
        with self.assertRaises(ValueError):_load(path,{'zones':{},'event_history':[]})

    def test_fvg_nonobject_json_is_rejected(self):
        from fib_fvg_tracker import _load
        path=Path(self.tmp.name)/'zones.json';path.write_text('[]')
        with self.assertRaises(ValueError):_load(path,{'zones':{},'event_history':[]})

    def test_fvg_distinct_subcent_zones_do_not_share_identity(self):
        from fib_fvg_tracker import _zone_id
        a={'low':100.001,'high':100.011,'type':'BULLISH','formed_time':'2026-01-01T00:00:00Z'}
        b={**a,'low':100.002,'high':100.012}
        self.assertNotEqual(_zone_id('M1',a),_zone_id('M1',b))

    def test_risk_reader_rejects_boolean_equity_anchor(self):
        from risk_manager import RiskManager
        path=Path(self.tmp.name)/'risk.json'
        path.write_text(json.dumps({'day':datetime.now(timezone.utc).date().isoformat(),'day_start_equity':True}))
        obj=RiskManager(state_path=path);self.assertIsNotNone(obj._state_error)

    def test_risk_reader_rejects_nonfinite_extra_metadata(self):
        from risk_manager import RiskManager
        path=Path(self.tmp.name)/'risk.json'
        path.write_text('{"day":"'+datetime.now(timezone.utc).date().isoformat()+'","day_start_equity":1000,"extra":1e309}')
        obj=RiskManager(state_path=path);self.assertIsNotNone(obj._state_error)

    def test_export_reader_rejects_exponent_overflow_before_writing(self):
        from analysis_export import export_latest_to_desktop
        path=Path(self.tmp.name)/'source.json';path.write_text('{"extra":1e309}')
        out=Path(self.tmp.name)/'out'
        with self.assertRaises(ValueError):export_latest_to_desktop(path,output_directory=out)
        self.assertFalse(out.exists())

    def test_current_closed_history_passes_freshness(self):
        selected,report=prepare_live_history(candles(),'M1',as_of=datetime.now(timezone.utc))
        self.assertIsNotNone(selected);self.assertTrue(report['accepted'])

    def test_live_quote_rejects_naive_timestamp_without_crashing(self):
        from live_safety import validate_live_quote
        result=validate_live_quote({'bid':100,'ask':101,'time':NOW.replace(tzinfo=None)},as_of=NOW)
        self.assertFalse(result['accepted']);self.assertIsNone(result['age_seconds'])

    def test_live_quote_rejects_bad_prices_and_nonfinite_metadata(self):
        from live_safety import validate_live_quote
        for extra in [{'bid':True},{'ask':float('inf')},{'ask':99},{'mid':float('nan')},{'spread':-1}]:
            with self.subTest(extra=extra):
                result=validate_live_quote({'bid':100,'ask':101,'time':NOW,**extra},as_of=NOW)
                self.assertFalse(result['accepted'])

    def test_live_quote_rejects_stale_and_future_timestamps(self):
        from live_safety import validate_live_quote
        for seconds in [-3,31]:
            with self.subTest(seconds=seconds):
                self.assertFalse(validate_live_quote({'bid':100,'ask':101,'time':NOW-timedelta(seconds=seconds)},as_of=NOW)['accepted'])

    def test_live_quote_accepts_fresh_native_values(self):
        from live_safety import validate_live_quote
        self.assertTrue(validate_live_quote({'bid':100,'ask':101,'time':NOW},as_of=NOW)['accepted'])

    def test_live_quote_limit_rejects_bool_and_nonfinite(self):
        from live_safety import validate_live_quote
        for value in [True,0,float('inf')]:
            with self.subTest(value=value),self.assertRaises(ValueError):validate_live_quote({},max_age=value)

    def test_publication_readiness_uses_monotonic_age(self):
        from live_safety import publication_readiness
        base={'connected':True,'publication_state':'READY','last_success_monotonic':100,'quote_time_utc':NOW.isoformat()}
        # Control both clocks: import-time NOW must not age while unrelated
        # tests run. This test isolates monotonic publication age, not wall time.
        with patch('live_safety.datetime') as wall:
            wall.now.return_value = NOW
            wall.fromisoformat.side_effect = datetime.fromisoformat
            self.assertTrue(publication_readiness(base,clock=110)['ready'])
            self.assertFalse(publication_readiness(base,clock=125)['ready'])
            self.assertFalse(publication_readiness(base,clock=99)['ready'])

    def test_incomplete_cycle_does_not_pass_publication_gate(self):
        from live_safety import publication_readiness
        for phase in ['STARTING','BUILDING','BLOCKED']:
            with self.subTest(phase=phase):
                self.assertFalse(publication_readiness({'connected':True,'publication_state':phase,
                                  'last_success_monotonic':100,'quote_time_utc':NOW.isoformat()},clock=110)['ready'])

    def test_service_block_clears_internal_signal_state(self):
        server.state.update(signals=[{'name':'old'}],connected=True)
        server._block_live_publication('test fault')
        self.assertEqual(server.state['signals'],[]);self.assertFalse(server.state['connected'])
        self.assertEqual(server.state['publication_state'],'BLOCKED')

    def test_packet_remains_ready_after_recent_completed_cycle(self):
        import time
        path=Path(self.tmp.name)/'packet.json';path.write_text(json.dumps({'ready':True,'generated_utc':datetime.now(timezone.utc).isoformat()}))
        server.state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=datetime.now(timezone.utc).isoformat(),history_quality={})
        self.assertTrue(server._history_annotated_packet(path)['ready'])

    def test_fvg_missing_file_initializes_but_bad_file_is_preserved(self):
        from fib_fvg_tracker import _load,update_zone_tracker
        path=Path(self.tmp.name)/'zone.json'
        self.assertEqual(_load(path,{'zones':{},'event_history':[]}),{'zones':{},'event_history':[]})
        text='{broken';path.write_text(text)
        with self.assertRaises(ValueError):update_zone_tracker({'timeframes':{}},state_path=path,events_path=Path(self.tmp.name)/'events.json')
        self.assertEqual(path.read_text(),text)
        self.assertFalse((Path(self.tmp.name)/'events.json').exists())

    def test_fvg_state_container_and_counter_shapes_are_validated(self):
        from fib_fvg_tracker import _load
        for data in [{'zones':[]},{'zones':{'a':[]}}, {'event_history':[1]},
                     {'zones':{'a':{'missing_cycles':True}}}, {'zones':{'a':{'missing_cycles':-1}}}]:
            with self.subTest(data=data):
                path=Path(self.tmp.name)/'zone.json';path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):_load(path,{})

    def test_cent_precision_zone_hash_preserves_legacy_identity(self):
        import hashlib
        from fib_fvg_tracker import _zone_id
        row={'low':100.,'high':101.,'type':'BULLISH','formed_time':'2026-01-01T00:00:00Z'}
        self.assertEqual(_zone_id('M1',row),hashlib.sha1(b'M1|BULLISH|2026-01-01T00:00:00Z|100.00|101.00').hexdigest()[:16])

    def test_valid_json_export_remains_supported(self):
        from analysis_export import export_latest_to_desktop
        path=Path(self.tmp.name)/'source.json';path.write_text('{"signals":[],"candles":{}}')
        output=export_latest_to_desktop(path,output_directory=Path(self.tmp.name)/'out')
        self.assertTrue(output.is_file())

    def test_live_collection_rejects_config_before_broker_calls(self):
        from live_history import collect_live_histories
        feed=SimpleNamespace(get_ohlcv=MagicMock())
        for tfs,bars in [(['M1','M1'],500),(['BAD'],500),([],500),(['M1'],True)]:
            with self.subTest(tfs=tfs,bars=bars),self.assertRaises(ValueError):collect_live_histories(feed,tfs,bars=bars)
        feed.get_ohlcv.assert_not_called()


class StopLoop(BaseException):pass

class WebRecoveryTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self);_fresh_now(self)
    def test_missing_and_stale_quotes_reconnect_and_clear_signals(self):
        for tick in [{},{'bid':100,'ask':101,'time':NOW-timedelta(seconds=100)}]:
            with self.subTest(tick=tick):
                original=copy.deepcopy(server.state)
                feed=SimpleNamespace(connect=MagicMock(return_value=True),disconnect=MagicMock(),
                    get_tick=MagicMock(return_value=tick),get_ohlcv=MagicMock(),symbol='BTCUSDm')
                sleep_count=[0]
                def sleep(seconds,*args):
                    sleep_count[0]+=1
                    if sleep_count[0]>=7:raise StopLoop()
                server.state.update(signals=[{'name':'stale'}],diag={})
                try:
                    with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',lambda symbol:feed,create=True),\
                         patch.object(server,'_wait_for_stop',side_effect=sleep),redirect_stdout(io.StringIO()),self.assertRaises(StopLoop):
                        server.scanner_loop()
                    self.assertEqual(feed.connect.call_count,2);self.assertEqual(feed.disconnect.call_count,2)  # One reconnect + one owner cleanup
                    feed.get_ohlcv.assert_not_called();self.assertEqual(server.state['signals'],[])
                finally:server.state.clear();server.state.update(original)

    def prepared_web_runner(self):
        from test_v3_9_21_live_history import WebScannerHistoryTests
        runner=WebScannerHistoryTests();self.addCleanup(runner.doCleanups)
        return runner

    def entry_pattern(self,now):
        from patterns import Pattern,PatternType,Direction
        p=Pattern(name='Bullish Engulfing',ptype=PatternType.CANDLE,direction=Direction.BULLISH,
                  confidence=80,timeframe='M1',timestamp=now-timedelta(minutes=1,seconds=2),
                  entry=100,stop_loss=99,take_profit=104)
        p._grade='A';return p

    def test_web_rechecks_entry_deadline_after_account_read(self):
        now=datetime.now(timezone.utc);delay=[0]
        fake_time=SimpleNamespace(now=lambda tz=None:now+timedelta(seconds=delay[0]))
        def account():delay[0]=20;return {}
        runner=self.prepared_web_runner()
        with patch.object(server,'datetime',fake_time):
            _,_,result=runner.run_cycle({'M1':candles(),'M5':candles('M5')},
                    account_hook=account,patterns={'M1':[self.entry_pattern(now)]})
        self.assertEqual(result['scan_count'],1);self.assertEqual(result['signals'],[])
        self.assertEqual(len(result['diag']['final_entry_blocks']),1)

    def test_web_rechecks_quote_after_account_read(self):
        now=datetime.now(timezone.utc);delay=[0]
        fake_time=SimpleNamespace(now=lambda tz=None:now+timedelta(seconds=delay[0]))
        def account():delay[0]=40;return {}
        runner=self.prepared_web_runner()
        with patch.object(server,'datetime',fake_time):
            _,_,result=runner.run_cycle({'M1':candles(),'M5':candles('M5')},account_hook=account)
        self.assertEqual(result['scan_count'],0);self.assertEqual(result['publication_state'],'BLOCKED')

    def test_web_failure_after_writes_cannot_commit_ready_state(self):
        runner=self.prepared_web_runner()
        with patch.object(server,'validate_live_quote',side_effect=[{'accepted':True},
                    {'accepted':True},{'accepted':False}]):
            _,_,result=runner.run_cycle({'M1':candles(),'M5':candles('M5')})
        self.assertEqual(result['scan_count'],0);self.assertEqual(result['publication_state'],'BLOCKED')
        self.assertEqual(result['signals'],[])

    def test_fresh_complete_web_cycle_is_ready(self):
        runner=self.prepared_web_runner();_,_,result=runner.run_cycle({'M1':candles(),'M5':candles('M5')})
        self.assertTrue(server._publication_gate(result)['ready'])

    def test_late_expiry_removes_support_from_final_vote(self):
        now=datetime.now(timezone.utc);delay=[0];seen=[]
        clock=SimpleNamespace(now=lambda tz=None:now+timedelta(seconds=delay[0]))
        short=self.entry_pattern(now);long=self.entry_pattern(now)
        long.timeframe='M5';long.timestamp=now-timedelta(minutes=5,seconds=2)
        def account():delay[0]=20;return {}
        def vote_hook(signals,**kwargs):
            seen.append(sum(len(rows) for rows in signals.values()))
            return SimpleNamespace(side='BUY' if len(seen)==1 else 'NONE')
        runner=self.prepared_web_runner()
        with patch.object(server,'datetime',clock):
            _,_,result=runner.run_cycle({'M1':candles(),'M5':candles('M5')},
                patterns={'M1':[short],'M5':[long]},account_hook=account,vote_hook=vote_hook)
        self.assertEqual(seen,[2,1]);self.assertEqual(result['signals'],[])


def native_class(extra=None):
    import time
    from live_safety import validate_live_quote
    from signal_lifecycle import partition_live_signals
    from strategy_voter import vote
    from live_history import collect_live_histories,history_signal_gate,frame_fingerprint
    node=next(n for n in ast.parse(Path('scanner.py').read_text()).body if isinstance(n,ast.ClassDef) and n.name=='BTCUSDScanner')
    env={'datetime':datetime,'timezone':timezone,'timedelta':timedelta,
         'collect_live_histories':collect_live_histories,'history_signal_gate':history_signal_gate,'frame_fingerprint':frame_fingerprint,
         'validate_live_quote':validate_live_quote,'partition_live_signals':partition_live_signals,'vote':vote,'save_export_snapshot':MagicMock(),
         'time':SimpleNamespace(perf_counter=time.perf_counter,sleep=MagicMock(side_effect=StopLoop))}
    env.update(extra or {})
    exec(compile(ast.Module(body=[node],type_ignores=[]),'scanner.py','exec'),env)
    cls=env['BTCUSDScanner'];obj=cls.__new__(cls)
    obj.cfg={'timeframes':['M1'],'htf_timeframes':['H1'],'bars':500,'scan_interval':10}
    obj.audit=MagicMock();obj.health=SimpleNamespace(last_candles={},max_tick_age=30,
        tick=MagicMock(),cycle=MagicMock(),error=MagicMock())
    obj._record_latest_candle=MagicMock();obj._account={};obj.dash=MagicMock()
    obj._running=True;obj._scan_errors=0;obj._history_quality={}
    obj.checker=SimpleNamespace(check_tick=MagicMock(return_value=[]))
    obj.public_data=MagicMock()
    return obj,env


class NativeHistoryTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self);_fresh_now(self)
    def test_native_refresh_unifies_overlap_and_quarantines_recent_gap(self):
        obj,env=native_class();obj.cfg.update(timeframes=['M1','H1'],htf_timeframes=['H1'])
        frames={'M1':candles().drop(candles().index[450]),'H1':candles('H1')}
        obj.feed=SimpleNamespace(get_ohlcv=MagicMock(side_effect=lambda tf,bars:frames[tf]))
        base,htf=obj._refresh_live_history()
        self.assertEqual(list(base),['H1']);self.assertIsNotNone(htf['H1'])
        self.assertEqual(obj.feed.get_ohlcv.call_count,2);self.assertTrue(obj._history_gate['blocked'])
        self.assertEqual(obj._history_quality['M1']['status'],'WARMING_UP')

    def test_native_refresh_excludes_stale_higher_timeframe(self):
        obj,env=native_class();older=candles('H1');older.index=older.index-pd.Timedelta(days=2)
        frames={'M1':candles(),'H1':older}
        obj.feed=SimpleNamespace(get_ohlcv=lambda tf,bars:frames[tf])
        base,htf=obj._refresh_live_history()
        self.assertIsNone(htf['H1']);self.assertTrue(obj._history_gate['blocked'])
        self.assertEqual(obj._history_quality['H1']['status'],'STALE')

    def test_native_wait_checks_existing_paper_trades_before_history_wait(self):
        obj,env=native_class()
        obj.feed=SimpleNamespace(symbol='BTCUSDm',get_tick=lambda:{'bid':100,'ask':101,'time':datetime.now(timezone.utc)},
                get_ohlcv=lambda tf,bars:None,disconnect=MagicMock(),connect=MagicMock())
        with redirect_stdout(io.StringIO()),self.assertRaises(StopLoop):obj._loop()
        obj.checker.check_tick.assert_called_once();obj.feed.disconnect.assert_not_called()
        obj.public_data.start.assert_not_called()
        payload=env['save_export_snapshot'].call_args.args[0]
        self.assertFalse(payload['ready']);self.assertEqual(payload['signals'],[])
        self.assertTrue(payload['history_signal_gate']['blocked'])

    def test_native_history_signature_invalidates_pre_gap_research(self):
        obj,env=native_class();obj._history_signature=('previous',);obj._fib_research_report={'old':True}
        obj.feed=SimpleNamespace(get_ohlcv=lambda tf,bars:candles(tf))
        obj._refresh_live_history()
        self.assertEqual(obj._fib_research_report,{})

    def test_native_history_gate_clears_filtered_signals(self):
        obj,env=native_class();obj._history_gate={'blocked':True}
        loop=next(n for n in ast.walk(ast.parse(Path('scanner.py').read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        gate=next(n for n in ast.walk(loop) if isinstance(n,ast.If) and ast.unparse(n.test)=="self._history_gate['blocked']")
        local={'self':obj,'filtered':{'M1':[object()]}}
        exec(compile(ast.Module(body=[gate],type_ignores=[]),'scanner.py','exec'),local)
        self.assertEqual(local['filtered'],{'M1':[]})


    def test_native_data_validation_failure_does_not_reconnect(self):
        obj,env=native_class();obj.cfg['bars']=True
        obj.feed=SimpleNamespace(symbol='BTCUSDm',get_tick=lambda:{'bid':100,'ask':101,'time':datetime.now(timezone.utc)},
                get_ohlcv=MagicMock(),disconnect=MagicMock(),connect=MagicMock())
        with redirect_stdout(io.StringIO()),self.assertRaises(StopLoop):obj._loop()
        obj.feed.disconnect.assert_not_called();self.assertEqual(obj._scan_errors,0)
        self.assertIn('Validation failure',obj.health.data_issue)
        self.assertFalse(env['save_export_snapshot'].call_args.args[0]['ready'])

    def test_native_health_exposes_history_degradation(self):
        from health_monitor import HealthMonitor
        monitor=HealthMonitor();monitor.tick(datetime.now(timezone.utc));monitor.cycle(.1)
        monitor.data_issue='H1 history unavailable'
        self.assertFalse(monitor.snapshot()['healthy'])
        monitor.data_issue=None;self.assertTrue(monitor.snapshot()['healthy'])

    def test_native_same_bar_revision_resets_research_cache(self):
        obj,env=native_class();frames={'M1':candles(),'H1':candles('H1')}
        obj.feed=SimpleNamespace(get_ohlcv=lambda tf,bars:frames[tf]);obj._refresh_live_history()
        obj._fib_research_report={'old':True}
        frames['M1'].iloc[100,frames['M1'].columns.get_loc('Close')]+=.1
        obj._refresh_live_history();self.assertEqual(obj._fib_research_report,{})


class PacketEvidenceTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self);_fresh_now(self)
    def test_stale_packet_is_not_ready_in_a_healthy_service(self):
        import time
        previous=copy.deepcopy(server.state);self.addCleanup(lambda:server.state.update(previous))
        server.state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=datetime.now(timezone.utc).isoformat(),history_quality={})
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'latest_intelligence.json'
            path.write_text(json.dumps({'ready':True,'generated_utc':(NOW-timedelta(days=1)).isoformat()}))
            self.assertFalse(server._history_annotated_packet(path)['ready'])

    def test_missing_naive_future_and_stale_packet_times_are_not_live_ready(self):
        from live_safety import evidence_freshness
        for generated in [None,NOW.replace(tzinfo=None).isoformat(),(NOW+timedelta(seconds=3)).isoformat(),
                          (NOW-timedelta(seconds=31)).isoformat()]:
            with self.subTest(generated=generated):
                self.assertFalse(evidence_freshness({'generated_utc':generated},as_of=NOW)['ready'])

    def test_research_packet_is_explicitly_historical(self):
        from live_safety import evidence_freshness
        result=evidence_freshness({'generated_utc':(NOW-timedelta(days=1)).isoformat()},as_of=NOW,historical=True)
        self.assertTrue(result['ready']);self.assertEqual(result['role'],'historical_research')

    def test_full_frame_fingerprint_detects_middle_row_revision(self):
        from live_history import frame_fingerprint
        data=candles();before=frame_fingerprint(data);data.iloc[100,data.columns.get_loc('Close')]+=.1
        self.assertNotEqual(frame_fingerprint(data),before)

    def test_actual_web_chart_cache_refreshes_middle_row_revision(self):
        from test_v3_9_21_live_history import WebScannerHistoryTests
        runner=WebScannerHistoryTests();self.addCleanup(runner.doCleanups)
        frames={'M1':candles(),'M5':candles('M5')}
        def revise():frames['M1'].iloc[100,frames['M1'].columns.get_loc('Close')]+=.1
        _,_,result=runner.run_cycle(frames,cycles=2,cycle_hook=revise)
        self.assertEqual(result['scan_count'],2)
        self.assertEqual(server.terminal_cache['timeframes']['M1'][100]['c'],float(frames['M1'].iloc[100]['Close']))


    def test_evidence_controls_reject_ambiguous_or_invalid_values(self):
        from live_safety import evidence_freshness
        for kwargs in [{'max_age':True},{'max_age':float('inf')},{'historical':'false'}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):evidence_freshness({},**kwargs)

    def test_nonobject_packet_is_not_ready(self):
        from live_safety import evidence_freshness
        self.assertFalse(evidence_freshness([])['ready'])

    def test_health_signal_count_matches_stale_state_api(self):
        before=copy.deepcopy(server.state);self.addCleanup(lambda:server.state.update(before))
        server.state.update(connected=False,publication_state='BLOCKED',signals=[{'name':'old'}])
        with server.app.test_client() as client:self.assertEqual(client.get('/api/system/status').get_json()['signals_visible'],0)

    def test_collection_uses_one_evaluation_instant_after_all_reads(self):
        from live_history import collect_live_histories
        reads=[]
        def fetch(tf,bars):reads.append(tf);return candles(tf)
        def clock(tz):reads.append('clock');return NOW
        with patch('live_history.datetime',SimpleNamespace(now=clock)):
            frames,reports=collect_live_histories(SimpleNamespace(get_ohlcv=fetch),['M1','M5'])
        self.assertEqual(reads,['M1','M5','clock'])
        self.assertEqual(reports['M1']['evaluated_utc'],reports['M5']['evaluated_utc'])


    def test_ai_candle_export_preserves_subcent_prices(self):
        from analysis_export import _candles
        data=candles();data.loc[:, 'Open']=100.001;data.loc[:, 'Close']=100.003
        data.loc[:,'High']=100.005;data.loc[:,'Low']=100.0001
        row=_candles(data,1)[0]
        self.assertEqual(row['open'],100.001);self.assertEqual(row['close'],100.003)
        self.assertLess(row['low'],row['open']);self.assertGreater(row['high'],row['close'])

    def test_actual_web_chart_keeps_subcent_ohlc_data(self):
        from test_v3_9_21_live_history import WebScannerHistoryTests
        runner=WebScannerHistoryTests();self.addCleanup(runner.doCleanups)
        data=candles();data.loc[:,'Open']=100.001;data.loc[:,'Close']=100.003
        data.loc[:,'High']=100.005;data.loc[:,'Low']=100.0001
        _,_,result=runner.run_cycle({'M1':data,'M5':candles('M5')})
        row=server.terminal_cache['timeframes']['M1'][-1]
        self.assertEqual(row['o'],100.001);self.assertEqual(row['c'],100.003)
        self.assertEqual(result['candles']['M1'][-1]['c'],100.003)

    def test_native_late_gate_removes_expired_confirmation(self):
        from patterns import Pattern,PatternType,Direction
        now=datetime.now(timezone.utc);obj,env=native_class();obj.cfg['min_vote_groups']=2
        pattern=Pattern(name='Bullish Engulfing',ptype=PatternType.CANDLE,direction=Direction.BULLISH,
            confidence=80,timeframe='M1',timestamp=now-timedelta(minutes=1,seconds=25),
            entry=100,stop_loss=99,take_profit=104)
        result=obj._qualify_publication({'bid':100,'ask':100.1,'time':now},{'M1':[pattern]})
        self.assertEqual(result[0],{'M1':[]});self.assertEqual(len(result[1]),1)
        self.assertIsNone(obj._qualify_publication({'bid':100,'ask':100.1,'time':now-timedelta(seconds=31)},{}))


    def live_state(self):
        import time
        original=copy.deepcopy(server.state);self.addCleanup(lambda:server.state.update(original))
        server.state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),
                           quote_time_utc=datetime.now(timezone.utc).isoformat())

    def test_quote_expiry_blocks_an_otherwise_recent_cycle(self):
        self.live_state();server.state['quote_time_utc']=(datetime.now(timezone.utc)-timedelta(seconds=31)).isoformat()
        self.assertFalse(server._publication_gate()['ready'])

    def test_expired_signal_is_hidden_in_state_and_health(self):
        self.live_state();server.state['signals']=[{'name':'expired','expires_utc':(NOW-timedelta(seconds=1)).isoformat()}]
        with server.app.test_client() as client:
            self.assertEqual(client.get('/api/state').get_json()['signals'],[])
            self.assertEqual(client.get('/api/system/status').get_json()['signals_visible'],0)

    def test_eligible_signal_remains_in_live_state(self):
        self.live_state();server.state['signals']=[{'name':'eligible','expires_utc':(datetime.now(timezone.utc)+timedelta(seconds=15)).isoformat()}]
        with server.app.test_client() as client:self.assertEqual(len(client.get('/api/state').get_json()['signals']),1)

    def test_confluence_endpoint_does_not_score_expired_signals(self):
        self.live_state();server.state['signals']=[{'name':'expired','expires_utc':(NOW-timedelta(seconds=1)).isoformat()}]
        with server.app.test_client() as client:
            result=client.get('/api/confluence').get_json()
        self.assertEqual(result['buy']['score'],0);self.assertEqual(result['sell']['score'],0)

    def test_secondary_regime_uses_full_aware_history(self):
        self.live_state();original=copy.deepcopy(server.terminal_cache)
        self.addCleanup(lambda:server.terminal_cache.update(original))
        data=candles()
        server.terminal_cache['timeframes']={'M1':[{'t':str(row.Index),'o':float(row.Open),
                'h':float(row.High),'l':float(row.Low),'c':float(row.Close),'v':float(row.Volume)}
                for row in data.itertuples()]}
        with server.app.test_client() as client:
            response=client.get('/api/regime');result=response.get_json()
        self.assertEqual(response.status_code,200);self.assertIn('M1',result);self.assertNotIn('error',result)

    def test_secondary_regime_does_not_use_blocked_cache(self):
        self.live_state();server.state['publication_state']='BLOCKED'
        with server.app.test_client() as client:self.assertFalse(client.get('/api/regime').get_json()['ready'])


    def test_native_feed_fault_clears_gui_signals_and_export(self):
        obj,env=native_class();obj.feed=SimpleNamespace(symbol='BTCUSDm',disconnect=MagicMock(),connect=MagicMock())
        obj._scan_errors=0
        with redirect_stdout(io.StringIO()):obj._handle_scan_failure('missing tick')
        self.assertEqual(obj.dash.update.call_args.args[1],{})
        self.assertEqual(env['save_export_snapshot'].call_args.args[0]['signals'],[])
        self.assertFalse(env['save_export_snapshot'].call_args.args[0]['ready'])
        self.assertEqual(obj._scan_errors,1)

    def test_native_analysis_latency_does_not_enter_transport_recovery(self):
        obj,env=native_class();obj._history_wait=MagicMock();obj._handle_scan_failure=MagicMock()
        loop=next(n for n in ast.walk(ast.parse(Path('scanner.py').read_text())) if isinstance(n,ast.FunctionDef) and n.name=='_loop')
        block=next(n for n in ast.walk(loop) if isinstance(n,ast.If) and ast.unparse(n.test)=='decision_tick_age > self.health.max_tick_age')
        wrapper=ast.For(target=ast.Name(id='unused',ctx=ast.Store()),iter=ast.List(elts=[ast.Constant(1)],ctx=ast.Load()),body=[block],orelse=[])
        local={'self':obj,'decision_tick_age':31,'tick':{},'t0':0}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper],type_ignores=[])),'scanner.py','exec'),local)
        obj._handle_scan_failure.assert_not_called();obj._history_wait.assert_called_once()
        self.assertTrue(obj._history_gate['blocked'])
