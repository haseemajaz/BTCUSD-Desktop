"""Raw research price and dynamic-spread type boundaries."""
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
import pandas as pd
from event_backtester import EventBacktester,BacktestConfig
from walk_forward import run_walk_forward

def frame():
    return pd.DataFrame({'Open':[100.]*6,'High':[100.5]*6,'Low':[99.5]*6,'Close':[100.]*6}, index=pd.date_range('2025-01-01',periods=6,freq='15min',tz='UTC'))
def pattern():
    return NS(signal='BUY',confidence=80.,entry=100.,stop_loss=99.,take_profit=102.,name='test')
def config(**changes):return replace(BacktestConfig(warmup_bars=2,spread=0.,slippage=0.,max_hold_bars=3),**changes)

class ResearchNumericTests(unittest.TestCase):
    def rejected_before_detector(self,df):
        detector=Mock(return_value=[])
        with self.assertRaises(ValueError):EventBacktester(config()).run(df,detector)
        detector.assert_not_called()
    def test_boolean_ohlc_rejected_before_detector(self):self.rejected_before_detector(frame().astype(bool))
    def test_numeric_string_ohlc_rejected_before_detector(self):self.rejected_before_detector(frame().astype(str))
    def test_datetime_ohlc_rejected_before_detector(self):
        df=pd.DataFrame({x:[pd.Timestamp('2025-01-01')]*6 for x in frame().columns},index=frame().index);self.rejected_before_detector(df)
    def test_timedelta_ohlc_rejected_before_detector(self):
        df=pd.DataFrame({x:[pd.Timedelta(seconds=100)]*6 for x in frame().columns},index=frame().index);self.rejected_before_detector(df)
    def test_complex_ohlc_has_typed_validation_error(self):self.rejected_before_detector(frame().astype(complex))
    def test_duplicate_ohlc_columns_has_typed_validation_error(self):
        df=frame();df=pd.concat([df,df[['Open']]],axis=1);self.rejected_before_detector(df)
    def test_numpy_boolean_entry_spread_not_a_price(self):
        df=frame();df['Spread']=np.bool_(True);tester=EventBacktester(config(spread_column='Spread'))
        self.assertEqual(tester.run(df,lambda _: [pattern()]),[]);self.assertGreater(tester.rejections['invalid_dynamic_spread'],0)
    def test_numeric_string_entry_spread_not_a_price(self):
        df=frame();df['Spread']='0.1';tester=EventBacktester(config(spread_column='Spread'))
        self.assertEqual(tester.run(df,lambda _: [pattern()]),[]);self.assertGreater(tester.rejections['invalid_dynamic_spread'],0)
    def test_numpy_boolean_spread_during_open_trade_aborts(self):
        df=frame();df['Spread']=pd.Series([0.,0.,0.,np.bool_(True),0.,0.],index=df.index,dtype=object)
        with self.assertRaisesRegex(ValueError,'open trade'):EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()])
    def test_walk_forward_rejects_raw_boolean_prices(self):
        with self.assertRaises(ValueError):run_walk_forward(frame().astype(bool),lambda _:[],config(),train_bars=3,test_bars=2,embargo_bars=0,min_train_trades=1)
    def test_one_boolean_price_is_not_hidden_by_object_dtype(self):
        df=frame().astype(object);df.iloc[1,0]=True;self.rejected_before_detector(df)
    def test_one_numeric_string_price_is_not_hidden_by_object_dtype(self):
        df=frame().astype(object);df.iloc[1,0]='100';self.rejected_before_detector(df)
    def test_none_price_rejects(self):
        df=frame().astype(object);df.iloc[1,0]=None;self.rejected_before_detector(df)
    def test_nullable_missing_price_rejects(self):
        df=frame().astype('Float64');df.iloc[1,0]=pd.NA;self.rejected_before_detector(df)
    def test_nan_price_rejects(self):
        df=frame();df.iloc[1,0]=np.nan;self.rejected_before_detector(df)
    def test_infinite_price_rejects(self):
        df=frame();df.iloc[1,1]=np.inf;self.rejected_before_detector(df)
    def test_integer_ohlc_supported(self):
        df=frame();df['High']=101.;df['Low']=99.;df=df.astype('int64')
        self.assertTrue(EventBacktester(config()).run(df,lambda _:[pattern()]))
    def test_numpy_float32_ohlc_supported(self):
        self.assertTrue(EventBacktester(config()).run(frame().astype('float32'),lambda _:[pattern()]))
    def test_object_wrapped_real_ohlc_supported(self):
        self.assertTrue(EventBacktester(config()).run(frame().astype(object),lambda _:[pattern()]))
    def test_unrelated_text_annotations_do_not_become_prices(self):
        df=frame();df['notes']='annotation';self.assertTrue(EventBacktester(config()).run(df,lambda _:[pattern()]))
    def invalid_entry_spread(self,value):
        df=frame();df['Spread']=pd.Series([value]*len(df),index=df.index,dtype=object)
        tester=EventBacktester(config(spread_column='Spread'))
        self.assertEqual(tester.run(df,lambda _:[pattern()]),[])
        self.assertGreater(tester.rejections['invalid_dynamic_spread'],0)
    def test_complex_entry_spread_rejects(self):self.invalid_entry_spread(0.1+0j)
    def test_overflowing_integer_entry_spread_rejects(self):self.invalid_entry_spread(10**400)
    def test_python_boolean_entry_spread_rejects(self):self.invalid_entry_spread(True)
    def invalid_open_spread(self,value):
        df=frame();df['Spread']=pd.Series([0.,0.,0.,value,0.,0.],index=df.index,dtype=object)
        with self.assertRaisesRegex(ValueError,'open trade'):EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()])
    def test_numeric_string_spread_during_open_trade_aborts(self):self.invalid_open_spread('0.1')
    def test_nonfinite_spread_during_open_trade_aborts(self):self.invalid_open_spread(np.nan)
    def test_valid_zero_dynamic_spread_supported(self):
        df=frame();df['Spread']=np.float64(0.);trades=EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()]);self.assertTrue(trades);self.assertEqual(trades[0].spread_entry,0.)
    def test_valid_numpy_float32_dynamic_spread_supported(self):
        df=frame();df['Spread']=np.float32(.1);self.assertTrue(EventBacktester(config(spread_column='Spread')).run(df,lambda _:[pattern()]))
    def test_valid_run_does_not_rewrite_source_frame(self):
        df=frame();before=df.copy(deep=True);EventBacktester(config()).run(df,lambda _:[pattern()]);pd.testing.assert_frame_equal(df,before)
    def test_invalid_run_does_not_coerce_source_frame(self):
        df=frame().astype(str);before=df.copy(deep=True);self.rejected_before_detector(df);pd.testing.assert_frame_equal(df,before)
    def test_duplicate_configured_spread_columns_reject_before_detector(self):
        df=frame();df['Spread']=0.;df=pd.concat([df,df[['Spread']]],axis=1);detector=Mock(return_value=[pattern()])
        with self.assertRaisesRegex(ValueError,'duplicate'):EventBacktester(config(spread_column='Spread')).run(df,detector)
        detector.assert_not_called()
    def test_valid_walk_forward_empty_signal_control_supported(self):
        reports=run_walk_forward(frame(),lambda _:[],config(),train_bars=3,test_bars=2,embargo_bars=0,min_train_trades=1)
        self.assertEqual(len(reports),1);self.assertEqual(reports[0]['status'],'INSUFFICIENT_TRAINING_SAMPLE')
    def test_zero_text_spread_is_not_supported_zero_price(self):self.invalid_entry_spread('0')
