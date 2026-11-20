"""Comparable cohorts and point-in-time bounds for optional OI history."""
import json
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
import public_data as public
from public_data import PublicDataHub,Provider,FeedState
NOW=datetime(2026,10,8,12,tzinfo=timezone.utc)
TARGET=NOW-timedelta(hours=24)

class PublicHistoryCohortTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.hub=PublicDataHub(providers=[Provider(n,lambda t:{}) for n in ('binance','bybit','okx','hyperliquid')],cache_path=self.root/'cache',history_path=self.root/'history')
    def row(self,components=None,when=TARGET,**changes):
        components={'binance':100.} if components is None else components
        row={'time_utc':when.isoformat(),'history_schema_version':2,'oi_components_usd':components,'open_interest_usd':sum(components.values())}
        row.update(changes);return row
    def write(self,*rows):
        self.hub.history_path.write_text(''.join(json.dumps(row,allow_nan=False)+'\n' for row in rows))
    def context(self,components=None):
        components={'binance':200.} if components is None else components
        for name,state in self.hub.states.items():
            if name in components:
                state.status='ONLINE';state.last_success_utc=NOW;state.data={'price':100.,'open_interest_usd':components[name],'funding_rate_8h':.001}
            else:state.status='OFFLINE';state.data={}
        with patch('public_data._now',return_value=NOW):return self.hub.bitcoin_context()
    def change(self,components=None):return self.context(components).oi_change_pct_24h
    def test_source_outage_is_not_fifty_percent_market_flush(self):
        self.write(self.row({'binance':100.,'bybit':100.}))
        context=self.context({'binance':100.})
        self.assertIsNone(context.oi_change_pct_24h);self.assertEqual(context.open_interest_usd,100.);self.assertEqual(context.funding_rate_8h,.001)
    def test_source_addition_is_not_one_hundred_percent_growth(self):
        self.write(self.row({'binance':100.}))
        self.assertIsNone(self.change({'binance':100.,'bybit':100.}))
    def test_same_count_different_sources_is_not_comparable(self):
        self.write(self.row({'bybit':100.}));self.assertIsNone(self.change({'binance':200.}))
    def test_legacy_aggregate_cannot_prove_cohort(self):
        self.write({'time_utc':TARGET.isoformat(),'open_interest_usd':100.});self.assertIsNone(self.change())
    def test_week_old_record_is_not_twenty_four_hour_change(self):
        self.write(self.row(when=NOW-timedelta(days=7)));self.assertIsNone(self.change())
    def test_lag_boundary_is_inclusive(self):
        self.write(self.row(when=TARGET-timedelta(minutes=10)));self.assertEqual(self.change(),100.)
    def test_one_microsecond_beyond_lag_limit_is_unavailable(self):
        self.write(self.row(when=TARGET-timedelta(minutes=10,microseconds=1)));self.assertIsNone(self.change())
    def test_after_target_record_is_never_used(self):
        self.write(self.row(when=TARGET+timedelta(microseconds=1)));self.assertIsNone(self.change())
    def test_exact_target_same_cohort_change_preserved(self):
        self.write(self.row());self.assertEqual(self.change(),100.)
    def test_genuine_same_cohort_zero_change_is_available(self):
        self.write(self.row());self.assertEqual(self.change({'binance':100.}),0.)
    def test_genuine_same_cohort_negative_change_is_available(self):
        self.write(self.row());self.assertEqual(self.change({'binance':50.}),-50.)
    def test_duplicate_conflicting_total_is_order_independent_unavailable(self):
        rows=[self.row(),self.row({'binance':150.})]
        for ordered in [rows,rows[::-1]]:
            with self.subTest(order=ordered):self.write(*ordered);self.assertIsNone(self.change())
    def test_duplicate_equal_total_conflicting_components_rejects(self):
        self.write(self.row({'binance':100.,'bybit':200.}),self.row({'binance':200.,'bybit':100.}))
        self.assertIsNone(self.change({'binance':150.,'bybit':150.}))
    def test_duplicate_equivalent_utc_instant_is_allowed(self):
        when=TARGET.astimezone(timezone(timedelta(hours=5)))
        self.write(self.row(),self.row(when=when));self.assertEqual(self.change(),100.)
    def test_latest_eligible_record_not_file_order_wins(self):
        rows=[self.row({'binance':50.},when=TARGET-timedelta(minutes=5)),self.row()]
        for ordered in [rows,rows[::-1]]:
            with self.subTest(order=ordered):self.write(*ordered);self.assertEqual(self.change(),100.)
    def test_latest_mismatched_cohort_does_not_backfill_older(self):
        self.write(self.row(when=TARGET-timedelta(minutes=5)),self.row({'bybit':100.}));self.assertIsNone(self.change())
    def test_latest_invalid_total_does_not_backfill_older(self):
        self.write(self.row(when=TARGET-timedelta(minutes=5)),self.row(open_interest_usd=200.));self.assertIsNone(self.change())
    def test_total_must_reconcile_with_components(self):
        self.write(self.row(open_interest_usd=999.));self.assertIsNone(self.change())
    def test_boolean_schema_is_not_valid_history_version(self):
        self.write(self.row(history_schema_version=True));self.assertIsNone(self.change())
    def test_bad_components_do_not_become_evidence(self):
        for raw in [{},{'binance':True},{'binance':-1},{'binance':'1e-999'},{'unknown':100},[],None]:
            with self.subTest(raw=raw):self.write(self.row(oi_components_usd=raw));self.assertIsNone(self.change())
    def test_naive_history_is_not_assumed_utc(self):
        self.write(self.row(time_utc=TARGET.replace(tzinfo=None).isoformat()));self.assertIsNone(self.change())
    def test_malformed_json_does_not_publish_change(self):
        self.hub.history_path.write_text('{"time_utc":');self.assertIsNone(self.change())
    def test_missing_history_keeps_current_context_available(self):
        context=self.context();self.assertIsNone(context.oi_change_pct_24h);self.assertEqual(context.open_interest_usd,200.)
    def test_history_writer_includes_component_provenance(self):
        self.context({'binance':100.,'bybit':200.})
        with patch('public_data._now',return_value=NOW):self.hub._write_history_if_due()
        row=json.loads(self.hub.history_path.read_text())
        self.assertEqual(row['history_schema_version'],2);self.assertEqual(row['oi_components_usd'],{'binance':100.,'bybit':200.});self.assertEqual(row['open_interest_usd'],300.)
    def test_history_publication_uses_one_consistent_snapshot(self):
        self.context({'binance':100.,'bybit':200.})
        with patch('public_data._now',return_value=NOW):snapshot=self.hub.snapshot()
        with patch('public_data._now',return_value=NOW),patch.object(self.hub,'snapshot',return_value=snapshot) as fetch:self.hub._write_history_if_due()
        fetch.assert_called_once();row=json.loads(self.hub.history_path.read_text());self.assertEqual(row['open_interest_usd'],300.)
    def test_context_time_comes_from_evaluated_snapshot(self):
        self.context()
        with patch('public_data._now',return_value=NOW):snapshot=self.hub.snapshot()
        with patch.object(self.hub,'snapshot',return_value=snapshot),patch('public_data._now',return_value=NOW+timedelta(seconds=10)):context=self.hub.bitcoin_context()
        self.assertEqual(context.time_utc,NOW)
    def test_legacy_file_bytes_are_not_migrated_or_rewritten(self):
        self.write({'time_utc':TARGET.isoformat(),'open_interest_usd':100.});before=self.hub.history_path.read_bytes()
        self.context();self.assertEqual(self.hub.history_path.read_bytes(),before)
    def test_non_oi_provider_does_not_change_cohort(self):
        self.write(self.row());self.hub.states['coinbase']=FeedState('coinbase','ONLINE',last_success_utc=NOW,data={'price':100.,'funding_rate_8h':.001})
        self.assertEqual(self.change(),100.)

if __name__=='__main__':unittest.main()
