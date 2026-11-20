"""Regression probes for remaining strategy/report and standalone health gates."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from audit_log import AuditLogger
from demo_report import build_report
from drift_monitor import DriftMonitor
from health_monitor import HealthMonitor
from trade_ledger import TradeLedger

class DriftEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'ledger.db');self.addCleanup(self.ledger.close)
        self.now=datetime.now(timezone.utc)
    def trade(self):
        p=NS(timeframe='M15',timestamp=self.now,name='probe',signal='BUY',confidence=80,entry=100.,stop_loss=99.,take_profit=102.)
        plan=NS(approved=True,reason='approved',entry=100.,stop_loss=99.,take_profit=102.,lots=.01,risk_amount=1.,risk_pct=.5)
        sid=self.ledger.record_signal('BTCUSD',p,plan,{});tid=self.ledger.open_paper_trade(sid,'BTCUSD',p,plan)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',((self.now-timedelta(hours=1)).isoformat(),tid))
        return tid
    def test_sign_correct_but_geometry_wrong_return_quarantines(self):
        tid=self.trade();self.ledger.close_trade(tid,'WIN',102.,2.,'TARGET',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET pnl_r=9 WHERE id=?',(tid,))
        self.assertTrue(DriftMonitor(self.ledger,min_trades=20).evaluate('probe').quarantined)
    def test_error_record_not_treated_as_insufficient_healthy_history(self):
        tid=self.trade();self.ledger.close_trade(tid,'ERROR',100.,0.,'invalid',checked_at=self.now)
        self.assertTrue(DriftMonitor(self.ledger).evaluate('probe').quarantined)
    def test_expired_record_is_validated_even_if_excluded_from_metrics(self):
        tid=self.trade();self.ledger.close_trade(tid,'EXPIRED',100.,0.,'EXPIRED',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET pnl_r=5 WHERE id=?',(tid,))
        self.assertTrue(DriftMonitor(self.ledger).evaluate('probe').quarantined)
    def test_future_outcome_quarantines(self):
        tid=self.trade();self.ledger.close_trade(tid,'WIN',102.,2.,'TARGET',checked_at=self.now)
        with self.ledger.db:self.ledger.db.execute('UPDATE trades SET closed_utc=? WHERE id=?',((self.now+timedelta(days=1)).isoformat(),tid))
        self.assertTrue(DriftMonitor(self.ledger,min_trades=1).evaluate('probe').quarantined)

class ReportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.audit=Path(self.tmp.name)/'audit.jsonl';self.outcomes=Path(self.tmp.name)/'outcomes.csv';self.logger=AuditLogger(self.audit)
    def decision(self,approved=True,**extra):return self.logger.write('signal_decision',{'side':'BUY','grade':'A','trade_plan':{'approved':approved},'filter_context':{},**extra})
    def admit(self,key,tid=1,sid='sid'):return self.logger.write('paper_admission',{'decision_event_hash':key,'signal_id':sid,'trade_id':tid,'portfolio_risk':{'allowed':True}})
    def test_duplicate_admitted_trade_identity_rejected(self):
        a=self.decision();self.admit(a,1,'a');b=self.decision();self.admit(b,1,'b')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_duplicate_admitted_signal_identity_rejected(self):
        a=self.decision();self.admit(a,1,'a');b=self.decision();self.admit(b,2,'a')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_allowed_admission_of_blocked_decision_rejected(self):
        a=self.decision(False);self.admit(a)
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_admission_before_decision_rejected(self):
        self.audit.write_text('')
        rows=[{'event_type':'paper_admission','decision_event_hash':'a','event_time_utc':datetime.now(timezone.utc).isoformat(),'signal_id':'s','trade_id':1,'portfolio_risk':{'allowed':True}},
              {'event_type':'signal_decision','event_hash':'a','event_time_utc':datetime.now(timezone.utc).isoformat(),'side':'BUY','grade':'A','trade_plan':{'approved':True},'filter_context':{}}]
        with patch('demo_report.load_jsonl',return_value=rows),self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_outcome_alias_win_cannot_have_negative_return(self):
        a=self.decision();self.outcomes.write_text('event_hash,outcome,pnl_r\n'+a+',WIN,-1\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_conflicting_status_and_outcome_alias_rejected(self):
        a=self.decision();self.outcomes.write_text('event_hash,status,outcome,pnl_r\n'+a+',WIN,LOSS,1\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_duplicate_csv_header_rejected(self):
        a=self.decision();self.outcomes.write_text('event_hash,pnl_r,pnl_r\n'+a+',1,99\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_extra_csv_cells_rejected(self):
        a=self.decision();self.outcomes.write_text('event_hash,pnl_r\n'+a+',1,99\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_missing_required_csv_header_rejected_even_when_empty(self):
        self.decision();self.outcomes.write_text('event_hash,notes\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)
    def test_plan_side_disagreement_rejected(self):
        self.decision(trade_plan={'approved':True,'side':'SELL'})
        with self.assertRaises(ValueError):build_report(self.audit,self.outcomes)

class HealthBoundaryTests(unittest.TestCase):
    def test_boolean_thresholds_rejected(self):
        for key in ('max_tick_age_seconds','max_cycle_seconds'):
            with self.subTest(key=key),self.assertRaises(ValueError):HealthMonitor(**{key:True})
    def test_false_tick_not_converted_to_fresh_receipt(self):
        monitor=HealthMonitor()
        with self.assertRaises(ValueError):monitor.tick(False)
        self.assertIsNone(monitor.last_tick_utc)
    def test_boolean_cycle_does_not_clear_errors(self):
        monitor=HealthMonitor();monitor.error()
        with self.assertRaises(ValueError):monitor.cycle(True)
        self.assertEqual(monitor.consecutive_errors,1)
    def test_fresh_tick_without_completed_cycle_not_healthy(self):
        monitor=HealthMonitor();monitor.tick(datetime.now(timezone.utc));self.assertFalse(monitor.snapshot()['healthy'])
    def test_stalled_cycle_with_still_fresh_tick_not_healthy(self):
        monitor=HealthMonitor(max_tick_age_seconds=30,max_cycle_seconds=5);monitor.tick(datetime.now(timezone.utc))
        with patch('health_monitor.time.monotonic',return_value=100,create=True):monitor.cycle(.1)
        with patch('health_monitor.time.monotonic',return_value=110,create=True):self.assertFalse(monitor.snapshot()['healthy'])
    def test_candle_health_rejects_unknown_frame_and_naive_time(self):
        monitor=HealthMonitor()
        for tf,timestamp in [('BAD',datetime.now(timezone.utc)),('M1',datetime.now())]:
            with self.subTest(tf=tf),self.assertRaises(ValueError):monitor.candle(tf,timestamp)
    def test_snapshot_candle_map_does_not_mutate_internal_state(self):
        monitor=HealthMonitor();monitor.candle('M1',datetime.now(timezone.utc));snapshot=monitor.snapshot();snapshot['last_candles'].clear()
        self.assertIn('M1',monitor.last_candles)
    def test_corrupt_error_counter_fails_closed(self):
        monitor=HealthMonitor();monitor.tick(datetime.now(timezone.utc));monitor.cycle(.1);monitor.consecutive_errors=float('nan')
        result=monitor.snapshot();self.assertFalse(result['healthy']);json.dumps(result,allow_nan=False)

class TemporalNormalizationTests(unittest.TestCase):
    def test_minimum_date_offset_overflow_is_a_validation_error(self):
        from runtime_utils import aware_utc
        with self.assertRaises(ValueError):aware_utc(datetime.min.replace(tzinfo=timezone(timedelta(hours=14))))
    def test_maximum_date_offset_overflow_is_a_validation_error(self):
        from runtime_utils import aware_utc
        with self.assertRaises(ValueError):aware_utc(datetime.max.replace(tzinfo=timezone(-timedelta(hours=14))))
    def test_negative_cycle_clock_cannot_advertise_health(self):
        monitor=HealthMonitor();monitor.tick(datetime.now(timezone.utc));monitor.cycle(.1);monitor.last_cycle_monotonic=-1.
        with patch('health_monitor.time.monotonic',return_value=0.):self.assertFalse(monitor.snapshot()['healthy'])

class PositiveReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.audit=Path(self.tmp.name)/'audit';self.csv=Path(self.tmp.name)/'outcomes';self.logger=AuditLogger(self.audit)
    def decision(self,**extra):return self.logger.write('signal_decision',{'side':'BUY','grade':'A','trade_plan':{'approved':True},'filter_context':{},**extra})
    def test_legacy_approved_decision_without_admission_remains_supported(self):
        key=self.decision();self.csv.write_text('event_hash,pnl_r\n'+key+',0\n');r=build_report(self.audit,self.csv)
        self.assertEqual(r['approved'],1);self.assertEqual(r['admission_linked_signals'],0);self.assertEqual(r['overall']['total_r'],0)
    def test_matching_alias_and_status_accepted(self):
        key=self.decision();self.csv.write_text('event_hash,status,outcome,pnl_r\n'+key+',WIN,win,1\n')
        self.assertEqual(build_report(self.audit,self.csv)['overall']['total_r'],1)
    def test_bom_and_normalized_headers_accepted(self):
        key=self.decision();self.csv.write_text('\ufeffEVENT_HASH, PNL_R \n'+key+',1\n')
        self.assertEqual(build_report(self.audit,self.csv)['overall']['total_r'],1)
    def test_short_optional_row_is_not_silently_accepted(self):
        key=self.decision();self.csv.write_text('event_hash,pnl_r,notes\n'+key+',1\n')
        with self.assertRaises(ValueError):build_report(self.audit,self.csv)
    def test_reversed_admission_time_rejected_in_real_verified_chain(self):
        moment=datetime.now(timezone.utc)-timedelta(hours=1)
        with patch('audit_log.datetime',NS(now=lambda tz:moment)):key=self.decision()
        with patch('audit_log.datetime',NS(now=lambda tz:moment-timedelta(minutes=1))):self.logger.write('paper_admission',{'decision_event_hash':key,'signal_id':'s','trade_id':1,'portfolio_risk':{'allowed':True}})
        self.assertTrue(self.logger.verify_chain()['ok'])
        with self.assertRaises(ValueError):build_report(self.audit,self.csv)
    def test_future_decision_time_rejected_in_verified_chain(self):
        moment=datetime.now(timezone.utc)+timedelta(days=1)
        with patch('audit_log.datetime',NS(now=lambda tz:moment)):self.decision()
        self.assertTrue(self.logger.verify_chain()['ok'])
        with self.assertRaises(ValueError):build_report(self.audit,self.csv)
    def test_allowed_admission_requires_recorded_signal_identity(self):
        key=self.decision();self.logger.write('paper_admission',{'decision_event_hash':key,'trade_id':1,'portfolio_risk':{'allowed':True}})
        with self.assertRaises(ValueError):build_report(self.audit,self.csv)
    def test_final_admission_denial_without_outcome_remains_blocked(self):
        key=self.decision();self.logger.write('paper_admission',{'decision_event_hash':key,'trade_id':None,'portfolio_risk':{'allowed':False}})
        r=build_report(self.audit,self.csv);self.assertEqual(r['approved'],0);self.assertEqual(r['blocked'],1)

class PositiveHealthTests(unittest.TestCase):
    def test_recent_completed_cycle_and_tick_are_healthy(self):
        h=HealthMonitor();h.tick(datetime.now(timezone.utc));h.cycle(.1);self.assertTrue(h.snapshot()['healthy'])
    def test_data_issue_survives_successful_cycle(self):
        h=HealthMonitor();h.tick();h.data_issue='H1 unavailable';h.cycle(.1);self.assertFalse(h.snapshot()['healthy'])
    def test_slow_cycle_is_unhealthy_even_when_recent(self):
        h=HealthMonitor(max_cycle_seconds=5);h.tick();h.cycle(6);self.assertIn('scanner cycle slow',h.snapshot()['issues'])
    def test_invalid_string_controls_reject_without_mutation(self):
        h=HealthMonitor();h.error()
        with self.assertRaises(ValueError):h.cycle('1')
        self.assertEqual(h.consecutive_errors,1)
        with self.assertRaises(ValueError):HealthMonitor(max_cycle_seconds='30')
    def test_invalid_clock_does_not_record_a_cycle(self):
        h=HealthMonitor();h.error()
        with patch('health_monitor.time.monotonic',return_value=float('nan')),self.assertRaises(ValueError):h.cycle(.1)
        self.assertIsNone(h.last_cycle_monotonic);self.assertEqual(h.consecutive_errors,1)
    def test_corrupt_counter_cannot_be_incremented_silently(self):
        h=HealthMonitor();h.consecutive_errors=True
        with self.assertRaises(ValueError):h.error()
    def test_corrupt_duration_and_candle_values_emit_strict_unhealthy_snapshot(self):
        h=HealthMonitor();h.tick();h.cycle(.1);h.last_cycle_seconds=float('nan');h.last_candles['M1']=float('nan')
        r=h.snapshot();self.assertFalse(r['healthy']);json.dumps(r,allow_nan=False)
    def test_valid_offset_candle_time_is_normalized(self):
        h=HealthMonitor();dt=datetime(2026,1,1,10,tzinfo=timezone(timedelta(hours=5)));h.candle('M1',dt)
        self.assertEqual(h.last_candles['M1'],'2026-01-01T05:00:00+00:00')

class PositiveDriftTests(unittest.TestCase):
    def test_valid_completed_strategy_metrics_and_scope_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            db=TradeLedger(Path(td)/'db')
            try:
                now=datetime.now(timezone.utc)
                for i,(status,pnl) in enumerate([('WIN',2.),('LOSS',-1.),('EXPIRED',-5.)]):
                    p=NS(timeframe='M15',timestamp=now+timedelta(microseconds=i),name='probe',signal='BUY',confidence=80,entry=100.,stop_loss=99.,take_profit=102.)
                    plan=NS(approved=True,reason='approved',entry=100.,stop_loss=99.,take_profit=102.,lots=.01,risk_amount=1.,risk_pct=.5)
                    sid=db.record_signal('BTCUSD',p,plan,{});tid=db.open_paper_trade(sid,'BTCUSD',p,plan)
                    with db.db:db.db.execute('UPDATE trades SET opened_utc=? WHERE id=?',((now-timedelta(hours=1)).isoformat(),tid))
                    db.close_trade(tid,status,100.+pnl,pnl,'probe')
                r=DriftMonitor(db,min_trades=2).evaluate('probe');self.assertFalse(r.quarantined);self.assertEqual(r.sample_size,2);self.assertEqual(r.expectancy_r,.5);self.assertEqual(r.win_rate,50)
                self.assertFalse(DriftMonitor(db).evaluate('other strategy').quarantined)
            finally:db.close()
    def test_valid_open_evidence_does_not_count_as_completed(self):
        with tempfile.TemporaryDirectory() as td:
            db=TradeLedger(Path(td)/'db')
            try:
                now=datetime.now(timezone.utc);p=NS(timeframe='M15',timestamp=now,name='probe',signal='BUY',confidence=80,entry=100.,stop_loss=99.,take_profit=102.)
                plan=NS(approved=True,reason='approved',entry=100.,stop_loss=99.,take_profit=102.,lots=.01,risk_amount=1.,risk_pct=.5)
                sid=db.record_signal('BTCUSD',p,plan,{});db.open_paper_trade(sid,'BTCUSD',p,plan)
                r=DriftMonitor(db).evaluate('probe');self.assertFalse(r.quarantined);self.assertEqual(r.sample_size,0)
            finally:db.close()
