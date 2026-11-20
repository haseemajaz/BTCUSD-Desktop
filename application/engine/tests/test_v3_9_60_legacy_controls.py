"""Legacy entry-point control validation precedes native work."""
import unittest,io,math
from contextlib import redirect_stdout
from decimal import Decimal
from fractions import Fraction
from unittest.mock import Mock,patch
import numpy as np
import backtest as bt
from test_v3_9_16_legacy_export import frame

TINY=Fraction(1,10**400)
class FloatWrapper:
    def __float__(self):return 68.
class FalsyList(list):
    def __bool__(self):return False

class LegacyControlTests(unittest.TestCase):
    def runner_rejects(self,**kwargs):
        with patch.object(bt,'MT5_AVAILABLE',True),patch.object(bt,'MT5Feed',create=True) as feed,redirect_stdout(io.StringIO()):
            feed.return_value.connect.return_value=True
            feed.return_value.get_ohlcv.return_value=None
            with self.assertRaises(ValueError):bt.run_backtest(**kwargs)
            feed.assert_not_called()
    def direct_rejects(self,value,tf='H1'):
        tester=bt.Backtester(50,5);tester.trades=['sentinel'];tester._trade_id=42
        with patch.object(bt,'scan_all',return_value=[],create=True) as detector:
            with self.assertRaises(ValueError):tester.run(frame(periods=80),tf,value)
            detector.assert_not_called();self.assertEqual(tester.trades,['sentinel']);self.assertEqual(tester._trade_id,42)
    def runner_accepts(self,**kwargs):
        feed=Mock();feed.connect.return_value=True;feed.get_ohlcv.return_value=None
        with patch.object(bt,'MT5_AVAILABLE',True),patch.object(bt,'MT5Feed',return_value=feed,create=True),redirect_stdout(io.StringIO()):
            self.assertIsNone(bt.run_backtest(**kwargs))
        feed.connect.assert_called_once();feed.disconnect.assert_called_once();return feed
    def test_empty_timeframe_list_rejects(self):self.runner_rejects(timeframes=[])
    def test_empty_timeframe_tuple_rejects(self):self.runner_rejects(timeframes=())
    def test_empty_timeframe_text_rejects(self):self.runner_rejects(timeframes='')
    def test_boolean_timeframes_rejects(self):self.runner_rejects(timeframes=False)
    def test_numeric_timeframes_rejects(self):self.runner_rejects(timeframes=0)
    def test_empty_mapping_timeframes_rejects(self):self.runner_rejects(timeframes={})
    def test_boolean_confidence_rejects(self):self.runner_rejects(min_confidence=True)
    def test_boolean_balance_rejects(self):self.runner_rejects(initial_balance=True)
    def test_boolean_risk_rejects(self):self.runner_rejects(risk_pct=True)
    def test_numpy_boolean_controls_reject(self):
        for name in ('min_confidence','initial_balance','risk_pct'):
            with self.subTest(name=name):self.runner_rejects(**{name:np.bool_(True)})
    def test_unsupported_float_wrapper_rejects(self):self.runner_rejects(min_confidence=FloatWrapper())
    def test_overflowing_integer_is_typed(self):self.runner_rejects(initial_balance=10**400)
    def test_fraction_confidence_underflow_rejects(self):self.runner_rejects(min_confidence=TINY)
    def test_decimal_confidence_underflow_rejects(self):self.runner_rejects(min_confidence=Decimal('1e-400'))
    def test_text_confidence_underflow_rejects(self):self.runner_rejects(min_confidence='1e-400')
    def test_unrepresentable_risk_rejects_before_native(self):self.runner_rejects(risk_pct=5e-324)
    def test_unrepresentable_risk_cash_rejects_before_native(self):self.runner_rejects(initial_balance=5e-324)
    def test_invalid_controls_reject_even_when_mt5_unavailable(self):
        with patch.object(bt,'MT5_AVAILABLE',False),self.assertRaises(ValueError):bt.run_backtest(min_confidence=True)
    def test_direct_boolean_confidence_rejects(self):self.direct_rejects(True)
    def test_direct_numpy_boolean_rejects(self):self.direct_rejects(np.bool_(True))
    def test_direct_fraction_underflow_rejects(self):self.direct_rejects(TINY)
    def test_direct_decimal_underflow_rejects(self):self.direct_rejects(Decimal('1e-400'))
    def test_direct_text_underflow_rejects(self):self.direct_rejects('1e-400')
    def test_direct_overflowing_integer_is_typed(self):self.direct_rejects(10**400)
    def test_direct_float_wrapper_rejects(self):self.direct_rejects(FloatWrapper())
    def test_unhashable_direct_timeframe_is_typed(self):self.direct_rejects(68.,tf=[])
    def test_none_timeframes_retains_defaults(self):
        feed=self.runner_accepts(timeframes=None);self.assertEqual([c.args[0] for c in feed.get_ohlcv.call_args_list],['M5','M15','H1'])
    def test_supported_numeric_strings_decimal_and_numpy_retained(self):
        for value in ('68',Decimal('68'),Fraction(68),np.float32(68)):
            with self.subTest(value=value):self.runner_accepts(timeframes=('H1',),min_confidence=value,initial_balance='10000',risk_pct=Decimal('1'))
    def test_direct_supported_confidence_types_retained(self):
        for value in (0.,-0.,5e-324,'68',Decimal('68'),Fraction(68),np.float32(68)):
            with self.subTest(value=value),patch.object(bt,'scan_all',return_value=[],create=True),redirect_stdout(io.StringIO()):
                self.assertEqual(bt.Backtester(50,5).run(frame(periods=80),'H1',value),[])
    def test_valid_false_valued_list_retained(self):
        feed=self.runner_accepts(timeframes=FalsyList(['H1']));self.assertEqual([c.args[0] for c in feed.get_ohlcv.call_args_list],['H1'])
    def test_timeframes_snapshot_before_connect_mutation(self):
        tfs=['M5','H1'];feed=Mock();feed.connect.side_effect=lambda:(tfs.clear() or True);feed.get_ohlcv.return_value=None
        with patch.object(bt,'MT5_AVAILABLE',True),patch.object(bt,'MT5Feed',return_value=feed,create=True),redirect_stdout(io.StringIO()):bt.run_backtest(timeframes=tfs)
        self.assertEqual([c.args[0] for c in feed.get_ohlcv.call_args_list],['M5','H1']);feed.disconnect.assert_called_once()
    def test_timeframes_snapshot_before_iteration_mutation(self):
        tfs=['M5','H1'];feed=Mock();feed.connect.return_value=True
        def get(*args,**kwargs):
            if len(tfs)==2:tfs.append('H4')
            return None
        feed.get_ohlcv.side_effect=get
        with patch.object(bt,'MT5_AVAILABLE',True),patch.object(bt,'MT5Feed',return_value=feed,create=True),redirect_stdout(io.StringIO()):bt.run_backtest(timeframes=tfs)
        self.assertEqual([c.args[0] for c in feed.get_ohlcv.call_args_list],['M5','H1']);feed.disconnect.assert_called_once()
    def test_existing_invalid_domains_remain_rejected(self):
        for kw in ({'risk_pct':math.inf},{'risk_pct':11},{'initial_balance':0},{'min_confidence':101},{'min_confidence':'nan'},{'timeframes':['H1','H1']},{'bars':True},{'timeframes':['H2']}):
            with self.subTest(kw=kw):self.runner_rejects(**kw)
