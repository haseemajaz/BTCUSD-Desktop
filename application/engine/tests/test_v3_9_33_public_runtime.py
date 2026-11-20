import json
import math
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from unittest.mock import patch
from public_data import FeedState, Provider, PublicDataHub

NOW = datetime(2026, 10, 8, tzinfo=timezone.utc)
class NoOffset(tzinfo):
    def utcoffset(self, dt): return None

class FeedBoundaryTests(unittest.TestCase):
    def state(self, **changes):
        fields=dict(name='good',status='ONLINE',last_success_utc=NOW,
                    data={'kind':'spot','price':100,'bid':99,'ask':101})
        fields.update(changes);return FeedState(**fields)
    def safe_unavailable(self, **changes):
        result=self.state(**changes).public(NOW)
        self.assertNotEqual(result['status'],'ONLINE')
        json.dumps(result,allow_nan=False)
        return result
    def test_online_requires_success_time(self): self.safe_unavailable(last_success_utc=None)
    def test_false_aware_success_is_not_fresh(self): self.safe_unavailable(last_success_utc=NOW.replace(tzinfo=NoOffset()))
    def test_non_datetime_success_is_safe(self): self.safe_unavailable(last_success_utc='today')
    def test_unrepresentable_success_is_safe(self):
        self.safe_unavailable(last_success_utc=datetime.min.replace(tzinfo=timezone(timedelta(hours=1))))
    def test_nan_latency_unavailable(self): self.safe_unavailable(latency_ms=math.nan)
    def test_negative_latency_unavailable(self): self.safe_unavailable(latency_ms=-1)
    def test_boolean_failures_unavailable(self): self.safe_unavailable(consecutive_failures=True)
    def test_infinite_failures_unavailable(self): self.safe_unavailable(consecutive_failures=math.inf)
    def test_negative_failures_unavailable(self): self.safe_unavailable(consecutive_failures=-1)
    def test_unknown_status_unavailable(self): self.safe_unavailable(status='CONNECTED')
    def test_nontext_name_unavailable(self): self.safe_unavailable(name=42)
    def test_nontext_error_unavailable(self): self.safe_unavailable(error={'bad':math.nan})
    def test_invalid_attempt_safe(self): self.safe_unavailable(last_attempt_utc='today')
    def test_invalid_schedule_safe(self): self.safe_unavailable(next_attempt_utc=NOW.replace(tzinfo=None))
    def test_online_requires_positive_price(self):
        for value in (0,-1,True,'NaN',10**400):
            with self.subTest(value=str(value)[:20]): self.safe_unavailable(data={'price':value})
    def test_nonfinite_nested_payload_safe(self): self.safe_unavailable(data={'price':100,'extra':{'v':math.nan}})
    def test_crossed_payload_safe(self): self.safe_unavailable(data={'price':100,'bid':101,'ask':100})
    def test_nonobject_payload_safe(self): self.safe_unavailable(data=['price',100])
    def test_naive_evaluation_rejected(self):
        with self.assertRaises(ValueError): self.state().public(NOW.replace(tzinfo=None))
    def test_false_evaluation_rejected(self):
        with patch('public_data._now',return_value=NOW),self.assertRaises(ValueError): self.state().public(False)
    def test_invalid_stale_threshold_rejected(self):
        for value in (True,'150',math.nan,math.inf,0,-1,10**400):
            with self.subTest(value=str(value)[:20]),self.assertRaises(ValueError): self.state().public(NOW,value)
    def test_fresh_boundary_preserved(self):
        result=self.state(last_success_utc=NOW-timedelta(seconds=150)).public(NOW)
        self.assertEqual(result['status'],'ONLINE');self.assertEqual(result['age_seconds'],150)
    def test_stale_and_future_excluded(self):
        for stamp in (NOW-timedelta(seconds=150,microseconds=1),NOW+timedelta(seconds=3)):
            with self.subTest(stamp=stamp):self.safe_unavailable(last_success_utc=stamp)
    def test_utc_normalized_timestamps(self):
        stamp=NOW.astimezone(timezone(timedelta(hours=5)))
        result=self.state(last_success_utc=stamp,last_attempt_utc=stamp,next_attempt_utc=stamp).public(NOW)
        self.assertEqual(result['last_success_utc'],NOW.isoformat())
        self.assertEqual(result['last_attempt_utc'],NOW.isoformat())
        self.assertEqual(result['next_attempt_utc'],NOW.isoformat())
    def test_copy_does_not_mutate_source(self):
        s=self.state(data={'price':100,'nested':{'a':1}});r=s.public(NOW);r['data']['nested']['a']=2
        self.assertEqual(s.data['nested']['a'],1)
    def test_offline_retains_valid_cached_data(self):
        result=self.state(status='OFFLINE',error='network').public(NOW)
        self.assertEqual(result['status'],'OFFLINE');self.assertEqual(result['data']['price'],100)
        self.assertEqual(result['error'],'network')
    def test_healthy_peer_survives_bad_state(self):
        with tempfile.TemporaryDirectory() as td:
            h=PublicDataHub(providers=[Provider(n,lambda t:{'price':100}) for n in ('good','bad')],cache_path=Path(td)/'c',history_path=Path(td)/'h')
            h.states['good']=self.state();h.states['bad']=self.state(name='bad',last_success_utc='today')
            with patch('public_data._now',return_value=NOW):result=h.snapshot()
            self.assertEqual(result['online'],1);self.assertEqual(result['reference_price'],100)
            json.dumps(result,allow_nan=False)

