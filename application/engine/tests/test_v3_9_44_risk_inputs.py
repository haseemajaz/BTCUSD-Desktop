"""Advisory-only planner input and diagnostic precision regressions."""
import json,math,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from risk_manager import RiskConfig,RiskManager

class RiskInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'risk.json';self.rm=RiskManager(state_path=self.path)
        self.p=NS(signal='BUY',_grade='A',entry=100.,stop_loss=99.,take_profit=103.,rr=3.)
        self.spec=dict(trade_tick_size=1.,trade_tick_value=1.,trade_tick_value_loss=1.,volume_min=.01,volume_max=100.,volume_step=.01)
    def build(self,**kw):
        args=dict(symbol='BTCUSD',equity=10000.,spread=0.,symbol_spec=self.spec);args.update(kw);return self.rm.build_plan(self.p,**args)
    def test_nonpositive_stop_is_not_an_approved_buy_plan(self):
        self.p.stop_loss=0.;self.p.take_profit=400.;self.assertFalse(self.build().approved)
    def test_negative_target_is_not_an_approved_sell_plan(self):
        self.p.signal='SELL';self.p.stop_loss=101.;self.p.take_profit=-100.;self.assertFalse(self.build().approved)
    def test_numeric_strings_are_not_signal_prices(self):
        for k in ['entry','stop_loss','take_profit']:
            old=getattr(self.p,k);setattr(self.p,k,str(old))
            with self.subTest(k=k):self.assertFalse(self.build().approved)
            setattr(self.p,k,old)
    def test_numeric_strings_are_not_account_equity_or_spread(self):
        for kw in [dict(equity='10000'),dict(spread='0')]:
            with self.subTest(kw=kw):self.assertFalse(self.build(**kw).approved)
    def test_supplied_rr_requires_positive_real_numeric_value(self):
        for x in [True,'3',0.,-1.]:
            with self.subTest(rr=x):self.p.rr=x;self.assertFalse(self.build().approved)
    def test_unused_native_tick_value_cannot_hide_nonfinite_data(self):
        for x in [float('nan'),float('inf'),-1.,'1']:
            with self.subTest(value=x):self.spec['trade_tick_value']=x;self.assertFalse(self.build().approved)
    def test_string_broker_fields_are_not_coerced(self):
        for k in self.spec:
            old=self.spec[k];self.spec[k]=str(old)
            with self.subTest(k=k):self.assertFalse(self.build().approved)
            self.spec[k]=old
    def test_symbol_identity_is_required_for_approval(self):
        for x in [None,True,{},'', '   ']:
            with self.subTest(symbol=x):self.assertFalse(self.build(symbol=x).approved)
    def test_nonstring_grade_is_not_coerced_to_valid_text(self):
        class Grade:
            def __str__(self):return 'A'
        self.p._grade=Grade();self.assertFalse(self.build().approved)
    def test_falsey_invalid_config_does_not_silently_use_defaults(self):
        for x in [False,0,{},[]]:
            with self.subTest(config=x),self.assertRaises(ValueError):RiskManager(x,self.path)
    def test_tiny_approved_stop_distance_does_not_round_to_zero(self):
        self.p.entry=100000.;self.p.stop_loss=math.nextafter(self.p.entry,0.);d=self.p.entry-self.p.stop_loss;self.p.take_profit=self.p.entry+3*d
        self.spec.update(trade_tick_size=1e-12,trade_tick_value=.01,trade_tick_value_loss=.01)
        plan=self.build();self.assertTrue(plan.approved);self.assertGreater(plan.stop_distance,0.);self.assertEqual(plan.stop_distance,d)
    def test_positive_spread_diagnostic_is_not_rounded_to_zero(self):
        plan=self.build(spread=1e-12);self.assertTrue(plan.approved);self.assertGreater(plan.spread_bps,0.);self.assertEqual(plan.spread_bps,1e-12/100*10000)
    def test_approved_rr_diagnostics_match_unrounded_geometry(self):
        plan=self.build(spread=.01);self.assertTrue(plan.approved);self.assertEqual(plan.cost_adjusted_rr,plan.rr);self.assertEqual(plan.raw_rr,3.)
    def test_valid_plan_remains_advisory_and_inside_budget(self):
        plan=self.build();self.assertTrue(plan.approved);self.assertLessEqual(plan.risk_amount,50.);self.assertIn('manual',plan.reason);json.dumps(plan.to_dict(),allow_nan=False)
    def test_absent_loss_value_uses_valid_primary_value(self):
        del self.spec['trade_tick_value_loss'];self.assertTrue(self.build().approved)
    def test_zero_loss_value_uses_valid_primary_value(self):
        self.spec['trade_tick_value_loss']=0.;self.assertTrue(self.build().approved)
    def test_loss_value_can_be_used_without_primary_field(self):
        del self.spec['trade_tick_value'];self.assertTrue(self.build().approved)
    def test_positive_loss_value_is_used_in_sizing(self):
        self.spec['trade_tick_value_loss']=2.;plan=self.build();self.assertTrue(plan.approved);self.assertEqual(plan.lots,25.)
    def test_valid_but_inaccurate_supplied_rr_is_not_used_as_geometry(self):
        self.p.rr=99.;plan=self.build();self.assertTrue(plan.approved);self.assertEqual(plan.raw_rr,3.)
    def test_missing_rr_is_recomputed_from_geometry(self):
        del self.p.rr;plan=self.build();self.assertTrue(plan.approved);self.assertEqual(plan.raw_rr,3.)
    def test_fractional_stop_atr_keeps_calculation_precision(self):
        self.p.setup_atr=3.;plan=self.build();self.assertTrue(plan.approved);self.assertEqual(plan.stop_atr,1/3)
    def test_permissive_positive_rr_diagnostic_cannot_round_to_zero(self):
        self.rm=RiskManager(RiskConfig(min_rr=1e-9,min_cost_adjusted_rr=1e-9),self.path);self.p.take_profit=100.+1e-8
        plan=self.build();self.assertTrue(plan.approved);self.assertGreater(plan.raw_rr,0.);self.assertGreater(plan.cost_adjusted_rr,0.)
    def test_invalid_price_types_do_not_create_daily_anchor(self):
        self.p.entry='100';self.assertFalse(self.build().approved);self.assertFalse(self.path.exists())
    def test_invalid_equity_type_does_not_create_daily_anchor(self):
        self.assertFalse(self.build(equity='10000').approved);self.assertFalse(self.path.exists())
    def test_invalid_symbol_rejection_is_strict_json(self):
        plan=self.build(symbol=object());self.assertFalse(plan.approved);json.dumps(plan.to_dict(),allow_nan=False);self.assertEqual(plan.symbol,'')
    def test_invalid_side_is_not_coerced_into_buy(self):
        class Side:
            def __str__(self):return 'BUY'
        self.p.signal=Side();self.assertFalse(self.build().approved)
    def test_none_or_nonfinite_broker_values_are_not_fallbacks(self):
        for key in ['trade_tick_value','trade_tick_value_loss']:
            for x in [None,float('nan'),float('inf'),True]:
                old=self.spec[key];self.spec[key]=x
                with self.subTest(key=key,value=x):self.assertFalse(self.build().approved)
                self.spec[key]=old
    def test_daily_loss_anchor_and_persistence_remain_enforced(self):
        self.assertTrue(self.build().approved);previous=self.path.read_bytes();plan=self.build(equity=9700.);self.assertFalse(plan.approved);self.assertIn('Daily equity loss',plan.reason);self.assertEqual(self.path.read_bytes(),previous)
