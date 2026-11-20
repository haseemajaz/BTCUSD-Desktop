"""CSV framing and nonzero numeric preservation for optional context/news."""
import tempfile,unittest
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import numpy as np
from bitcoin_native import BitcoinContextFeed
from options_context import OptionsContextFeed
from context_csv import optional_number
from news_gate import NewsGate,NewsEvent
from runtime_utils import strict_json_loads,strict_json_read

NOW=datetime(2025,1,1,13,tzinfo=timezone.utc)
class ContextWireTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)/'input.csv'
    def context(self,text):self.path.write_text(text);return BitcoinContextFeed(self.path).latest(NOW)
    def calendar(self,text):self.path.write_text(text);return NewsGate.from_csv(self.path)
    def test_context_unterminated_quoted_source_rejects(self):
        with self.assertRaises(ValueError):self.context('time_utc,funding_rate_8h,source\n2025-01-01T12:00:00Z,0.1,"desk\n')
    def test_context_text_after_closing_quote_rejects(self):
        with self.assertRaises(ValueError):self.context('time_utc,funding_rate_8h,source\n2025-01-01T12:00:00Z,0.1,"desk"extra\n')
    def test_news_unterminated_quoted_title_rejects(self):
        with self.assertRaises(ValueError):self.calendar('time_utc,currency,impact,title\n2025-01-01T13:00:00Z,USD,HIGH,"CPI\n')
    def test_news_text_after_closing_quote_rejects(self):
        with self.assertRaises(ValueError):self.calendar('time_utc,currency,impact,title\n2025-01-01T13:00:00Z,USD,HIGH,"CPI"extra\n')
    def test_bad_quote_cannot_swallow_later_blocking_news(self):
        with self.assertRaises(ValueError):self.calendar('time_utc,currency,impact,title\n2024-12-30T13:00:00Z,USD,HIGH,"old event\n2025-01-01T13:00:00Z,USD,HIGH,CPI\n')
    def test_positive_before_window_cannot_round_to_zero(self):
        with self.assertRaises(ValueError):NewsGate(minutes_before=1e-20)
    def test_positive_after_window_cannot_round_to_zero(self):
        with self.assertRaises(ValueError):NewsGate(minutes_after=1e-20)
    def test_context_positive_nonzero_text_cannot_be_zero(self):self.assertIsNone(optional_number('1e-400'))
    def test_context_negative_nonzero_text_cannot_be_zero(self):self.assertIsNone(optional_number('-1e-400'))
    def test_numpy_boolean_is_not_context_numeric_evidence(self):self.assertIsNone(optional_number(np.bool_(True)))
    def test_context_decimal_underflow_is_unknown(self):self.assertIsNone(optional_number(Decimal('1e-400')))
    def test_json_positive_nonzero_underflow_rejects(self):
        with self.assertRaises(ValueError):strict_json_loads('{"value":1e-400}')
    def test_json_negative_nonzero_underflow_rejects(self):
        with self.assertRaises(ValueError):strict_json_loads('{"nested":{"value":-1e-400}}')
    def test_json_file_underflow_rejects_without_rewriting(self):
        self.path.write_text('{"value":1e-400}');before=self.path.read_bytes()
        with self.assertRaises(ValueError):strict_json_read(self.path)
        self.assertEqual(self.path.read_bytes(),before)
    def test_float_coercion_wrapper_is_not_context_evidence(self):
        class Coercion:
            def __float__(self):return 1.
        self.assertIsNone(optional_number(Coercion()))
    def test_nonzero_fraction_underflow_is_unknown(self):self.assertIsNone(optional_number(Fraction(1,10**400)))
    def test_valid_multiline_context_annotation_supported(self):
        ctx=self.context('time_utc,funding_rate_8h,source\n2025-01-01T12:00:00Z,-0.0001,"desk, quote ""A""\nsecond line"\n')
        self.assertEqual(ctx.funding_rate_8h,-.0001);self.assertIn('second line',ctx.source)
    def test_valid_multiline_news_title_supported_and_blocks(self):
        gate=self.calendar('time_utc,currency,impact,title\n2025-01-01T13:00:00Z,USD,HIGH,"CPI, quote ""A""\nrelease"\n')
        self.assertTrue(gate.evaluate(NOW).blocked);self.assertIn('release',gate.events[0].title)
    def test_bom_and_extra_named_columns_remain_supported(self):
        ctx=self.context('\ufefftime_utc,funding_rate_8h,source,extra\n2025-01-01T12:00:00Z,0,desk,annotation\n')
        self.assertEqual(ctx.funding_rate_8h,0.)
        gate=self.calendar('\ufefftime_utc,currency,impact,title,extra\n2025-01-01T13:00:00Z,USD,HIGH,CPI,annotation\n');self.assertTrue(gate.evaluate(NOW).blocked)
    def test_optional_true_signed_zero_remains_numeric_zero(self):
        for x in ['0e-400','-0e-400',0.,-0.,Decimal('-0e-400')]:
            with self.subTest(x=x):self.assertEqual(optional_number(x),0.)
    def test_json_true_signed_zero_exponents_remain_valid(self):
        import math
        d=strict_json_loads('{"positive":0e-400,"negative":-0e-400}')
        self.assertEqual(d['positive'],0.);self.assertEqual(math.copysign(1,d['negative']),-1.)
    def test_context_supported_subnormal_remains_nonzero(self):
        self.assertGreater(optional_number('5e-324'),0.);self.assertLess(optional_number('-1e-320'),0.)
    def test_json_supported_subnormal_remains_nonzero(self):
        d=strict_json_loads('{"positive":5e-324,"negative":-1e-320}');self.assertGreater(d['positive'],0.);self.assertLess(d['negative'],0.)
    def test_real_decimal_and_fraction_scalars_remain_supported(self):
        for value,expected in [(np.float32(.5),.5),(np.int64(1),1.),(Decimal('.5'),.5),(Fraction(1,2),.5),('-0.25',-.25)]:
            with self.subTest(value=value):self.assertEqual(optional_number(value),expected)
    def test_missing_stale_and_header_only_context_remain_unavailable(self):
        for cls,metric in [(BitcoinContextFeed,'funding_rate_8h'),(OptionsContextFeed,'atm_iv_30d_pct')]:
            with self.subTest(cls=cls):
                self.assertIsNone(cls(self.path).latest(NOW))
                self.path.write_text('time_utc,'+metric+'\n');self.assertIsNone(cls(self.path).latest(NOW))
                self.path.write_text('time_utc,'+metric+'\n2024-12-28T12:00:00Z,1\n');self.assertIsNone(cls(self.path).latest(NOW))
                self.path.unlink()
    def test_future_rows_and_naive_timestamps_still_ignored(self):
        ctx=self.context('time_utc,funding_rate_8h\n2025-01-01T12:00:00Z,0.1\n2025-01-01T12:30:00,0.2\n2025-01-02T00:00:00Z,0.3\n')
        self.assertEqual(ctx.funding_rate_8h,.1)
    def test_underflowed_latest_metric_not_backfilled(self):
        for cls,metric in [(BitcoinContextFeed,'funding_rate_8h'),(OptionsContextFeed,'put_call_oi_ratio')]:
            with self.subTest(cls=cls):
                self.path.write_text('time_utc,'+metric+'\n2025-01-01T11:00:00Z,1\n2025-01-01T12:00:00Z,1e-400\n')
                self.assertIsNone(getattr(cls(self.path).latest(NOW),metric))
    def test_exact_zero_news_windows_remain_supported(self):
        gate=NewsGate([NewsEvent(NOW,'USD','HIGH','CPI')],minutes_before=0,minutes_after=0)
        self.assertTrue(gate.evaluate(NOW).blocked);self.assertFalse(gate.evaluate(NOW+timedelta(microseconds=1)).blocked)
    def test_representable_microsecond_news_window_supported(self):
        gate=NewsGate([NewsEvent(NOW,'USD','HIGH','CPI')],minutes_before=1/60000000,minutes_after=1/60000000)
        self.assertTrue(gate.evaluate(NOW-timedelta(microseconds=1)).blocked);self.assertTrue(gate.evaluate(NOW+timedelta(microseconds=1)).blocked)
    def test_rejected_csv_reads_never_rewrite_source(self):
        for loader,text in [(BitcoinContextFeed,'time_utc,funding_rate_8h,source\n2025-01-01T12:00:00Z,1,"bad\n'),(NewsGate,'time_utc,currency,impact,title\n2025-01-01T13:00:00Z,USD,HIGH,"bad\n')]:
            with self.subTest(loader=loader):
                self.path.write_text(text);before=self.path.read_bytes()
                with self.assertRaises(ValueError):
                    if loader is NewsGate:NewsGate.from_csv(self.path)
                    else:loader(self.path).latest(NOW)
                self.assertEqual(self.path.read_bytes(),before)
    def test_optional_missing_and_header_only_news_remain_empty(self):
        self.assertFalse(NewsGate.from_csv(self.path).evaluate(NOW).blocked)
        self.path.write_text('time_utc,currency,impact,title\n');self.assertFalse(NewsGate.from_csv(self.path).evaluate(NOW).blocked)
    def test_valid_audit_wire_roundtrip_keeps_subnormal_and_zero(self):
        from audit_log import AuditLogger
        log=AuditLogger(self.path);log.write('numeric_probe',{'tiny':5e-324,'zero':0.,'annotation':'1e-400'})
        self.assertTrue(log.verify_chain()['ok']);d=log.load_verified()[0]
        self.assertGreater(d['tiny'],0.);self.assertEqual(d['zero'],0.);self.assertEqual(d['annotation'],'1e-400')
