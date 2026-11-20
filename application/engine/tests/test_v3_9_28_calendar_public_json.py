import json
import math
import tempfile
import unittest
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from unittest.mock import patch

from news_gate import NewsGate, NewsEvent
from runtime_utils import strict_json_loads, strict_json_read, atomic_json_write
from public_data import PublicDataHub, Provider, FeedState, _book_imbalance, _num

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)

class NoOffset(tzinfo):
    def utcoffset(self, dt): return None

class CalendarTests(unittest.TestCase):
    def event(self, **changes):
        d=dict(time_utc=NOW,currency='USD',impact='HIGH',title='CPI');d.update(changes)
        return NewsEvent(**d)
    def test_boolean_windows_rejected(self):
        for k in ('minutes_before','minutes_after'):
            with self.subTest(k=k), self.assertRaises(ValueError): NewsGate(**{k:True})
    def test_string_windows_rejected(self):
        with self.assertRaises(ValueError): NewsGate(minutes_before='30')
    def test_oversized_windows_typed_error(self):
        with self.assertRaises(ValueError): NewsGate(minutes_before=1e308)
    def test_none_filters_typed_error(self):
        with self.assertRaises(ValueError): NewsGate(currencies=None)
    def test_nontext_filters_rejected(self):
        with self.assertRaises(ValueError): NewsGate(currencies=[123])
    def test_filters_and_event_whitespace_normalized(self):
        gate=NewsGate([self.event(currency=' usd ',impact=' high ')],currencies=[' USD '],impacts=[' high '])
        self.assertTrue(gate.evaluate(NOW).blocked)
    def test_missing_event_metadata_rejected(self):
        for key in ('currency','impact','title'):
            with self.subTest(key=key), self.assertRaises(ValueError): NewsGate([self.event(**{key:None})])
    def test_blank_event_metadata_rejected(self):
        with self.assertRaises(ValueError): NewsGate([self.event(currency=' ')])
    def test_false_aware_event_rejected(self):
        with self.assertRaises(ValueError): NewsGate([self.event(time_utc=NOW.replace(tzinfo=NoOffset()))])
    def test_false_aware_evaluation_rejected(self):
        with self.assertRaises(ValueError): NewsGate().evaluate(NOW.replace(tzinfo=NoOffset()))
    def test_invalid_event_object_typed_error(self):
        with self.assertRaises(ValueError): NewsGate([object()])
    def csv_gate(self,text):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'news.csv';p.write_text(text,encoding='utf-8');return NewsGate.from_csv(p)
    def test_duplicate_csv_headers_rejected(self):
        with self.assertRaises(ValueError): self.csv_gate('time_utc,currency,impact,impact,title\n2026-01-01T00:00:00Z,USD,HIGH,LOW,CPI\n')
    def test_missing_csv_headers_rejected_even_empty(self):
        with self.assertRaises(ValueError): self.csv_gate('time_utc,currency,title\n')
    def test_long_csv_rows_rejected(self):
        with self.assertRaises(ValueError): self.csv_gate('time_utc,currency,impact,title\n2026-01-01T00:00:00Z,USD,HIGH,CPI,extra\n')
    def test_short_csv_rows_typed_error(self):
        with self.assertRaises(ValueError): self.csv_gate('time_utc,currency,impact,title\n2026-01-01T00:00:00Z,USD,HIGH\n')
    def test_bom_calendar_accepted(self):
        self.assertTrue(self.csv_gate('\ufefftime_utc,currency,impact,title\n2026-01-01T00:00:00Z,USD,HIGH,CPI\n').evaluate(NOW).blocked)
    def test_extreme_datetime_window_comparison(self):
        for when in (datetime.min.replace(tzinfo=timezone.utc), datetime.max.replace(tzinfo=timezone.utc)):
            with self.subTest(when=when):
                self.assertTrue(NewsGate([self.event(time_utc=when)]).evaluate(when).blocked)
    def test_zero_windows_block_only_exact_event(self):
        gate=NewsGate([self.event()],minutes_before=0,minutes_after=0)
        self.assertTrue(gate.evaluate(NOW).blocked)
        self.assertFalse(gate.evaluate(NOW.replace(second=1)).blocked)
    def test_csv_extra_named_column_preserved(self):
        self.assertTrue(self.csv_gate('time_utc,currency,impact,title,source\n2026-01-01T00:00:00Z,USD,HIGH,"CPI, report",manual\n').evaluate(NOW).blocked)
    def test_optional_missing_calendar_preserved(self):
        with tempfile.TemporaryDirectory() as td: self.assertFalse(NewsGate.from_csv(Path(td)/'missing').evaluate(NOW).blocked)
    def test_valid_empty_calendar(self):
        self.assertFalse(self.csv_gate('time_utc,currency,impact,title\n').evaluate(NOW).blocked)

