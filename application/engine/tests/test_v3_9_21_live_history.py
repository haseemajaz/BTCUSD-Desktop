"""Live gap isolation plus actual Flask scanner-loop regression coverage.

MT5 and expensive analysis/publication services are doubled. Tests execute the
real server scanner loop through a single cycle; they do not connect to MT5.
"""
import copy
import io
import unittest
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
import server
from data_manager import inspect_quality, assert_usable
from live_history import prepare_live_history, collect_live_histories, history_signal_gate
from candle_matrix import build_candle_matrix
from trade_radar import scan_trade_radar
from analysis_export import build_export_snapshot


FIXTURE_ANCHOR=pd.Timestamp.now(tz='UTC')

def fresh_anchor(case):
    """Round 81 Bundle 1: FIXTURE_ANCHOR is set once at import,
    so in a long suite run the fixture candles age past the
    production freshness gates before later tests execute
    (diagnosed in the Round 81 audit: failure counts scaled
    with run duration - 2 at 145s, 13 at 342s - and an aged
    anchor reproduces the failures deterministically).
    Re-anchor at each freshness-sensitive test's setup and
    restore afterwards; the v3_9_71 pattern, hoisted here.
    Tests that deliberately age the anchor patch it inside
    the test and are unaffected."""
    global FIXTURE_ANCHOR
    previous=FIXTURE_ANCHOR
    case.addCleanup(_restore_anchor,previous)
    FIXTURE_ANCHOR=pd.Timestamp.now(tz='UTC')

def _restore_anchor(value):
    global FIXTURE_ANCHOR
    FIXTURE_ANCHOR=value

def candles(tf='M1', n=500):
    steps={'M1':'min','M5':'5min','M15':'15min','H1':'h'}
    step=pd.Timedelta(steps[tf] if steps[tf] not in {'min','h'} else '1'+steps[tf])
    index=pd.date_range(end=FIXTURE_ANCHOR-step,periods=n,freq=steps[tf])
    values=100+np.sin(np.arange(n)/10)
    return pd.DataFrame({'Open':values,'High':values+2,'Low':values-2,
                         'Close':values+.25,'Volume':np.ones(n)*10},index=index)


class LiveHistoryTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self)
    def test_complete_history_is_unchanged(self):
        data=candles();selected,report=prepare_live_history(data,'M1')
        assert_frame_equal(selected,data);self.assertEqual(report['status'],'READY')

    def test_old_gap_selects_newest_suffix_only(self):
        data=candles().drop(candles().index[100])
        selected,report=prepare_live_history(data,'M1')
        self.assertTrue(report['accepted']);self.assertEqual(report['usable_rows'],399)
        self.assertEqual(report['missing_intervals'],1);self.assertEqual(report['dropped_rows'],100)
        self.assertEqual(selected.index[0],candles().index[101])
        assert_usable(inspect_quality(selected,'M1'))

    def test_recent_gap_waits_for_warmup(self):
        data=candles().drop(candles().index[450]);selected,report=prepare_live_history(data,'M1')
        self.assertIsNone(selected);self.assertEqual(report['status'],'WARMING_UP')
        self.assertEqual(report['usable_rows'],49)

    def test_multiple_gaps_cut_after_last_gap(self):
        data=candles().drop(candles().index[[50,200]])
        selected,report=prepare_live_history(data,'M1')
        self.assertEqual(report['gap_count'],2);self.assertEqual(len(selected),299)
        self.assertEqual(selected.index[0],candles().index[201])

    def test_gap_timestamps_are_preserved_for_diagnosis(self):
        data=candles().drop(candles().index[100]);_,report=prepare_live_history(data,'M1')
        self.assertEqual(report['gap_locations'][0]['before'],str(candles().index[99]))
        self.assertEqual(report['gap_locations'][0]['after'],str(candles().index[101]))

    def test_off_grid_history_is_not_salvaged(self):
        data=candles();idx=list(data.index);idx[50]+=pd.Timedelta(seconds=20);data.index=pd.DatetimeIndex(idx)
        selected,report=prepare_live_history(data,'M1')
        self.assertIsNone(selected);self.assertEqual(report['status'],'INVALID')
        self.assertIn('off-grid',report['reason'])

    def test_bad_pre_gap_price_is_not_hidden_by_trimming(self):
        data=candles();data.iloc[0,data.columns.get_loc('High')]=1;data=data.drop(data.index[100])
        selected,report=prepare_live_history(data,'M1')
        self.assertIsNone(selected);self.assertIn('invalid OHLC',report['reason'])

    def test_nonfinite_price_fails_closed(self):
        data=candles();data.iloc[0,0]=float('inf')
        selected,report=prepare_live_history(data,'M1')
        self.assertIsNone(selected);self.assertIn('non-finite',report['reason'])

    def test_nonpositive_price_fails_closed(self):
        data=candles();data.iloc[0,data.columns.get_loc('Low')]=0
        selected,report=prepare_live_history(data,'M1');self.assertIsNone(selected)
        self.assertIn('nonpositive',report['reason'])

    def test_invalid_volume_fails_closed(self):
        for value in [-1,float('nan'),float('inf')]:
            with self.subTest(value=value):
                data=candles();data.iloc[0,data.columns.get_loc('Volume')]=value
                selected,report=prepare_live_history(data,'M1');self.assertIsNone(selected)
                self.assertIn('Volume',report['reason'])

    def test_reversed_history_is_not_reordered(self):
        selected,report=prepare_live_history(candles().iloc[::-1],'M1')
        self.assertIsNone(selected);self.assertIn('chronological',report['reason'])

    def test_duplicate_history_is_not_deduplicated(self):
        data=candles();idx=list(data.index);idx[10]=idx[9];data.index=pd.DatetimeIndex(idx)
        selected,report=prepare_live_history(data,'M1');self.assertIsNone(selected)
        self.assertIn('duplicate',report['reason'])

    def test_naive_timestamps_are_not_invented_as_utc(self):
        data=candles();data.index=data.index.tz_localize(None)
        selected,report=prepare_live_history(data,'M1');self.assertIsNone(selected)
        self.assertIn('timezone-aware',report['reason'])

    def test_missing_timestamp_is_rejected(self):
        data=candles();idx=list(data.index);idx[50]=pd.NaT;data.index=pd.DatetimeIndex(idx)
        selected,report=prepare_live_history(data,'M1');self.assertIsNone(selected)
        self.assertIn('missing timestamps',report['reason'])

    def test_no_history_is_unavailable(self):
        selected,report=prepare_live_history(None,'M1');self.assertIsNone(selected)
        self.assertEqual(report['status'],'UNAVAILABLE')

    def test_empty_history_is_invalid(self):
        selected,report=prepare_live_history(candles(n=0),'M1');self.assertIsNone(selected)
        self.assertIn('no price rows',report['reason'])

    def test_199_bars_do_not_warm_long_indicators(self):
        selected,report=prepare_live_history(candles(n=199),'M1');self.assertIsNone(selected)
        self.assertEqual(report['status'],'WARMING_UP')

    def test_200_bars_pass_required_warmup(self):
        selected,report=prepare_live_history(candles(n=200),'M1');self.assertEqual(len(selected),200)
        self.assertTrue(report['accepted'])

    def test_warmup_cannot_be_lowered_or_boolean(self):
        for value in [True,199,0,200.0]:
            with self.subTest(value=value),self.assertRaises(ValueError):
                prepare_live_history(candles(),'M1',min_bars=value)

    def test_unknown_timeframe_is_rejected(self):
        with self.assertRaises(ValueError):prepare_live_history(candles(),'BAD')

    def test_collect_isolates_invalid_timeframe(self):
        data={'M1':candles(),'M5':candles('M5',199),'M15':None}
        feed=SimpleNamespace(get_ohlcv=lambda tf,bars:data[tf])
        frames,reports=collect_live_histories(feed,list(data))
        self.assertEqual(list(frames),['M1']);self.assertEqual(len(reports),3)
        self.assertTrue(history_signal_gate(reports)['blocked'])

    def test_collect_isolates_native_decode_value_error(self):
        def fetch(tf,bars):
            if tf=='M5':raise ValueError('invalid broker epoch')
            return candles()
        frames,reports=collect_live_histories(SimpleNamespace(get_ohlcv=fetch),['M5','M1'])
        self.assertEqual(list(frames),['M1']);self.assertEqual(reports['M5']['status'],'INVALID')

    def test_transport_error_is_not_disguised_as_history_fault(self):
        feed=SimpleNamespace(get_ohlcv=MagicMock(side_effect=OSError('native transport failure')))
        with self.assertRaises(OSError):collect_live_histories(feed,['M1'])

    def test_research_and_radar_still_reject_unsegmented_gap(self):
        data=candles().drop(candles().index[100])
        with self.assertRaisesRegex(ValueError,'missing intervals'):
            assert_usable(inspect_quality(data,'M1'))
        with self.assertRaisesRegex(ValueError,'missing intervals'):
            scan_trade_radar({'M1':data},build_candle_matrix({'M1':data},['M1']))

    def test_selected_suffix_passes_real_radar_and_export(self):
        source=candles().drop(candles().index[100]);selected,report=prepare_live_history(source,'M1')
        frames={'M1':selected};matrix=build_candle_matrix(frames,['M1'])
        radar=scan_trade_radar(frames,matrix)
        result=build_export_snapshot(symbol='BTCUSDm',df_map=frames,filtered={},
            intelligence={},radar=radar,candle_matrix=matrix,fib_fvg={})
        self.assertEqual(result['timeframes'],['M1']);self.assertTrue(report['accepted'])

    def test_source_frame_is_not_mutated(self):
        source=candles().drop(candles().index[100]);before=source.copy(deep=True)
        prepare_live_history(source,'M1');assert_frame_equal(source,before)

    def test_timezone_offset_is_retained_not_changed(self):
        source=candles();source.index=source.index.tz_convert('Asia/Karachi')
        selected,report=prepare_live_history(source,'M1')
        self.assertTrue(report['accepted']);self.assertEqual(str(selected.index.tz),'Asia/Karachi')

    def test_incomplete_or_missing_reports_block_signal_gate(self):
        self.assertTrue(history_signal_gate({})['blocked'])
        self.assertTrue(history_signal_gate({'M1':{'accepted':True},'H1':{'accepted':False}})['blocked'])
        self.assertFalse(history_signal_gate({'M1':{'accepted':True}})['blocked'])

    def test_text_export_includes_history_and_signal_gate_evidence(self):
        from analysis_export import render_text
        text=render_text({'history_quality':{'M1':{'status':'WARMING_UP'}},
                          'history_signal_gate':{'blocked':True},'candles':{},'signals':[]})
        self.assertIn('HISTORY_QUALITY',text);self.assertIn('WARMING_UP',text)
        self.assertIn('HISTORY_SIGNAL_GATE',text)


