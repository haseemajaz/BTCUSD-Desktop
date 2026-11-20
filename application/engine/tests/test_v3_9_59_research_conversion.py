"""Nonzero-preserving research conversion and explicit config fallback."""
import unittest
import math
import random
from fractions import Fraction
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import numpy as np
import pandas as pd
import runtime_utils as runtime
from event_backtester import BacktestConfig,EventBacktester,EventTrade,validate_backtest_config,summarize,block_bootstrap_equity
from walk_forward import run_walk_forward
from backtest import monte_carlo
from signal_filter import SignalFilter
from mtf_engine import MTFDecisionFunction
from test_v3_9_48_research_numeric_inputs import frame,pattern,config

TINY=Fraction(1,10**400)

def trade(value):
    times=pd.date_range('2025-01-01',periods=3,freq='15min',tz='UTC')
    return EventTrade(times[0],times[1],times[2],'BUY','probe',80.,None,100.,99.,102.,100.,'TIME',1,0.,value,0.,0.,0.)

class ConversionHelperTests(unittest.TestCase):
    def test_helper_positive_underflow_rejects(self):
        with self.assertRaises(ValueError):runtime.finite_float(TINY)
    def test_helper_negative_underflow_rejects(self):
        with self.assertRaises(ValueError):runtime.finite_float(-TINY)
    def test_helper_preserves_true_signed_zeros(self):
        for value in (-0.0,0.0):
            result=runtime.finite_float(value);self.assertEqual(math.copysign(1,result),math.copysign(1,value))
    def test_helper_supported_real_scalars(self):
        for value in (1,1.5,np.float32(.5),np.float64(.25),Fraction(1,2),5e-324):self.assertEqual(runtime.finite_float(value),float(value))
    def test_helper_invalid_types_and_nonfinite_reject(self):
        for value in (True,np.bool_(True),'1',None,complex(1),math.inf,math.nan,10**400):
            with self.assertRaises(ValueError):runtime.finite_float(value)

