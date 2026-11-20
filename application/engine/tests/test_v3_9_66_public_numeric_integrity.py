"""Optional public-feed conversion and derived-product integrity."""
import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
import public_data as public

NOW=datetime(2026,10,8,tzinfo=timezone.utc)
class FloatOnly:
    def __float__(self): return .001

class PublicNumericIntegrityTests(unittest.TestCase):
    def test_nonzero_text_underflow_is_unavailable(self):
        for value in ['1e-999','-1e-999',' 1e-400 ']:
            with self.subTest(value=value): self.assertIsNone(public._num(value))
    def test_decimal_underflow_is_unavailable(self): self.assertIsNone(public._num(Decimal('1e-999')))
    def test_fraction_underflow_is_unavailable(self): self.assertIsNone(public._num(Fraction(1,10**400)))
    def test_opaque_float_object_is_not_evidence(self): self.assertIsNone(public._num(FloatOnly()))
    def test_bytes_are_not_json_numeric_evidence(self): self.assertIsNone(public._num(b'0.001'))
    def test_actual_zero_remains_available(self):
        for value in [0,0.,-0.,'0','-0e-999',Decimal('0'),Fraction(0)]:
            with self.subTest(value=repr(value)):self.assertEqual(public._num(value),0.)
    def test_representable_subnormal_not_blanket_rejected(self):
        for value in [5e-324,'5e-324',Decimal('5e-324')]:
            with self.subTest(value=repr(value)):self.assertEqual(public._num(value),5e-324)
    def test_normal_scalar_types_remain_supported(self):
        for value in [.001,' .001 ',Decimal('.001'),Fraction(1,1000)]:
            with self.subTest(value=repr(value)):self.assertEqual(public._num(value),.001)
    def test_boolean_nonfinite_and_oversize_remain_unavailable(self):
        for value in [True,False,None,math.nan,math.inf,'NaN','Infinity',10**400,{},[]]:
            with self.subTest(value=str(value)[:20]): self.assertIsNone(public._num(value))
    def hub(self,providers):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        return public.PublicDataHub(providers=providers,cache_path=Path(tmp.name)/'cache',history_path=Path(tmp.name)/'history')
    def test_underflow_does_not_bias_snapshot_funding_median(self):
        h=self.hub([public.Provider('bad',lambda t:{'price':100,'funding_rate_8h':'1e-999'}),public.Provider('good',lambda t:{'price':100,'funding_rate_8h':.001})])
        with patch('public_data._now',return_value=NOW):
            result=h.refresh_once();context=h.bitcoin_context()
        self.assertEqual(result['online'],2)
        self.assertEqual(result['median_funding_rate_8h'],.001)
        self.assertEqual(context.funding_rate_8h,.001)
        self.assertIsNone(result['feeds']['bad']['data']['funding_rate_8h'])
        json.dumps(result,allow_nan=False)
    def test_only_underflow_funding_produces_no_context(self):
        h=self.hub([public.Provider('bad',lambda t:{'price':100,'funding_rate_8h':'-1e-999'})])
        with patch('public_data._now',return_value=NOW):
            result=h.refresh_once();context=h.bitcoin_context()
        self.assertEqual(result['online'],1);self.assertIsNone(result['median_funding_rate_8h']);self.assertIsNone(context)
    def test_genuine_zero_funding_is_not_missing(self):
        h=self.hub([public.Provider('good',lambda t:{'price':100,'funding_rate_8h':'0'})])
        with patch('public_data._now',return_value=NOW):
            result=h.refresh_once();context=h.bitcoin_context()
        self.assertEqual(result['median_funding_rate_8h'],0.);self.assertEqual(context.funding_rate_8h,0.)
    def test_optional_numeric_fields_are_normalized_without_mutation(self):
        raw={'price':100,'nested':{'label':'retained'},'funding_rate_8h':'1e-999','open_interest_usd':'1e-999','volume_24h_quote':'1e-999','iv':'1e-999','change_24h_pct':'-1e-999','taker_buy_sell_ratio':'1e-999','book_imbalance':'1e-999','mark':'1e-999','index':'1e-999','volume_24h_base':'1e-999'}
        result=public._validated_feed_data(raw)
        for key in raw:
            if key not in ('price','nested'):self.assertIsNone(result[key],key)
        self.assertEqual(raw['funding_rate_8h'],'1e-999');self.assertEqual(result['nested'],raw['nested'])
        result['nested']['label']='changed';self.assertEqual(raw['nested']['label'],'retained')
    def test_explicit_nonfinite_native_payload_still_rejects(self):
        with self.assertRaises(ValueError):public._validated_feed_data({'price':100,'funding_rate_8h':math.nan})
    def test_bad_core_quote_still_rejects(self):
        for payload in [{'price':'1e-999'},{'price':100,'bid':'1e-999'},{'price':100,'bid':101,'ask':99}]:
            with self.subTest(payload=payload),self.assertRaises(ValueError):public._validated_feed_data(payload)
    def binance(self,bid='100',ask='102',oi='2',mark='101'):
        def required(url,*args):
            if 'bookTicker' in url:return {'bidPrice':bid,'askPrice':ask}
            if 'premiumIndex' in url:return {'markPrice':mark,'indexPrice':mark,'lastFundingRate':'0.001'}
            return {'openInterest':oi}
        with patch('public_data._get_json',side_effect=required),patch('public_data._optional_json',return_value=None):return public._binance(1)
    def test_binance_finite_extreme_midpoint_is_retained(self):
        data=self.binance('1e308','1e308',oi='0',mark='1e308')
        self.assertEqual(data['price'],1e308);public._validated_feed_data(data)
    def test_binance_unusable_quote_has_typed_error(self):
        with self.assertRaises(ValueError):self.binance(bid='1e-999')
    def test_binance_overflowed_optional_notional_is_unavailable(self):
        data=self.binance(oi='1e308',mark='1e308');self.assertIsNone(data['open_interest_usd']);public._validated_feed_data(data)
    def test_binance_underflowed_optional_notional_is_unavailable(self):
        data=self.binance(oi='1e-308',mark='1e-308');self.assertIsNone(data['open_interest_usd'])
    def test_binance_normal_quote_and_notional_preserved(self):
        data=self.binance();self.assertEqual(data['price'],101.);self.assertEqual(data['open_interest_usd'],202.)
    def test_binance_zero_interest_existing_unavailable_semantics(self):self.assertIsNone(self.binance(oi='0')['open_interest_usd'])
    def bybit(self,oi,mark):
        raw={'result':{'list':[{'lastPrice':'100','bid1Price':'99','ask1Price':'101','markPrice':mark,'indexPrice':'100','openInterest':oi,'fundingRate':'.001'}]}}
        with patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):return public._bybit(1)
    def test_bybit_fallback_notional_overflow_is_unavailable(self):
        data=self.bybit('1e308','1e308');self.assertIsNone(data['open_interest_usd']);public._validated_feed_data(data)
    def test_bybit_fallback_notional_underflow_is_unavailable(self):self.assertIsNone(self.bybit('1e-308','1e-308')['open_interest_usd'])
    def test_bybit_normal_fallback_notional_preserved(self):self.assertEqual(self.bybit('2','100')['open_interest_usd'],200.)
    def hyper(self,oi,mark):
        raw=[{'universe':[{'name':'BTC'}]},[{'markPx':mark,'oraclePx':mark,'openInterest':oi,'funding':'.001'}]]
        with patch('public_data._get_json',return_value=raw):return public._hyperliquid(1)
    def test_hyperliquid_optional_notional_overflow_is_unavailable(self):
        data=self.hyper('1e308','1e308');self.assertIsNone(data['open_interest_usd']);public._validated_feed_data(data)
    def test_hyperliquid_optional_notional_underflow_is_unavailable(self):self.assertIsNone(self.hyper('1e-308','1e-308')['open_interest_usd'])
    def test_hyperliquid_normal_notional_preserved(self):self.assertEqual(self.hyper('2','100')['open_interest_usd'],200.)
    def test_cache_roundtrip_keeps_normalized_unknown_without_backfill(self):
        h=self.hub([public.Provider('a',lambda t:{'price':100,'funding_rate_8h':'1e-999'})])
        with patch('public_data._now',return_value=NOW):h.refresh_once()
        cache=json.loads(h.cache_path.read_text());self.assertIsNone(cache['feeds']['a']['data']['funding_rate_8h'])
        reloaded=public.PublicDataHub(providers=h.providers,cache_path=h.cache_path,history_path=h.history_path)
        with patch('public_data._now',return_value=NOW):snapshot=reloaded.snapshot()
        self.assertEqual(snapshot['online'],0);self.assertEqual(snapshot['feeds']['a']['status'],'STALE');self.assertIsNone(snapshot['feeds']['a']['data']['funding_rate_8h'])

    def test_bybit_scaled_optional_change_overflow_does_not_disable_quote(self):
        raw={'result':{'list':[{'lastPrice':'100','price24hPcnt':'1e308','fundingRate':'.001'}]}}
        with patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):data=public._bybit(1)
        self.assertIsNone(data['change_24h_pct']);public._validated_feed_data(data)
    def test_bybit_normal_scaled_change_preserves_sign_and_zero(self):
        for value,expected in [('.01',1.),('-.01',-1.),('0',0.)]:
            raw={'result':{'list':[{'lastPrice':'100','price24hPcnt':value}]}}
            with self.subTest(value=value),patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):self.assertEqual(public._bybit(1)['change_24h_pct'],expected)
    def test_kraken_unrepresentable_optional_change_does_not_disable_quote(self):
        raw={'result':{'BTC':{'o':'1e-308','c':['100'],'b':['99'],'a':['101']}}}
        with patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):data=public._kraken(1)
        self.assertIsNone(data['change_24h_pct']);public._validated_feed_data(data)
    def test_okx_unrepresentable_optional_change_does_not_disable_quote(self):
        def fetch(url,*args):
            if '/ticker?' in url:return {'data':[{'last':'100','open24h':'1e-308'}]}
            return {'data':[{}]}
        with patch('public_data._get_json',side_effect=fetch),patch('public_data._optional_json',return_value=None):data=public._okx(1)
        self.assertIsNone(data['change_24h_pct']);public._validated_feed_data(data)
    def test_hyperliquid_unrepresentable_optional_change_does_not_disable_quote(self):
        raw=[{'universe':[{'name':'BTC'}]},[{'markPx':'100','prevDayPx':'1e-308'}]]
        with patch('public_data._get_json',return_value=raw):data=public._hyperliquid(1)
        self.assertIsNone(data['change_24h_pct']);public._validated_feed_data(data)
    def test_kraken_normal_optional_change_rounding_preserved(self):
        raw={'result':{'BTC':{'o':'100','c':['101.123456'],'b':['100'],'a':['102']}}}
        with patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):self.assertEqual(public._kraken(1)['change_24h_pct'],1.1235)
    def test_negative_reference_is_not_optional_price_evidence(self):
        raw={'result':{'BTC':{'o':'-100','c':['100'],'b':['99'],'a':['101']}}}
        with patch('public_data._get_json',return_value=raw),patch('public_data._optional_json',return_value=None):data=public._kraken(1)
        self.assertIsNone(data['change_24h_pct']);public._validated_feed_data(data)

if __name__=='__main__':unittest.main()
