import json
import math
import threading
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import patch
from alerts import AlertDeduplicator
from health_monitor import HealthMonitor

NOW=datetime(2026,10,8,12,tzinfo=timezone.utc)
class FixedDateTime(datetime):
    @classmethod
    def now(cls,tz=None):return NOW

def pattern(name='trigger'):
    return NS(timeframe='M15',name=name,direction=NS(value='BULLISH'))

class AlertClockTests(unittest.TestCase):
    def test_numeric_string_cooldown_rejected(self):
        with self.assertRaises(ValueError):AlertDeduplicator('15')
    def test_invalid_clock_before_first_reservation_rejected(self):
        for value in (math.nan,math.inf,-1,True,'10',None,10**400):
            d=AlertDeduplicator()
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=value),self.assertRaises(ValueError):
                with d.reserve(pattern()):pass
            self.assertEqual(d._pending,{});self.assertEqual(d._seen,{})
    def test_invalid_commit_clock_does_not_consume_cooldown(self):
        for value in (math.nan,math.inf,-1,True,'10',None,10**400):
            d=AlertDeduplicator()
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=100):
                with d.reserve(pattern()) as slot:
                    with patch('alerts.time.monotonic',return_value=value),self.assertRaises(ValueError):slot.commit()
                    self.assertEqual(d._seen,{})
            self.assertEqual(d._pending,{})
    def test_commit_clock_regression_preserves_reservation(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as slot:
                with patch('alerts.time.monotonic',return_value=99),self.assertRaises(ValueError):slot.commit()
                self.assertEqual(d._seen,{})
                self.assertTrue(slot.commit())
    def test_seen_clock_regression_rejected(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):self.assertTrue(d.should_alert(pattern()))
        saved=d._seen.copy()
        with patch('alerts.time.monotonic',return_value=99),self.assertRaises(ValueError):d.should_alert(pattern())
        self.assertEqual(d._seen,saved)
    def test_cross_key_clock_regression_rejected(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):self.assertTrue(d.should_alert(pattern('one')))
        with patch('alerts.time.monotonic',return_value=99),self.assertRaises(ValueError):d.should_alert(pattern('two'))
        self.assertEqual(len(d._seen),1)
    def test_corrupt_seen_timestamp_rejected(self):
        for value in (math.nan,math.inf,-1,True,None,'100',10**400):
            d=AlertDeduplicator();key=d._key(pattern());d._seen[key]=value
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.should_alert(pattern())
            self.assertEqual(d._pending,{})
    def test_clear_invalid_clock_preserves_history(self):
        for value in (math.nan,math.inf,-1,True,'100',None,10**400):
            d=AlertDeduplicator();d._seen={'old':1.0,'recent':99.0};saved=d._seen.copy()
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=value),self.assertRaises(ValueError):d.clear_old()
            self.assertEqual(d._seen,saved)
    def test_clear_corrupt_seen_preserves_other_entries(self):
        d=AlertDeduplicator();d._seen={'recent':99.0,'bad':math.nan}
        with patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.clear_old()
        self.assertIn('bad',d._seen);self.assertEqual(d._seen['recent'],99)
    def test_clear_backward_clock_preserves_history(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):d.should_alert(pattern())
        saved=d._seen.copy()
        with patch('alerts.time.monotonic',return_value=99),self.assertRaises(ValueError):d.clear_old()
        self.assertEqual(d._seen,saved)
    def test_mutated_cooldown_cannot_approve_first_alert(self):
        for value in (math.nan,math.inf,-1,True,'10',None,10**400):
            d=AlertDeduplicator();d.cooldown=value
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.should_alert(pattern())
            self.assertEqual(d._seen,{})
    def test_mutated_cooldown_cannot_clear_history(self):
        d=AlertDeduplicator();d._seen={'recent':99};d.cooldown=math.nan
        with patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.clear_old()
        self.assertEqual(d._seen,{'recent':99})
    def test_exact_cooldown_expiry_preserved(self):
        d=AlertDeduplicator(1)
        with patch('alerts.time.monotonic',return_value=100):self.assertTrue(d.should_alert(pattern()))
        with patch('alerts.time.monotonic',return_value=159.999):self.assertFalse(d.should_alert(pattern()))
        with patch('alerts.time.monotonic',return_value=160):self.assertTrue(d.should_alert(pattern()))
    def test_abandoned_reservation_does_not_consume_cooldown(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as slot:self.assertIsNotNone(slot)
            self.assertTrue(d.should_alert(pattern()))
    def test_stale_handle_cannot_commit_new_reservation(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as old:pass
            with d.reserve(pattern()) as new:
                self.assertFalse(old.commit());self.assertTrue(new.commit());self.assertFalse(new.commit())
    def test_clear_preserves_active_reservation(self):
        d=AlertDeduplicator(1)
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as slot:
                d.clear_old()
                with d.reserve(pattern()) as other:self.assertIsNone(other)
                self.assertTrue(slot.commit())
    def test_valid_cleanup_retains_only_unexpired(self):
        d=AlertDeduplicator(1);d._seen={'expired':40,'recent':41}
        with patch('alerts.time.monotonic',return_value=100):d.clear_old()
        self.assertEqual(d._seen,{'recent':41})

class HealthFaultTests(unittest.TestCase):
    def healthy(self):
        h=HealthMonitor();h.tick(NOW)
        with patch('health_monitor.time.monotonic',return_value=100):h.cycle(.1)
        return h
    def snapshot(self,h):
        with patch('health_monitor.datetime',FixedDateTime),patch('health_monitor.time.monotonic',return_value=100):return h.snapshot()
    def test_false_fault_metadata_is_not_silently_healthy(self):
        h=self.healthy();h.data_issue=False;self.assertFalse(self.snapshot(h)['healthy'])
    def test_zero_fault_metadata_is_not_silently_healthy(self):
        h=self.healthy();h.data_issue=0;self.assertFalse(self.snapshot(h)['healthy'])
    def test_empty_mapping_fault_is_not_silently_healthy(self):
        h=self.healthy();h.data_issue={};self.assertFalse(self.snapshot(h)['healthy'])
    def test_empty_list_fault_is_not_silently_healthy(self):
        h=self.healthy();h.data_issue=[];self.assertFalse(self.snapshot(h)['healthy'])
    def test_empty_string_fault_is_not_silently_healthy(self):
        h=self.healthy();h.data_issue='';self.assertFalse(self.snapshot(h)['healthy'])
    def test_nontext_fault_does_not_leak_into_json(self):
        h=self.healthy();h.data_issue={'value':math.nan};r=self.snapshot(h)
        self.assertFalse(r['healthy']);self.assertIn('health fault metadata invalid',r['issues']);json.dumps(r,allow_nan=False)
    def test_future_candle_metadata_cannot_claim_health(self):
        h=self.healthy();h.candle('M15',NOW+timedelta(seconds=3));r=self.snapshot(h)
        self.assertFalse(r['healthy']);self.assertIn('candle timestamp in future',r['issues'])
    def test_cycle_clock_regression_does_not_clear_errors(self):
        h=self.healthy();h.error();saved=(h.last_cycle_monotonic,h.last_cycle_seconds,h.consecutive_errors)
        with patch('health_monitor.time.monotonic',return_value=99),self.assertRaises(ValueError):h.cycle(.2)
        self.assertEqual((h.last_cycle_monotonic,h.last_cycle_seconds,h.consecutive_errors),saved)
    def test_corrupt_previous_heartbeat_cannot_be_silently_reset(self):
        for value in (math.nan,math.inf,True,-1,'100',10**400):
            h=self.healthy();h.last_cycle_monotonic=value;h.error()
            with self.subTest(value=str(value)[:20]),patch('health_monitor.time.monotonic',return_value=101),self.assertRaises(ValueError):h.cycle(.2)
            self.assertEqual(h.consecutive_errors,1);self.assertEqual(h.last_cycle_seconds,.1)
    def test_valid_cycle_recovers_error_count(self):
        h=self.healthy();h.error()
        with patch('health_monitor.time.monotonic',return_value=100):h.cycle(.2)
        self.assertEqual(h.consecutive_errors,0);self.assertTrue(self.snapshot(h)['healthy'])
    def test_none_fault_is_legitimate_clear_state(self):
        h=self.healthy();h.data_issue=None;self.assertTrue(self.snapshot(h)['healthy'])
    def test_real_fault_text_retained(self):
        h=self.healthy();h.data_issue='M15 history unavailable';r=self.snapshot(h)
        self.assertFalse(r['healthy']);self.assertIn(h.data_issue,r['issues'])
    def test_normal_candle_metadata_preserved(self):
        h=self.healthy();h.candle('M15',NOW-timedelta(minutes=15));r=self.snapshot(h)
        self.assertTrue(r['healthy']);self.assertEqual(r['last_candles']['M15'],(NOW-timedelta(minutes=15)).isoformat())
    def test_existing_small_future_tolerance_preserved(self):
        h=self.healthy();h.candle('M1',NOW+timedelta(seconds=2));self.assertTrue(self.snapshot(h)['healthy'])
    def test_future_candle_diagnostic_does_not_mutate_record(self):
        h=self.healthy();h.candle('H1',NOW+timedelta(hours=1));saved=h.last_candles.copy();self.snapshot(h)
        self.assertEqual(h.last_candles,saved)

class AdditionalRecoveryTests(unittest.TestCase):
    def test_corrupt_seen_table_has_typed_error(self):
        d=AlertDeduplicator();d._seen=[]
        with self.assertRaises(ValueError):d.should_alert(pattern())
        with self.assertRaises(ValueError):d.clear_old()
    def test_corrupt_pending_table_has_typed_error(self):
        d=AlertDeduplicator();d._pending=[]
        with self.assertRaises(ValueError):d.should_alert(pattern())
        with self.assertRaises(ValueError):d.clear_old()
    def test_invalid_clock_watermark_rejected(self):
        for value in (math.nan,math.inf,True,-1,'100',10**400):
            d=AlertDeduplicator();d._last_clock=value
            with self.subTest(value=str(value)[:20]),patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.should_alert(pattern())
            self.assertEqual(d._seen,{})
    def test_corruption_between_reserve_and_commit_is_not_overwritten(self):
        d=AlertDeduplicator();key=d._key(pattern())
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as slot:
                d._seen[key]=math.nan
                with self.assertRaises(ValueError):slot.commit()
                self.assertTrue(math.isnan(d._seen[key]))
        self.assertEqual(d._pending,{})
    def test_bad_clock_recovery_can_retry_aborted_reservation(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=100):
            with d.reserve(pattern()) as slot:
                with patch('alerts.time.monotonic',return_value=math.nan),self.assertRaises(ValueError):slot.commit()
        self.assertEqual(d._pending,{})
        with patch('alerts.time.monotonic',return_value=101):self.assertTrue(d.should_alert(pattern()))
    def test_concurrent_one_step_callers_commit_once(self):
        d=AlertDeduplicator();barrier=threading.Barrier(12);results=[];errors=[];lock=threading.Lock()
        def run():
            try:
                barrier.wait(3);result=d.should_alert(pattern())
                with lock:results.append(result)
            except Exception as exc:
                with lock:errors.append(str(exc))
        workers=[threading.Thread(target=run) for _ in range(12)]
        for worker in workers:worker.start()
        for worker in workers:worker.join(4)
        self.assertFalse(any(worker.is_alive() for worker in workers));self.assertEqual(errors,[])
        self.assertEqual(results.count(True),1);self.assertEqual(results.count(False),11)
    def test_monotonic_zero_is_valid_initial_epoch(self):
        d=AlertDeduplicator()
        with patch('alerts.time.monotonic',return_value=0):
            self.assertTrue(d.should_alert(pattern()));self.assertFalse(d.should_alert(pattern()))
    def test_future_seen_timestamp_cannot_be_pruned(self):
        d=AlertDeduplicator();d._seen={'future':101}
        with patch('alerts.time.monotonic',return_value=100),self.assertRaises(ValueError):d.clear_old()
        self.assertEqual(d._seen,{'future':101})
    def test_blank_fault_is_invalid_not_clear_state(self):
        h=HealthMonitor();h.tick(NOW);h.data_issue='  '
        with patch('health_monitor.time.monotonic',return_value=100):h.cycle(.1)
        with patch('health_monitor.time.monotonic',return_value=100),patch('health_monitor.datetime',FixedDateTime):r=h.snapshot()
        self.assertFalse(r['healthy']);self.assertIn('health fault metadata invalid',r['issues'])
    def test_invalid_wall_clock_is_safe_unavailable(self):
        class BadDateTime(FixedDateTime):
            @classmethod
            def now(cls,tz=None):return False
        h=HealthMonitor();h.tick(NOW)
        with patch('health_monitor.time.monotonic',return_value=100):h.cycle(.1)
        with patch('health_monitor.time.monotonic',return_value=100),patch('health_monitor.datetime',BadDateTime):r=h.snapshot()
        self.assertFalse(r['healthy']);self.assertIsNone(r['tick_age_seconds']);json.dumps(r,allow_nan=False)

class ReservationCleanupTests(unittest.TestCase):
    def test_corrupt_pending_during_context_has_typed_cleanup_error(self):
        d=AlertDeduplicator()
        with self.assertRaises(ValueError):
            with d.reserve(pattern()):d._pending=[]

class HealthCycleCounterTests(unittest.TestCase):
    def test_invalid_error_counter_cannot_be_silently_cleared_by_cycle(self):
        for value in (math.nan,math.inf,True,-1,'3',None,1_000_001):
            h=HealthMonitor()
            with patch('health_monitor.time.monotonic',return_value=100):h.cycle(.1)
            h.consecutive_errors=value
            with self.subTest(value=str(value)),patch('health_monitor.time.monotonic',return_value=101),self.assertRaises(ValueError):h.cycle(.2)
            self.assertEqual(h.last_cycle_monotonic,100);self.assertEqual(h.last_cycle_seconds,.1)