class ResearchConversionTests(unittest.TestCase):
    def rejected_control(self,name):
        detector=Mock(return_value=[])
        with self.assertRaises(ValueError):EventBacktester(config(**{name:TINY})).run(frame(),detector)
        detector.assert_not_called()
    def test_fixed_spread_underflow_rejects_before_detector(self):self.rejected_control('spread')
    def test_slippage_underflow_rejects_before_detector(self):self.rejected_control('slippage')
    def test_commission_underflow_rejects_before_detector(self):self.rejected_control('commission_per_lot_per_side')
    def test_lot_size_underflow_rejects_before_detector(self):self.rejected_control('lot_size')
    def test_contract_size_underflow_rejects_before_detector(self):self.rejected_control('contract_size')
    def test_confidence_control_underflow_rejects(self):self.rejected_control('min_confidence')
    def test_probability_control_underflow_rejects(self):self.rejected_control('min_calibrated_probability')
    def test_max_spread_underflow_rejects(self):self.rejected_control('max_spread')
    def test_walk_forward_trial_underflow_rejects_even_without_folds(self):
        detector=Mock(return_value=[])
        with self.assertRaises(ValueError):run_walk_forward(frame(),detector,config(),confidence_candidates=(TINY,),train_bars=20,test_bars=10)
        detector.assert_not_called()
    def test_walk_forward_probability_underflow_rejects_without_folds(self):
        with self.assertRaises(ValueError):run_walk_forward(frame(),lambda _:[],config(),min_calibrated_probability=TINY,train_bars=20,test_bars=10)
    def test_signal_filter_confidence_underflow_rejects(self):
        with self.assertRaises(ValueError):SignalFilter(min_confidence=TINY)
    def test_mtf_confidence_underflow_rejects_on_construction(self):
        with self.assertRaises(ValueError):MTFDecisionFunction({},scan_timeframes=('M15',),htf_timeframes=(),min_confidence=TINY)
    def test_dynamic_underflow_before_entry_rejects_not_free(self):
        df=frame();df['Spread']=pd.Series([TINY]*len(df),index=df.index,dtype=object);tester=EventBacktester(config(spread_column='Spread'))
        self.assertEqual(tester.run(df,lambda _:[pattern()]),[]);self.assertGreater(tester.rejections['invalid_dynamic_spread'],0)
    def test_dynamic_underflow_during_open_trade_aborts(self):
        df=frame();df['Spread']=pd.Series([0.,0.,0.,TINY,0.,0.],index=df.index,dtype=object)
        with self.assertRaisesRegex(ValueError,'open trade'):EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()])
    def test_summary_positive_r_not_reclassified_as_flat(self):
        with self.assertRaises(ValueError):summarize([trade(TINY)],bootstrap_samples=2)
    def test_summary_negative_r_not_reclassified_as_flat(self):
        with self.assertRaises(ValueError):summarize([trade(-TINY)],bootstrap_samples=2)
    def test_bootstrap_positive_r_rejects_before_rng(self):
        with patch('event_backtester.random.Random') as rng:
            rng.return_value.randrange.return_value=0
            with self.assertRaises(ValueError):block_bootstrap_equity([NS(pnl_r=TINY)],n_trades=1,n_simulations=1)
            rng.assert_not_called()
    def test_bootstrap_negative_r_rejects_before_rng(self):
        with self.assertRaises(ValueError):block_bootstrap_equity([NS(pnl_r=-TINY)],n_trades=1,n_simulations=1)
    def test_legacy_tiny_win_mean_rejects(self):
        with self.assertRaises(ValueError):monte_carlo(100,TINY,0,n_trades=1,n_simulations=1)
    def test_legacy_tiny_loss_mean_rejects(self):
        with self.assertRaises(ValueError):monte_carlo(0,0,-TINY,n_trades=1,n_simulations=1)
    def test_legacy_tiny_win_rate_rejects(self):
        with self.assertRaises(ValueError):monte_carlo(TINY,1,-1,n_trades=1,n_simulations=1)
    def test_falsy_invalid_config_does_not_use_defaults(self):
        for value in (False,0,'',{}):
            detector=Mock(return_value=[])
            with self.assertRaises(ValueError):EventBacktester(value).run(frame(),detector)
            detector.assert_not_called()
    def test_valid_falsy_config_is_retained(self):
        class FalsyConfig(BacktestConfig):
            def __bool__(self):return False
        cfg=FalsyConfig(warmup_bars=2,spread=0.,slippage=0.,max_hold_bars=3);tester=EventBacktester(cfg)
        self.assertIs(tester.config,cfg);self.assertTrue(tester.run(frame(),lambda _:[pattern()]))
    def test_none_still_selects_canonical_defaults(self):self.assertEqual(EventBacktester(None).config,BacktestConfig())
    def test_legitimate_zero_controls_and_returns_supported(self):
        cfg=config(min_confidence=0,min_calibrated_probability=0,max_spread=0)
        self.assertTrue(EventBacktester(cfg).run(frame(),lambda _:[pattern()]))
        s=summarize([trade(0.)],bootstrap_samples=2);self.assertEqual(s['breakeven'],1);self.assertEqual(s['wins'],0)
        self.assertEqual(block_bootstrap_equity([NS(pnl_r=0.)],n_trades=1,n_simulations=1)['p50'],10000.)
    def test_representable_fractions_remain_supported(self):
        cfg=config(spread=Fraction(1,10),slippage=0.);self.assertTrue(EventBacktester(cfg).run(frame(),lambda _:[pattern()]))
        self.assertEqual(summarize([trade(Fraction(1,2))],bootstrap_samples=2)['wins'],1)
    def test_subnormal_conversions_do_not_impose_extra_cutoff(self):
        validate_backtest_config(config(spread=5e-324));self.assertEqual(summarize([trade(5e-324)],bootstrap_samples=2)['wins'],1)
    def test_supported_numpy_controls_remain_valid(self):
        self.assertTrue(EventBacktester(config(spread=np.float32(.1))).run(frame(),lambda _:[pattern()]))
    def test_input_frame_is_not_mutated_by_rejection(self):
        df=frame();df['Spread']=pd.Series([TINY]*len(df),index=df.index,dtype=object);before=df.copy(deep=True)
        self.assertEqual(EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()]),[]);pd.testing.assert_frame_equal(df,before)
    def test_rounding_small_representable_r_does_not_make_it_flat(self):
        s=summarize([trade(1e-8)],bootstrap_samples=2);self.assertEqual(s['wins'],1);self.assertEqual(s['total_r'],0.)
    def test_local_rng_state_remains_unchanged(self):
        state=random.getstate();block_bootstrap_equity([NS(pnl_r=1.)],n_trades=2,n_simulations=2);self.assertEqual(random.getstate(),state)
    def test_supported_zero_fold_controls_remain_valid(self):
        self.assertEqual(run_walk_forward(frame(),lambda _:[],config(),confidence_candidates=(0.,),min_calibrated_probability=0.,train_bars=20,test_bars=10),[])

if __name__=='__main__':unittest.main()
