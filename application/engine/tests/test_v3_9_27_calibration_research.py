"""Regression probes for calibration state and research publication boundaries."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import pandas as pd
from calibration import BinnedCalibrator
from event_backtester import EventTrade, BacktestConfig, summarize
from walk_forward import run_walk_forward

def trade(pnl=2.):
    now=datetime(2025,1,1,tzinfo=timezone.utc)
    return EventTrade(now,now+timedelta(minutes=1),now+timedelta(minutes=2),'BUY','probe',80.,None,100.,99.,102.,102.,'TARGET',1,pnl,pnl,0.,0.,0.)
def candles():
    return pd.DataFrame({'Open':[100.]*200,'High':[102.]*200,'Low':[99.]*200,'Close':[101.]*200,'Volume':[10.]*200},index=pd.date_range('2025-01-01',periods=200,freq='5min',tz='UTC'))

class CalibrationStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'model.json'
    def model(self):return BinnedCalibrator(edges=(0,1,101),prior_wins=1,prior_total=1).fit([{'confidence':80.,'won':True}])
    def test_mutated_probability_not_returned(self):
        c=self.model();c.bins[1].probability=float('nan')
        with self.assertRaises(ValueError):c.predict(80.)
    def test_mutated_support_not_returned(self):
        c=self.model();c.bins[1].total=True
        with self.assertRaises(ValueError):c.predict_details(80.)
    def test_mutated_probability_must_match_counts(self):
        c=self.model();c.bins[1].probability=.7
        with self.assertRaises(ValueError):c.predict(80.)
    def test_invalid_other_bin_invalidates_whole_model(self):
        c=self.model();c.bins[0].wins=-1
        with self.assertRaises(ValueError):c.predict(80.)
    def test_mutated_model_not_saved_over_valid_file(self):
        c=self.model();c.save(self.path);before=self.path.read_bytes();c.bins[1].total=-1
        with self.assertRaises(ValueError):c.save(self.path)
        self.assertEqual(self.path.read_bytes(),before)
    def test_persisted_boolean_or_string_numeric_fields_rejected(self):
        for field,value in [('low',False),('high',True),('probability',True),('probability','1.0')]:
            c=self.model();c.save(self.path);data=json.loads(self.path.read_text());data['bins'][0][field]=value;self.path.write_text(json.dumps(data))
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):BinnedCalibrator.load(self.path)
    def test_float_outcome_not_a_binary_label(self):
        with self.assertRaises(ValueError):self.model().fit([{'confidence':80.,'won':1.0}])
    def test_float_evaluation_label_rejected(self):
        with self.assertRaises(ValueError):self.model().evaluate([{'confidence':80.,'won':0.0}])
    def test_missing_bin_invalidates_predictions(self):
        c=self.model();c.bins.pop(0)
        with self.assertRaises(ValueError):c.predict(80.)

class ResearchBoundaryTests(unittest.TestCase):
    def test_duplicate_confidence_trials_rejected(self):
        with self.assertRaises(ValueError):run_walk_forward(candles(),lambda _:[],BacktestConfig(warmup_bars=2),confidence_candidates=(70,70.),train_bars=20,test_bars=10,min_train_trades=1)
    def test_unbounded_profit_factor_not_ranked_as_zero(self):
        def stats(rows,**kwargs):
            threshold=rows[0].threshold
            return {'expectancy_r_95pct_bootstrap':[0.,1.],'expectancy_r':1.,'profit_factor':None if threshold==70 else 4.,'wins':1 if threshold==70 else 0,'losses':0 if threshold==70 else 1,'trades':1}
        class Engine:
            def __init__(self,cfg,calibrator=None):self.cfg=cfg;self.rejections={}
            def run(self,df,*args,**kwargs):return [NS(threshold=self.cfg.min_confidence,confidence=80.,pnl_r=1.)]
        with patch('walk_forward.EventBacktester',Engine),patch('walk_forward.summarize',side_effect=stats):
            rows=run_walk_forward(candles().iloc[:30],lambda _:[],BacktestConfig(warmup_bars=2),confidence_candidates=(70.,80.),train_bars=20,test_bars=10,embargo_bars=0,min_train_trades=1,min_calibration_samples=0)
        self.assertEqual(rows[0]['selected_min_confidence'],70.)
    def test_cash_and_return_opposite_signs_rejected(self):
        t=trade();t.pnl_cash=-2.
        with self.assertRaises(ValueError):summarize([t],bootstrap_samples=1)
    def test_blank_exit_reason_rejected(self):
        t=trade();t.exit_reason=''
        with self.assertRaises(ValueError):summarize([t],bootstrap_samples=1)
    def test_overflowed_profit_factor_rejected_before_publication(self):
        a=trade(1e308);b=trade(-1e-308)
        with self.assertRaises(ValueError):summarize([a,b],bootstrap_samples=1)

class WorkerQuoteTests(unittest.TestCase):
    def setUp(self):
        import server
        self.s=server;old=copy.deepcopy(server.state);oldbt=copy.deepcopy(server.bt_state)
        self.addCleanup(lambda:server.state.update(old));self.addCleanup(lambda:server.bt_state.update(oldbt))
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.result_path=Path(self.tmp.name)/'result.json'
    def run_worker(self,spread=1.,quote=None,connect_error=None,connected=True,web_spread=99.):
        server=self.s;frames=candles();self.cfgs=[];now=datetime.now(timezone.utc)
        tick={'bid':100.,'ask':100.+spread,'mid':100.+spread/2,'spread':spread,'time':now} if quote is None else quote
        class Feed:
            symbol='BTCUSDm'
            disconnected=0
            quote_reads=0
            def connect(self):
                if connect_error:raise connect_error
                return connected
            def disconnect(self):self.disconnected+=1
            def get_ohlcv(self,*args,**kwargs):return frames
            def get_tick(self):self.quote_reads+=1;return tick
        feed=Feed();cfgs=self.cfgs
        class Engine:
            def __init__(self,cfg,*args):cfgs.append(cfg);self.rejections={}
            def run(self,*args,**kwargs):return [trade()]
        class ImmediateThread:
            def __init__(self,target,**kwargs):self.target=target
            def start(self):self.target()
            def is_alive(self):return False
            def join(self,timeout=None):pass
        server.state.update(spread=web_spread,connected=False);server.bt_state.update(running=False,results=None,error='',step='idle')
        with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',return_value=feed,create=True),patch.object(server,'RESULTS_FILE',self.result_path),patch.object(server.threading,'Thread',ImmediateThread),patch('event_backtester.EventBacktester',Engine),patch('event_backtester.block_bootstrap_equity',return_value={}),server.app.test_client() as client:
            response=client.post('/api/backtest/run')
        self.assertEqual(response.status_code,200)
        return feed,copy.deepcopy(server.bt_state)
    def test_worker_uses_own_quote_not_stale_web_state(self):
        feed,state=self.run_worker(spread=1.)
        self.assertEqual(feed.quote_reads,1);self.assertTrue(self.cfgs);self.assertEqual(self.cfgs[0].spread,1.)
    def test_valid_zero_spread_is_not_replaced_with_point_three(self):
        feed,state=self.run_worker(spread=0.,web_spread=0.)
        self.assertEqual(self.cfgs[0].spread,0.)
    def test_missing_quote_blocks_results(self):
        feed,state=self.run_worker(quote={})
        self.assertEqual(state['step'],'error');self.assertFalse(self.result_path.exists())
    def test_stale_quote_blocks_results(self):
        quote={'bid':100.,'ask':101.,'time':datetime.now(timezone.utc)-timedelta(minutes=1)}
        feed,state=self.run_worker(quote=quote)
        self.assertEqual(state['step'],'error');self.assertFalse(self.result_path.exists())
    def test_connect_exception_releases_feed(self):
        feed,state=self.run_worker(connect_error=RuntimeError('injected connection fault'))
        self.assertEqual(feed.disconnected,1);self.assertFalse(state['running'])
    def test_connect_failure_releases_feed(self):
        feed,state=self.run_worker(connected=False)
        self.assertEqual(feed.disconnected,1);self.assertFalse(state['running'])

class PositiveCalibrationTests(unittest.TestCase):
    def test_bool_and_integer_binary_labels_remain_supported(self):
        c=BinnedCalibrator(edges=(0,101)).fit([{'confidence':80.,'won':True},{'confidence':80.,'won':0}])
        self.assertEqual(c.predict(80.),.5);self.assertEqual(c.predict_details(80.)['samples'],2)
        self.assertEqual(c.evaluate([{'confidence':80.,'won':1}])['samples'],1)
    def test_valid_model_round_trip_preserves_support(self):
        c=BinnedCalibrator().fit([{'confidence':80.,'won':True}],fitted_through='2025-01-01T00:00:00+00:00')
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'model';c.save(path);d=BinnedCalibrator.load(path)
            self.assertEqual(d.predict_details(80.),c.predict_details(80.));self.assertEqual(d.fitted_through,c.fitted_through)
    def test_prior_only_fitted_model_remains_valid(self):
        c=BinnedCalibrator().fit([]);self.assertEqual(c.predict(80.),.5);self.assertEqual(c.predict_details(80.)['samples'],0)
        self.assertEqual(c.evaluate([])['samples'],0)
    def test_unfitted_model_cannot_be_saved(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'model'
            with self.assertRaises(ValueError):BinnedCalibrator().save(p)
            self.assertFalse(p.exists())
    def test_invalid_refit_leaves_old_model_and_cutoff(self):
        c=BinnedCalibrator().fit([{'confidence':80.,'won':True}],fitted_through='old');before=c.predict_details(80.)
        with self.assertRaises(ValueError):c.fit([{'confidence':80.,'won':True},{'confidence':float('nan'),'won':False}],fitted_through='new')
        self.assertEqual(c.predict_details(80.),before);self.assertEqual(c.fitted_through,'old')
    def test_mutated_configuration_cannot_drive_a_refit(self):
        c=BinnedCalibrator();c.prior_total=True
        with self.assertRaises(ValueError):c.fit([])
    def test_evaluation_rejects_corrupted_model_even_without_rows(self):
        c=BinnedCalibrator().fit([]);c.bins[0].probability=.7
        with self.assertRaises(ValueError):c.evaluate([])
    def test_invalid_edge_container_is_a_validation_error(self):
        with self.assertRaises(ValueError):BinnedCalibrator(edges=None)

class PositiveSummaryTests(unittest.TestCase):
    def test_zero_rounded_cash_does_not_invent_opposite_sign(self):
        t=trade(.000001);t.pnl_cash=0.;r=summarize([t],bootstrap_samples=1)
        self.assertEqual(r['wins'],1);json.dumps(r,default=str,allow_nan=False)
    def test_commission_can_make_target_exit_a_net_loss(self):
        t=trade(-1.);t.estimated_cost_cash=3.;r=summarize([t],bootstrap_samples=1)
        self.assertEqual(r['losses'],1);self.assertEqual(r['exit_reasons']['TARGET'],1)
    def test_all_winning_profit_factor_remains_null(self):
        r=summarize([trade()],bootstrap_samples=1);self.assertIsNone(r['profit_factor']);json.dumps(r,default=str,allow_nan=False)
    def test_flat_and_losing_profit_factor_is_finite(self):
        r=summarize([trade(0.),trade(-1.)],bootstrap_samples=1);self.assertEqual(r['profit_factor'],0)
    def test_empty_summary_remains_strict_and_neutral(self):
        r=summarize([],bootstrap_samples=1);self.assertEqual(r['trades'],0);self.assertIsNone(r['profit_factor']);json.dumps(r,allow_nan=False)

class PositiveWorkerTests(unittest.TestCase):
    def setUp(self):
        self.case=WorkerQuoteTests();self.case.setUp();self.addCleanup(self.case.doCleanups)
    def test_valid_quote_records_proxy_provenance_and_releases_connection(self):
        feed,state=self.case.run_worker(spread=1.)
        self.assertEqual(state['step'],'done');self.assertFalse(state['running']);self.assertEqual(feed.disconnected,1)
        engine=state['results']['engine'];self.assertEqual(engine['spread_price_units'],1.);self.assertEqual(engine['spread_quote_symbol'],'BTCUSDm')
        self.assertIsNotNone(datetime.fromisoformat(engine['spread_quote_time_utc']).utcoffset())
    def test_invalid_quote_is_not_a_zero_spread_proxy(self):
        quote={'bid':102.,'ask':101.,'time':datetime.now(timezone.utc)}
        feed,state=self.case.run_worker(quote=quote);self.assertEqual(state['step'],'error');self.assertEqual(feed.disconnected,1);self.assertEqual(feed.quote_reads,1)
    def test_missing_quote_does_not_overwrite_previous_report(self):
        self.case.result_path.write_text('{"saved":"previous"}');before=self.case.result_path.read_bytes()
        feed,state=self.case.run_worker(quote={});self.assertEqual(state['step'],'error');self.assertEqual(self.case.result_path.read_bytes(),before)
