"""Forward report fixed-rule and supplied outcome evidence regressions."""
import csv,tempfile,unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from audit_log import AuditLogger
from demo_report import build_report

class DemoOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.audit=Path(self.tmp.name)/'audit.jsonl';self.out=Path(self.tmp.name)/'out.csv';self.base=datetime.now(timezone.utc)-timedelta(hours=2);self.logger=AuditLogger(self.audit,rule_version='fixed-v1')
    def decision(self,version=None):
        logger=self.logger if version is None else AuditLogger(self.audit,rule_version=version)
        with patch('audit_log.datetime',NS(now=lambda tz:self.base)):return logger.write('signal_decision',{'side':'BUY','grade':'A','trade_plan':{'approved':True},'filter_context':{}})
    def admit(self,key,tid=1,version=None):
        logger=self.logger if version is None else AuditLogger(self.audit,rule_version=version)
        with patch('audit_log.datetime',NS(now=lambda tz:self.base+timedelta(minutes=1))):logger.write('paper_admission',{'decision_event_hash':key,'signal_id':'signal-a','trade_id':tid,'portfolio_risk':{'allowed':True}})
    def outcome(self,key,pnl='1',**extra):
        with self.out.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['event_hash','pnl_r',*extra]);writer.writeheader();writer.writerow(dict(event_hash=key,pnl_r=pnl,**extra))
    def report(self):return build_report(self.audit,self.out)
    def test_mixed_decision_rulesets_do_not_pool(self):
        self.decision();self.decision('fixed-v2')
        with self.assertRaises(ValueError):self.report()
    def test_admission_ruleset_must_match_decision(self):
        key=self.decision();self.admit(key,version='fixed-v2')
        with self.assertRaises(ValueError):self.report()
    def test_optional_trade_id_must_match_admission(self):
        key=self.decision();self.admit(key);self.outcome(key,trade_id='2')
        with self.assertRaises(ValueError):self.report()
    def test_optional_signal_id_must_match_admission(self):
        key=self.decision();self.admit(key);self.outcome(key,signal_id='other')
        with self.assertRaises(ValueError):self.report()
    def test_trade_id_cannot_claim_unrecorded_admission(self):
        key=self.decision();self.outcome(key,trade_id='1')
        with self.assertRaises(ValueError):self.report()
    def test_actual_fill_prices_must_be_positive_finite(self):
        key=self.decision()
        for value in ['0','-1','nan','inf']:
            with self.subTest(value=value):
                self.outcome(key,actual_entry=value,actual_exit='101')
                with self.assertRaises(ValueError):self.report()
    def test_partial_fill_price_pair_is_not_ignored(self):
        key=self.decision();self.outcome(key,actual_entry='100',actual_exit='')
        with self.assertRaises(ValueError):self.report()
    def test_nonfinite_slippage_is_not_ignored(self):
        key=self.decision();self.outcome(key,fill_slippage='nan')
        with self.assertRaises(ValueError):self.report()
    def test_future_close_time_is_not_ignored(self):
        key=self.decision();self.outcome(key,closed_utc=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
        with self.assertRaises(ValueError):self.report()
    def test_close_time_cannot_precede_admission(self):
        key=self.decision();self.admit(key);self.outcome(key,closed_utc=self.base.isoformat())
        with self.assertRaises(ValueError):self.report()
    def test_naive_close_time_is_not_ignored(self):
        key=self.decision();self.outcome(key,closed_utc='2025-01-01T00:00:00')
        with self.assertRaises(ValueError):self.report()
    def test_underflowed_nonzero_r_is_not_reported_as_zero(self):
        key=self.decision();self.outcome(key,pnl='1e-400')
        with self.assertRaises(ValueError):self.report()
    def test_matching_metadata_and_single_ruleset_are_reported(self):
        key=self.decision();self.admit(key);self.outcome(key,trade_id='1',signal_id='signal-a',actual_entry='100',actual_exit='101',fill_slippage='0.1',opened_utc=(self.base+timedelta(minutes=2)).isoformat(),closed_utc=(self.base+timedelta(minutes=3)).isoformat())
        d=self.report();self.assertEqual(d['rule_version'],'fixed-v1');self.assertEqual(d['outcome_evidence']['with_allowed_admission'],1);self.assertEqual(d['outcome_evidence']['with_fill_prices'],1);self.assertEqual(d['overall']['total_r'],1)
    def test_legacy_minimal_csv_and_zero_r_remain_supported(self):
        key=self.decision();self.outcome(key,pnl='0');d=self.report();self.assertEqual(d['completed_outcomes'],1);self.assertEqual(d['overall']['total_r'],0);self.assertEqual(d['outcome_evidence']['with_allowed_admission'],0)
    def test_blank_optional_fields_are_not_claimed_as_evidence(self):
        key=self.decision();self.outcome(key,trade_id='',signal_id='',actual_entry='',actual_exit='',fill_slippage='',opened_utc='',closed_utc='',notes='legacy')
        d=self.report();self.assertEqual(d['outcome_evidence']['with_fill_prices'],0);self.assertEqual(d['outcome_evidence']['with_trade_id'],0)
    def test_signed_favorable_slippage_remains_supported(self):
        key=self.decision();self.outcome(key,fill_slippage='-0.1');self.assertEqual(self.report()['outcome_evidence']['with_slippage'],1)
    def test_nondecision_other_ruleset_does_not_create_false_cohort_conflict(self):
        self.decision();AuditLogger(self.audit,rule_version='health-v2').write('health_snapshot',{'healthy':True});self.assertEqual(self.report()['rule_version'],'fixed-v1')
    def test_missing_optional_outcome_file_is_explicit(self):
        self.decision();d=self.report();self.assertFalse(d['outcome_file_present']);self.assertEqual(d['completed_outcomes'],0)
    def test_valid_header_only_outcome_file_is_explicit(self):
        self.decision();self.out.write_text('event_hash,pnl_r\n');d=self.report();self.assertTrue(d['outcome_file_present']);self.assertEqual(d['completed_outcomes'],0)
    def test_empty_audit_has_no_invented_rule_version(self):
        d=self.report();self.assertIsNone(d['rule_version']);self.assertEqual(d['signals'],0)
    def test_outcome_trade_id_requires_canonical_ascii_decimal(self):
        key=self.decision();self.admit(key)
        for x in ['01','+1','1.0',' 1','1 ','١',str(2**63)]:
            with self.subTest(value=x):
                self.outcome(key,trade_id=x)
                with self.assertRaises(ValueError):self.report()
    def test_admission_trade_id_requires_sqlite_range(self):
        key=self.decision();self.admit(key,tid=2**63)
        with self.assertRaises(ValueError):self.report()
    def test_open_time_cannot_precede_admission(self):
        key=self.decision();self.admit(key);self.outcome(key,opened_utc=self.base.isoformat())
        with self.assertRaises(ValueError):self.report()
    def test_close_time_cannot_precede_supplied_open_time(self):
        key=self.decision();self.admit(key);self.outcome(key,opened_utc=(self.base+timedelta(minutes=3)).isoformat(),closed_utc=(self.base+timedelta(minutes=2)).isoformat())
        with self.assertRaises(ValueError):self.report()
    def test_legacy_close_time_uses_decision_lower_bound(self):
        key=self.decision();self.outcome(key,closed_utc=(self.base-timedelta(seconds=1)).isoformat())
        with self.assertRaises(ValueError):self.report()
    def test_equivalent_offset_close_time_is_accepted(self):
        key=self.decision();when=(self.base+timedelta(minutes=1)).astimezone(timezone(timedelta(hours=5)));self.outcome(key,closed_utc=when.isoformat());self.assertEqual(self.report()['outcome_evidence']['with_closed_time'],1)
    def test_actual_exit_alone_is_not_a_complete_fill_pair(self):
        key=self.decision();self.outcome(key,actual_exit='101')
        with self.assertRaises(ValueError):self.report()
    def test_underflowed_fill_and_slippage_are_not_silent_zero(self):
        key=self.decision()
        for extra in [dict(actual_entry='1e-400',actual_exit='101'),dict(fill_slippage='-1e-400')]:
            with self.subTest(extra=extra):
                self.outcome(key,**extra)
                with self.assertRaises(ValueError):self.report()
    def test_true_signed_zero_remains_a_valid_zero_r(self):
        key=self.decision();self.outcome(key,pnl='-0.0');self.assertEqual(self.report()['overall']['total_r'],0)
    def test_unknown_extra_columns_remain_annotations(self):
        key=self.decision();self.outcome(key,notes='comment',broker_reference='opaque');self.assertEqual(self.report()['completed_outcomes'],1)
    def test_normalized_optional_headers_use_same_validation(self):
        key=self.decision();self.admit(key);self.out.write_text('EVENT_HASH, PNL_R , TRADE_ID , SIGNAL_ID\n'+key+',1,1,signal-a\n');self.assertEqual(self.report()['outcome_evidence']['with_trade_id'],1)
    def test_invalid_report_does_not_modify_source_files(self):
        key=self.decision();self.admit(key);self.outcome(key,trade_id='2');before=(self.audit.read_bytes(),self.out.read_bytes())
        with self.assertRaises(ValueError):self.report()
        self.assertEqual(before,(self.audit.read_bytes(),self.out.read_bytes()))