class JsonTests(unittest.TestCase):
    def test_duplicate_top_level_rejected(self):
        with self.assertRaises(ValueError): strict_json_loads('{"approved":false,"approved":true}')
    def test_nested_duplicate_rejected(self):
        with self.assertRaises(ValueError): strict_json_loads('{"bins":[{"total":0,"total":100}]}')
    def test_escaped_equivalent_duplicate_rejected(self):
        with self.assertRaises(ValueError): strict_json_loads('{"a":1,"\\u0061":2}')
    def test_unique_nested_json_preserved(self):
        self.assertEqual(strict_json_loads('{"a":{"x":1},"b":{"x":2}}'),{'a':{'x':1},'b':{'x':2}})
    def test_duplicate_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'s';p.write_text('{"date":"old","date":"new"}')
            with self.assertRaises(ValueError): strict_json_read(p)

    def test_atomic_writer_rejects_serialized_key_collision(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'s';p.write_text('{"approved":false}')
            with self.assertRaises(ValueError): atomic_json_write(p,{1:'a','1':'b'})
            self.assertEqual(strict_json_read(p),{'approved':False})
    def test_atomic_writer_rejects_out_of_range_integer(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'s'
            with self.assertRaises(ValueError): atomic_json_write(p,{'x':10**400})
            self.assertFalse(p.exists())
    def test_atomic_writer_supports_array_and_numeric_key(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'s';atomic_json_write(p,[{1:'value'}])
            self.assertEqual(strict_json_read(p,require_object=False),[{'1':'value'}])

class PublicTests(unittest.TestCase):
    def hub(self, td, providers=()):
        return PublicDataHub(True,1,Path(td)/'cache',Path(td)/'history',providers=providers)
    def test_orderbook_overflow_is_bounded(self):
        v=_book_imbalance([[1e308,1e308]],[[1e308,5e307]])
        self.assertTrue(math.isfinite(v));self.assertAlmostEqual(v,1/3,places=6)
    def test_boolean_orderbook_depth_rejected(self):
        with self.assertRaises(ValueError): _book_imbalance([],[],True)
    def test_boolean_public_price_rejected(self):
        self.assertIsNone(_num(True))
    def test_oversized_integer_returns_unavailable(self):
        self.assertIsNone(_num(10**400))
    def test_provider_nonfinite_enrichment_is_offline(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('bad',lambda t:{'price':100,'funding_rate_8h':float('nan')})])
            h.refresh_once();self.assertEqual(h.snapshot()['online'],0)
    def test_provider_invalid_explicit_quote_is_offline(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('bad',lambda t:{'price':100,'bid':'nan','ask':101})])
            h.refresh_once();self.assertEqual(h.snapshot()['online'],0)
    def test_provider_payload_is_owned_snapshot(self):
        data={'price':100,'nested':{'x':1}}
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('good',lambda t:data)])
            h.refresh_once();data['nested']['x']=2
            self.assertEqual(h.snapshot()['feeds']['good']['data']['nested']['x'],1)
    def test_reference_even_median_no_overflow(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider(n,lambda t:{'price':1e308,'kind':'spot'}) for n in ('a','b')])
            h.refresh_once();self.assertTrue(math.isfinite(h.snapshot()['reference_price']))
    def test_derived_overflow_is_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('a',lambda t:{'price':1e-308,'mark':1e308,'index':1e-308})])
            h.refresh_once();s=h.snapshot(1e308)
            self.assertIsNone(s['broker_deviation_bps']);self.assertIsNone(s['median_perp_basis_bps'])
            json.dumps(s,allow_nan=False)
    def test_cache_nonobject_does_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/'cache').write_text('[]');self.hub(td)
    def test_history_naive_timestamp_not_assumed_utc(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td);h.history_path.write_text('{"time_utc":"2025-12-30T00:00:00","open_interest_usd":100}\n')
            with patch('public_data._now',return_value=NOW): self.assertIsNone(h._oi_change_24h(200))
    def test_public_snapshot_nested_fields_cannot_mutate_state(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('good',lambda t:{'price':100,'nested':{'x':1}})])
            h.refresh_once();h.snapshot()['feeds']['good']['data']['nested']['x']=9
            self.assertEqual(h.snapshot()['feeds']['good']['data']['nested']['x'],1)
    def test_cache_reload_stays_stale_until_poll(self):
        with tempfile.TemporaryDirectory() as td:
            providers=[Provider('good',lambda t:{'price':100})]
            h=self.hub(td,providers);h.refresh_once();reloaded=self.hub(td,providers)
            self.assertEqual(reloaded.snapshot()['online'],0)
            self.assertEqual(reloaded.snapshot()['feeds']['good']['status'],'STALE')
            self.assertEqual(reloaded.snapshot()['feeds']['good']['data']['price'],100)
    def test_cache_failure_is_nonblocking_and_preserves_old_file(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider('good',lambda t:{'price':100})]);h.refresh_once()
            old=h.cache_path.read_bytes()
            with patch('runtime_utils.os.replace',side_effect=OSError('disk failure')), self.assertLogs('public_data',level='WARNING'):
                h._persist_cache()
            self.assertEqual(h.cache_path.read_bytes(),old)
            self.assertEqual(h.snapshot()['online'],1)
            self.assertFalse(list(Path(td).glob('cache.*.tmp')))
    def test_bad_cache_is_not_partially_adopted(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/'cache').write_text(json.dumps({'feeds':{
                'a':{'last_success_utc':NOW.isoformat(),'data':{'price':100}},'b':{'data':[]}}}))
            h=self.hub(td,[Provider(n,lambda t:{'price':100}) for n in ('a','b')])
            self.assertEqual(h.states['a'].status,'WAITING');self.assertIsNone(h.states['a'].data)
    def test_open_interest_overflow_becomes_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td,[Provider(n,lambda t:{'price':100,'open_interest_usd':1e308,'funding_rate_8h':.001}) for n in ('binance','bybit')])
            h.refresh_once();ctx=h.bitcoin_context()
            self.assertIsNone(ctx.open_interest_usd);self.assertEqual(ctx.funding_rate_8h,.001)
    def test_legacy_aware_aggregate_requires_cohort_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td);h.history_path.write_text('{"time_utc":"2025-12-31T00:00:00+00:00","open_interest_usd":100}\n')
            with patch('public_data._now',return_value=NOW): self.assertIsNone(h._oi_change_24h(200))
    def test_normal_book_numeric_strings_preserved(self):
        self.assertAlmostEqual(_book_imbalance([['100','2']],[['100','1']]),1/3,places=6)
