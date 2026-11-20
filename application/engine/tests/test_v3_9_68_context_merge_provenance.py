"""Only selected evidence may influence merged context identity/provenance."""
import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from bitcoin_native import BitcoinContext
from public_data import merge_context

NOW=datetime(2026,10,9,12,tzinfo=timezone.utc)
OLD=NOW-timedelta(hours=5)
FIELDS=('funding_rate_8h','open_interest_usd','oi_change_pct_24h','perp_basis_bps','long_liquidations_usd_1h','short_liquidations_usd_1h','etf_net_flow_usd_1d','cme_gap_low','cme_gap_high')

class ContextMergeProvenanceTests(unittest.TestCase):
    def complete(self,when=OLD,source='manual'):
        return BitcoinContext(when,.001,100.,2.,3.,4.,5.,6.,99.,101.,source=source)
    def test_unused_newer_public_record_cannot_refresh_manual_evidence(self):
        primary=self.complete();fallback=self.complete(NOW,'public')
        result=merge_context(primary,fallback)
        self.assertEqual(result.time_utc,OLD)
        self.assertEqual(result.source,'manual')
        for name in FIELDS:self.assertEqual(getattr(result,name),getattr(primary,name))
    def test_unused_empty_newer_record_cannot_refresh_old_evidence(self):
        primary=BitcoinContext(OLD,funding_rate_8h=.001,source='manual')
        result=merge_context(primary,BitcoinContext(NOW,source='empty-public'))
        self.assertEqual(result.time_utc,OLD);self.assertEqual(result.source,'manual')
    def test_empty_primary_source_is_not_credited_for_public_values(self):
        result=merge_context(BitcoinContext(OLD,source='empty-manual'),BitcoinContext(NOW,funding_rate_8h=.001,source='public'))
        self.assertEqual(result.source,'public');self.assertEqual(result.time_utc,NOW)
    def test_unused_newer_empty_primary_does_not_refresh_older_public(self):
        result=merge_context(BitcoinContext(NOW,source='empty-manual'),BitcoinContext(OLD,funding_rate_8h=.001,source='public'))
        self.assertEqual(result.source,'public');self.assertEqual(result.time_utc,OLD)
    def test_only_actual_primary_contributor_is_returned_by_identity(self):
        primary=self.complete();self.assertIs(merge_context(primary,self.complete(NOW,'public')),primary)
    def test_only_actual_fallback_contributor_is_returned_by_identity(self):
        fallback=self.complete();self.assertIs(merge_context(BitcoinContext(NOW),fallback),fallback)
    def test_two_empty_contexts_are_unavailable_not_refreshed_evidence(self):
        self.assertIsNone(merge_context(BitcoinContext(OLD,source='manual'),BitcoinContext(NOW,source='public')))
    def test_empty_primary_without_fallback_is_unavailable(self):self.assertIsNone(merge_context(BitcoinContext(NOW,source='manual'),None))
    def test_empty_fallback_without_primary_is_unavailable(self):self.assertIsNone(merge_context(None,BitcoinContext(NOW,source='public')))
    def test_two_missing_contexts_remain_none(self):self.assertIsNone(merge_context(None,None))
    def test_nonempty_primary_without_fallback_identity_preserved(self):
        primary=self.complete();self.assertIs(merge_context(primary,None),primary)
    def test_nonempty_fallback_without_primary_identity_preserved(self):
        fallback=self.complete();self.assertIs(merge_context(None,fallback),fallback)
    def test_genuine_primary_zero_is_not_replaced_or_retimestamped(self):
        primary=BitcoinContext(OLD,funding_rate_8h=0.,source='manual')
        result=merge_context(primary,BitcoinContext(NOW,funding_rate_8h=.001,source='public'))
        self.assertEqual(result.funding_rate_8h,0.);self.assertEqual(result.time_utc,OLD);self.assertEqual(result.source,'manual')
    def test_public_gap_does_not_contribute_when_manual_gap_selected(self):
        primary=BitcoinContext(OLD,cme_gap_low=99.,cme_gap_high=101.,source='manual')
        result=merge_context(primary,BitcoinContext(NOW,cme_gap_low=95.,cme_gap_high=105.,source='public'))
        self.assertEqual((result.cme_gap_low,result.cme_gap_high),(99.,101.));self.assertEqual(result.time_utc,OLD);self.assertEqual(result.source,'manual')
    def test_missing_primary_metric_is_still_filled_by_public(self):
        result=merge_context(BitcoinContext(OLD,funding_rate_8h=.001,source='manual'),BitcoinContext(NOW,open_interest_usd=200.,source='public'))
        self.assertEqual(result.funding_rate_8h,.001);self.assertEqual(result.open_interest_usd,200.);self.assertEqual(result.source,'manual;public')
        self.assertEqual(result.time_utc,NOW)
    def test_mixed_availability_time_is_latest_selected_input_not_oldest(self):
        result=merge_context(BitcoinContext(NOW,funding_rate_8h=.001,source='manual'),BitcoinContext(OLD,open_interest_usd=200.,source='public'))
        self.assertEqual(result.time_utc,NOW)
    def test_duplicate_source_labels_not_double_credited(self):
        result=merge_context(BitcoinContext(OLD,funding_rate_8h=.001,source='same'),BitcoinContext(NOW,open_interest_usd=200.,source='same'))
        self.assertEqual(result.source,'same')
    def test_blank_source_does_not_invent_provenance(self):
        result=merge_context(BitcoinContext(OLD,funding_rate_8h=.001),BitcoinContext(NOW,open_interest_usd=200.,source='public'))
        self.assertEqual(result.source,'public');self.assertEqual(result.time_utc,NOW)
    def test_equivalent_timezone_inputs_keep_utc_normalization(self):
        when=OLD.astimezone(timezone(timedelta(hours=5)))
        primary=BitcoinContext(when,funding_rate_8h=.001,source='manual')
        result=merge_context(primary,BitcoinContext(NOW,funding_rate_8h=.002,source='public'))
        self.assertEqual(result.time_utc,OLD)
    def test_inputs_are_not_mutated(self):
        primary=BitcoinContext(OLD,funding_rate_8h=.001,source='manual');fallback=BitcoinContext(NOW,open_interest_usd=200.,source='public')
        before=(primary.to_dict(),fallback.to_dict());merge_context(primary,fallback)
        self.assertEqual((primary.to_dict(),fallback.to_dict()),before)
    def test_non_context_primary_is_rejected_even_without_fallback(self):
        for value in [True,{},[],SimpleNamespace(time_utc=NOW,source='fake')]:
            with self.subTest(value=repr(value)),self.assertRaises(ValueError):merge_context(value,None)
    def test_non_context_fallback_is_rejected_even_without_primary(self):
        for value in [False,{},[],SimpleNamespace(time_utc=NOW,source='fake')]:
            with self.subTest(value=repr(value)),self.assertRaises(ValueError):merge_context(None,value)
    def test_non_context_unused_fallback_is_still_rejected(self):
        with self.assertRaises(ValueError):merge_context(self.complete(),SimpleNamespace(time_utc=NOW,source='fake',**{name:0. for name in FIELDS}))
    def test_all_normalized_unavailable_metrics_do_not_count_as_evidence(self):
        primary=BitcoinContext(OLD,funding_rate_8h='1e-999',open_interest_usd=-1,source='manual')
        self.assertIsNone(merge_context(primary,BitcoinContext(NOW,source='public')))

if __name__=='__main__':unittest.main()