class ProviderControlTests(unittest.TestCase):
    def test_invalid_names_rejected(self):
        for value in (None,42,False):
            with self.subTest(value=value),self.assertRaises(ValueError):Provider(value,lambda t:{})
    def test_nonnumeric_intervals_rejected(self):
        for value in (True,'30',None,10**400):
            with self.subTest(value=str(value)[:20]),self.assertRaises(ValueError):Provider('p',lambda t:{},value)
    def test_unrepresentable_interval_rejected(self):
        for value in (1e308,1e-20):
            with self.subTest(value=value),self.assertRaises(ValueError):Provider('p',lambda t:{},value)
    def test_invalid_timeout_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            for value in (True,'4',None,10**400):
                with self.subTest(value=str(value)[:20]),self.assertRaises(ValueError):
                    PublicDataHub(timeout=value,providers=[],cache_path=Path(td)/'c',history_path=Path(td)/'h')
    def test_valid_numeric_controls(self):
        p=Provider(' p ',lambda t:{},.1);self.assertEqual(p.name,'p');self.assertEqual(p.interval,.1)

class LifecycleTests(unittest.TestCase):
    def hub(self,td):return PublicDataHub(providers=[],cache_path=Path(td)/'c',history_path=Path(td)/'h')
    def test_start_stop_restart_runs_again(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td);entered=threading.Event();calls=[]
            def run():
                if not h._stop.is_set():calls.append(1);entered.set()
                h._stop.wait(2)
            with patch.object(h,'_run',side_effect=run):
                try:
                    h.start();self.assertTrue(entered.wait(1));h.stop();entered.clear()
                    h.start();self.assertTrue(entered.wait(1));self.assertEqual(len(calls),2)
                finally:h.stop()
    def test_repeated_start_keeps_one_worker(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td);entered=threading.Event()
            def run():entered.set();h._stop.wait(2)
            with patch.object(h,'_run',side_effect=run):
                try:
                    h.start();self.assertTrue(entered.wait(1));worker=h._thread;h.start();self.assertIs(h._thread,worker)
                finally:h.stop()
    def test_stop_before_first_start_can_start(self):
        with tempfile.TemporaryDirectory() as td:
            h=self.hub(td);h.stop();entered=threading.Event()
            def run():
                if not h._stop.is_set():entered.set()
                h._stop.wait(2)
            with patch.object(h,'_run',side_effect=run):
                try:h.start();self.assertTrue(entered.wait(1))
                finally:h.stop()

class AdditionalSafetyTests(unittest.TestCase):
    def test_online_empty_payload_rejected(self):
        for data in (None,{}):
            with self.subTest(data=data):
                r=FeedState('p','ONLINE',NOW,data=data).public(NOW)
                self.assertNotEqual(r['status'],'ONLINE');json.dumps(r,allow_nan=False)
    def test_decoder_recursion_failure_does_not_crash_snapshot(self):
        with patch('public_data._validated_feed_data',side_effect=RecursionError('decoder depth')):
            r=FeedState('p','ONLINE',NOW,data={'price':100}).public(NOW)
        self.assertEqual(r['status'],'OFFLINE');self.assertEqual(r['data'],{})
    def test_success_missing_is_not_fabricated(self):
        s=FeedState('p','ONLINE',data={'price':100});r=s.public(NOW)
        self.assertIsNone(r['last_success_utc']);self.assertIsNone(r['age_seconds']);self.assertIsNone(s.last_success_utc)
    def test_waiting_without_payload_preserved(self):
        r=FeedState('p').public(NOW);self.assertEqual(r['status'],'WAITING');self.assertEqual(r['data'],{})
    def test_numeric_provider_strings_remain_supported(self):
        r=FeedState('p','ONLINE',NOW,data={'price':'100','bid':'99','ask':'101','funding_rate_8h':'-.001'}).public(NOW)
        self.assertEqual(r['status'],'ONLINE');self.assertEqual(r['data']['price'],'100')
    def test_disabled_worker_never_started(self):
        with tempfile.TemporaryDirectory() as td:
            h=PublicDataHub(False,providers=[],cache_path=Path(td)/'c',history_path=Path(td)/'h')
            with patch('public_data.Thread') as worker:h.start();worker.assert_not_called()
    def test_live_stopping_worker_not_revived(self):
        with tempfile.TemporaryDirectory() as td:
            h=PublicDataHub(providers=[],cache_path=Path(td)/'c',history_path=Path(td)/'h')
            from unittest.mock import Mock
            h._thread=Mock();h._thread.is_alive.return_value=True;h._stop.set()
            with patch('public_data.Thread') as factory:h.start();factory.assert_not_called()
            self.assertTrue(h._stop.is_set())
    def test_failure_counter_saturates(self):
        with tempfile.TemporaryDirectory() as td:
            def bad(t):raise OSError('network')
            p=Provider('p',bad);h=PublicDataHub(providers=[p],cache_path=Path(td)/'c',history_path=Path(td)/'h')
            h.states['p'].consecutive_failures=1_000_000;h._poll_one(p)
            self.assertEqual(h.states['p'].consecutive_failures,1_000_000)
            self.assertEqual(h.snapshot()['feeds']['p']['status'],'OFFLINE')
