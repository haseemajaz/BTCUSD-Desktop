"""Context construction boundary regressions; synthetic evidence only."""
import dataclasses
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import numpy as np
from bitcoin_native import BitcoinContext, BitcoinContextFeed, detect_bitcoin_native
from options_context import OptionsContext, OptionsContextFeed
from market_intelligence import build_intelligence
from test_bitcoin_native import frame

NOW = datetime(2026, 9, 29, tzinfo=timezone.utc)
BTC_METRICS = ('funding_rate_8h', 'open_interest_usd', 'oi_change_pct_24h',
               'perp_basis_bps', 'long_liquidations_usd_1h',
               'short_liquidations_usd_1h', 'etf_net_flow_usd_1d',
               'cme_gap_low', 'cme_gap_high')
OPT_METRICS = ('atm_iv_30d_pct', 'iv_rank_1y_pct', 'put_call_oi_ratio',
               'skew_25d_pct', 'front_expiry_oi_pct', 'max_pain')

class FloatWrapper:
    def __float__(self): return 1.0

class ContextObjectTests(unittest.TestCase):
    def _unavailable(self, value):
        for cls, names in ((BitcoinContext, BTC_METRICS), (OptionsContext, OPT_METRICS)):
            with self.subTest(cls=cls.__name__):
                ctx=cls(NOW, **dict.fromkeys(names, value))
                for name in names: self.assertIsNone(getattr(ctx, name), name)

    def test_infinite_metrics(self): self._unavailable(math.inf)
    def test_negative_infinite_metrics(self): self._unavailable(-math.inf)
    def test_nan_metrics(self): self._unavailable(math.nan)
    def test_boolean_metrics(self): self._unavailable(True)
    def test_numpy_boolean_metrics(self): self._unavailable(np.bool_(True))
    def test_wrapped_metrics(self): self._unavailable(FloatWrapper())
    def test_underflow_text_metrics(self): self._unavailable('1e-400')
    def test_underflow_decimal_metrics(self): self._unavailable(Decimal('-1e-400'))
    def test_underflow_fraction_metrics(self): self._unavailable(Fraction(1,10**400))
    def test_malformed_text_metrics(self): self._unavailable('not-a-number')

    def test_naive_timestamps_reject(self):
        for cls in (BitcoinContext,OptionsContext):
            with self.subTest(cls=cls):
                with self.assertRaises(ValueError): cls(datetime(2026,1,1))

    def test_non_datetime_timestamps_reject(self):
        for cls in (BitcoinContext,OptionsContext):
            for value in (None,True,123,'2026-09-29T00:00:00Z'):
                with self.subTest(cls=cls,value=value):
                    with self.assertRaises(ValueError): cls(value)

    def test_source_objects_reject(self):
        for cls in (BitcoinContext,OptionsContext):
            for source in (None,[],{},True,1):
                with self.subTest(cls=cls,source=source):
                    with self.assertRaises(ValueError): cls(NOW,source=source)

    def test_utc_normalization(self):
        local=NOW.astimezone(timezone(timedelta(hours=5)))
        for cls in (BitcoinContext,OptionsContext):
            ctx=cls(local,source='analyst')
            self.assertIs(ctx.time_utc.tzinfo,timezone.utc)
            self.assertEqual(ctx.time_utc,NOW)

    def test_negative_notional_unavailable(self):
        ctx=BitcoinContext(NOW,open_interest_usd=-1,long_liquidations_usd_1h=-2,short_liquidations_usd_1h=-3)
        for name in ('open_interest_usd','long_liquidations_usd_1h','short_liquidations_usd_1h'):
            self.assertIsNone(getattr(ctx,name))

    def test_invalid_gap_pair_unavailable(self):
        for low,high in ((2,1),(0,2),(-1,2),(1,None),(None,1),(1,math.inf)):
            with self.subTest(low=low,high=high):
                ctx=BitcoinContext(NOW,cme_gap_low=low,cme_gap_high=high)
                self.assertIsNone(ctx.cme_gap_low); self.assertIsNone(ctx.cme_gap_high)

    def test_options_range_constraints(self):
        for value in (-1,101):
            ctx=OptionsContext(NOW,iv_rank_1y_pct=value,front_expiry_oi_pct=value)
            self.assertIsNone(ctx.iv_rank_1y_pct);self.assertIsNone(ctx.front_expiry_oi_pct)
        ctx=OptionsContext(NOW,atm_iv_30d_pct=-1,put_call_oi_ratio=-1,max_pain=0)
        self.assertIsNone(ctx.atm_iv_30d_pct);self.assertIsNone(ctx.put_call_oi_ratio);self.assertIsNone(ctx.max_pain)

    def test_valid_options_endpoints(self):
        for endpoint in (0,100):
            ctx=OptionsContext(NOW,iv_rank_1y_pct=endpoint,front_expiry_oi_pct=endpoint,atm_iv_30d_pct=0,put_call_oi_ratio=0,max_pain=1)
            self.assertEqual(ctx.iv_rank_1y_pct,endpoint);self.assertEqual(ctx.front_expiry_oi_pct,endpoint)
            self.assertEqual(ctx.atm_iv_30d_pct,0);self.assertEqual(ctx.put_call_oi_ratio,0);self.assertEqual(ctx.max_pain,1)

    def test_signed_metric_compatibility(self):
        ctx=BitcoinContext(NOW,funding_rate_8h=-0.001,oi_change_pct_24h=-8,perp_basis_bps=-12,etf_net_flow_usd_1d=-3e8)
        self.assertEqual(ctx.funding_rate_8h,-0.001);self.assertEqual(ctx.oi_change_pct_24h,-8)
        self.assertEqual(ctx.perp_basis_bps,-12);self.assertEqual(ctx.etf_net_flow_usd_1d,-3e8)
        self.assertEqual(OptionsContext(NOW,skew_25d_pct=-8).skew_25d_pct,-8)

    def test_valid_numeric_scalar_serialization(self):
        for value in (Decimal('1.5'),Fraction(3,2),np.float64(1.5),np.int64(2),'1.5'):
            for cls,name in ((BitcoinContext,'funding_rate_8h'),(OptionsContext,'skew_25d_pct')):
                with self.subTest(value=value,cls=cls):
                    ctx=cls(NOW,**{name:value});self.assertIsInstance(getattr(ctx,name),float)
                    self.assertEqual(json.loads(json.dumps(ctx.to_dict(), allow_nan=False))[name],float(value))

    def test_zero_and_subnormal_compatibility(self):
        for value in (-0.0,0.0,5e-324):
            ctx=BitcoinContext(NOW,funding_rate_8h=value)
            self.assertEqual(ctx.funding_rate_8h,value)
            self.assertEqual(math.copysign(1,ctx.funding_rate_8h),math.copysign(1,value))

    def test_replacement_revalidates(self):
        ctx=dataclasses.replace(BitcoinContext(NOW,funding_rate_8h=.001),funding_rate_8h=math.inf)
        self.assertIsNone(ctx.funding_rate_8h)
        with self.assertRaises(ValueError): dataclasses.replace(ctx,time_utc=datetime(2026,1,1))

    def test_frozen_contract_retained(self):
        for cls in (BitcoinContext,OptionsContext):
            with self.assertRaises(dataclasses.FrozenInstanceError): cls(NOW).source='changed'

    def test_invalid_funding_cannot_trigger_crowding(self):
        for value in (True,math.inf):
            ctx=BitcoinContext(NOW,funding_rate_8h=value,oi_change_pct_24h=8)
            names={p.name for p in detect_bitcoin_native(frame(300),'M15',ctx)}
            self.assertNotIn('BTC Crowded-Long Derivatives Reversal',names)

    def test_invalid_gap_cannot_trigger_magnet(self):
        ctx=BitcoinContext(NOW,cme_gap_low=100010,cme_gap_high=math.inf)
        self.assertFalse(any('Gap Magnet' in p.name for p in detect_bitcoin_native(frame(),'M15',ctx)))

    def test_invalid_options_match_unknown_scoring(self):
        def score(ctx):
            x=build_intelligence(tick={'bid':100000},df_map={'M15':frame()},filtered={},public_snapshot={'feeds':{}},options_context=ctx)
            return x.options_score,x.options_regime,x.risk_state
        self.assertEqual(score(OptionsContext(NOW,put_call_oi_ratio=-5,iv_rank_1y_pct=999,front_expiry_oi_pct=999)),score(OptionsContext(NOW)))

    def test_bitcoin_feed_constructor_parity(self):
        values=dict(funding_rate_8h='.0008',open_interest_usd='-1',oi_change_pct_24h='8',cme_gap_low='101',cme_gap_high='100')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'ctx.csv';p.write_text(','.join(['time_utc',*values])+'\n'+','.join([NOW.isoformat(),*values.values()])+'\n')
            self.assertEqual(BitcoinContextFeed(p).latest(NOW),BitcoinContext(NOW,**values))

    def test_options_feed_constructor_parity(self):
        values=dict(atm_iv_30d_pct='-1',iv_rank_1y_pct='101',put_call_oi_ratio='1.5',skew_25d_pct='-8',front_expiry_oi_pct='0',max_pain='100000')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'ctx.csv';p.write_text(','.join(['time_utc',*values])+'\n'+','.join([NOW.isoformat(),*values.values()])+'\n')
            self.assertEqual(OptionsContextFeed(p).latest(NOW),OptionsContext(NOW,**values))

    def test_valid_crowding_signal_preserved(self):
        ctx=BitcoinContext(NOW,funding_rate_8h=.0008,oi_change_pct_24h=8,perp_basis_bps=45)
        self.assertTrue(any(p.name=='BTC Crowded-Long Derivatives Reversal' for p in detect_bitcoin_native(frame(300),'M15',ctx)))

if __name__=='__main__': unittest.main()