class StopCycle(BaseException):
    pass


class WebScannerHistoryTests(unittest.TestCase):
    def setUp(self):
        fresh_anchor(self)
    def run_cycle(self,frames,account_hook=None,patterns=None,cycles=1,cycle_hook=None,vote_hook=None,detector_hook=None,persistence_hook=None,feed_hook=None):
        previous=copy.deepcopy(server.state);cache=copy.deepcopy(server.terminal_cache)
        self.addCleanup(lambda:server.state.update(previous))
        self.addCleanup(lambda:server.terminal_cache.update(cache))
        server.state.update(signals=[{'name':'stale'}],candles={'M5':[{'old':True}]},scan_count=0,
                            diag={},error='',connected=False)
        server.terminal_cache['timeframes']={'M5':[{'old':True}]}
        feed=SimpleNamespace(symbol='BTCUSDm',connect=MagicMock(return_value=True),
            disconnect=MagicMock(),get_tick=lambda:{'bid':100,'ask':100.1,'mid':100.05,
              'spread':.1,'time':datetime.now(timezone.utc)},
            get_ohlcv=lambda tf,bars:frames.get(tf),get_account=account_hook or (lambda:{}))
        if feed_hook:feed_hook(feed)
        packet=SimpleNamespace(to_dict=lambda:{'ready':True},candidates=[])
        router=SimpleNamespace(filter_results=lambda frames,regime:(frames,[]))
        news=SimpleNamespace(evaluate=lambda now:SimpleNamespace(blocked=False,reason='clear'))
        sf=SimpleNamespace(process=lambda *args,**kwargs:(patterns or {}, {}, {'name':'NEUTRAL'},False,''))
        checked=[]
        def radar(data,*args,**kwargs):
            for tf,df in data.items():assert_usable(inspect_quality(df,tf))
            checked.append(list(data));return packet
        with ExitStack() as stack:
            for name,value in {'MT5_AVAILABLE':True,'MT5Feed':lambda symbol:feed,'TIMEFRAMES':list(frames),
                'DB_AVAILABLE':persistence_hook is not None,'RegimeRouter':lambda:router,'scan_all':detector_hook or (lambda *a:[]),
                'detect_playbooks':lambda *a:[],'scan_trade_radar':radar,
                'build_candle_matrix':lambda *a:packet,'build_fib_fvg_analysis':lambda *a:packet,
                'build_smc_price_action':lambda *a:packet,'build_ma_rsi_analysis':lambda *a:packet,
                'build_fib_fvg_research':lambda *a:{},'update_zone_tracker':lambda *a:{'latest_events':[]},
                'filter_signal_map':lambda packet,signals:(signals,[]),
                'vote':vote_hook or (lambda *a,**kw:SimpleNamespace(side='BUY' if patterns else 'NONE')),
                'build_export_snapshot':lambda **kw:{},'save_export_snapshot':lambda *a:None}.items():
                stack.enter_context(patch.object(server,name,value,create=(name in {'MT5Feed','scan_all','detect_playbooks'})))
            if persistence_hook is not None:
                for name in ['save_all_signal','save_tick','_save_best_setups_to_db']:
                    stack.enter_context(patch.object(server,name,lambda *args:None))
                stack.enter_context(patch.object(server,'resolve_pending_via_ticks',persistence_hook))
            for name in ['save_candle_matrix','save_fib_fvg','save_smc_price_action','save_ma_rsi',
                         'save_fib_fvg_research','save_radar']:
                stack.enter_context(patch.object(server,name,lambda *args:None))
            stack.enter_context(patch.object(server.NewsGate,'from_csv',return_value=news))
            stack.enter_context(patch('signal_filter.SignalFilter',return_value=sf))
            stack.enter_context(patch('signal_filter.compute_mtf_confluence',return_value={}))
            sleep_count=[0];boundary_state={};disconnects_at_boundary=[0]
            def stop_after_cycles(seconds,*args):
                sleep_count[0]+=1
                if sleep_count[0]>=cycles:
                    boundary_state.update(copy.deepcopy(server.state))
                    disconnects_at_boundary[0]=feed.disconnect.call_count
                    raise StopCycle()
                if cycle_hook:cycle_hook()
            stack.enter_context(patch.object(server,'_wait_for_stop',side_effect=stop_after_cycles))
            with redirect_stdout(io.StringIO()),self.assertRaises(StopCycle):server.scanner_loop()
        feed.disconnects_at_cycle_boundary=disconnects_at_boundary[0]
        self.assertEqual(feed.disconnect.call_count,disconnects_at_boundary[0]+1)
        return feed,checked,boundary_state

    def test_actual_web_loop_isolates_recent_gap_without_reconnecting(self):
        frames={'M1':candles(),'M5':candles('M5').drop(candles('M5').index[450]),'M15':candles('M15')}
        feed,checked,state=self.run_cycle(frames)
        self.assertEqual(checked,[['M1','M15']]);self.assertEqual(state['scan_count'],1)
        self.assertEqual(state['signals'],[]);self.assertTrue(state['history_signal_gate']['blocked'])
        self.assertEqual(state['history_quality']['M5']['status'],'WARMING_UP')
        self.assertNotIn('M5',server.terminal_cache['timeframes']);self.assertEqual(feed.disconnects_at_cycle_boundary,0)
        self.assertEqual(feed.connect.call_count,1)

    def test_actual_web_loop_waits_on_all_bad_frames_without_reconnecting(self):
        frames={'M1':candles(n=100),'M5':None}
        feed,checked,state=self.run_cycle(frames)
        self.assertEqual(checked,[]);self.assertEqual(state['signals'],[])
        self.assertEqual(state['timeframes_ready'],0);self.assertIn('Waiting',state['error'])
        self.assertEqual(feed.disconnects_at_cycle_boundary,0);self.assertEqual(feed.connect.call_count,1)

    def test_actual_web_loop_accepts_warmed_suffix_without_crossing_gap(self):
        frames={'M1':candles().drop(candles().index[100]),'M5':candles('M5'),'M15':candles('M15')}
        feed,checked,state=self.run_cycle(frames)
        self.assertEqual(state['history_quality']['M1']['usable_rows'],399)
        self.assertEqual(state['history_quality']['M1']['status'],'CONTIGUOUS_SUFFIX')
        self.assertEqual(state['scan_count'],1);self.assertFalse(state['history_signal_gate']['blocked'])
        self.assertEqual(state['error'],'');self.assertEqual(feed.disconnects_at_cycle_boundary,0)

    def test_health_exposes_blocked_history_diagnostics(self):
        _,_,state=self.run_cycle({'M1':candles(n=100),'M5':None})
        with server.app.test_client() as client:
            health=client.get('/api/system/status').get_json()
        self.assertTrue(health['history_signal_gate']['blocked'])
        self.assertIn('M1',health['history_quality'])


    def test_cached_packet_is_not_ready_during_history_wait(self):
        import tempfile
        from pathlib import Path
        self.run_cycle({'M1':candles(n=100),'M5':None})
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'DATA_DIR',Path(tmp)),server.app.test_client() as client:
            (Path(tmp)/'latest_radar.json').write_text('{"ready":true,"candidates":[]}')
            packet=client.get('/api/radar').get_json()
        self.assertFalse(packet['ready']);self.assertTrue(packet['cached_previous_analysis'])
        self.assertTrue(packet['history_signal_gate']['blocked'])

    def test_old_ai_export_is_refused_during_history_wait(self):
        self.run_cycle({'M1':candles(n=100),'M5':None})
        with patch.object(server,'export_latest_to_desktop') as export,server.app.test_client() as client:
            response=client.post('/api/export-ai-analysis')
        self.assertEqual(response.status_code,409);export.assert_not_called()

    def test_chart_endpoint_exposes_frame_warmup_reason(self):
        self.run_cycle({'M1':candles(),'M5':candles('M5',100),'M15':candles('M15')})
        with server.app.test_client() as client:
            response=client.get('/api/terminal/candles?tf=M5').get_json()
        self.assertFalse(response['ready']);self.assertEqual(response['history_quality']['status'],'WARMING_UP')
