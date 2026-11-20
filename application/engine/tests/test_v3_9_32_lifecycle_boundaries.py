import json
import unittest
from datetime import datetime, timedelta, timezone, tzinfo
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo
from patterns import Pattern, Direction, PatternType
from signal_lifecycle import (evaluate_signal, qualify_live_pattern, entry_policy,
                             partition_live_signals, partition_entry_candidates)
from event_backtester import EventBacktester, BacktestConfig

NOW=datetime(2026,1,1,8,tzinfo=timezone.utc)
class NoOffset(tzinfo):
    def utcoffset(self,dt):return None

def pattern():
    return Pattern('Bullish Engulfing',PatternType.CANDLE,Direction.BULLISH,82.,'M1',NOW-timedelta(seconds=65),100.,98.,106.)

class EvaluateTests(unittest.TestCase):
    def check(self,**changes):
        d=dict(direction='BULLISH',entry=100.,stop_loss=98.,take_profit=106.,market_price=100.1,timeframe='M1',signal_time=NOW-timedelta(seconds=5),as_of=NOW)
        d.update(changes);return evaluate_signal(**d)
    def test_two_naive_times_are_not_accepted(self):
        self.assertFalse(self.check(signal_time=NOW.replace(tzinfo=None)-timedelta(seconds=5),as_of=NOW.replace(tzinfo=None))['accepted'])
    def test_false_aware_timestamp_not_accepted(self):
        self.assertFalse(self.check(signal_time=(NOW-timedelta(seconds=5)).replace(tzinfo=NoOffset()))['accepted'])
    def test_one_second_future_signal_is_not_closed(self):
        for future in (timedelta(seconds=1),timedelta(microseconds=1)):
            with self.subTest(future=future):
                self.assertEqual(self.check(signal_time=NOW+future)['status'],'NOT_CLOSED')
    def test_boolean_price_rejected(self):
        self.assertFalse(self.check(entry=True,stop_loss=.9,take_profit=3.,market_price=1.)['accepted'])
    def test_string_price_rejected(self):self.assertFalse(self.check(entry='100')['accepted'])
    def test_oversized_price_fails_closed(self):self.assertFalse(self.check(entry=10**400)['accepted'])
    def test_boolean_threshold_rejected(self):self.assertFalse(self.check(min_live_rr=True)['accepted'])
    def test_string_threshold_rejected(self):self.assertFalse(self.check(max_adverse_r='0.5')['accepted'])
    def test_oversized_threshold_fails_closed(self):self.assertFalse(self.check(min_live_rr=10**400)['accepted'])
    def test_unhashable_timeframe_fails_closed(self):self.assertFalse(self.check(timeframe=[])['accepted'])
    def test_overflow_live_rr_not_accepted_or_published(self):
        r=self.check(entry=1e-300,stop_loss=5e-301,take_profit=1e308,market_price=1e-300)
        self.assertFalse(r['accepted']);json.dumps(r,allow_nan=False)

    def test_valid_evaluation_is_json_safe(self):
        r=self.check();self.assertTrue(r['accepted']);json.dumps(r,allow_nan=False)
    def test_exact_signal_close_is_not_future(self):self.assertTrue(self.check(signal_time=NOW)['accepted'])
    def test_equivalent_timezones_have_same_age(self):
        a=self.check();b=self.check(as_of=NOW.astimezone(ZoneInfo('Asia/Karachi')))
        self.assertEqual(a,b)

class QualificationTests(unittest.TestCase):
    def qualify(self,p=None,**changes):
        d=dict(bid=100.,ask=100.1,as_of=NOW);d.update(changes)
        return qualify_live_pattern(p or pattern(),**d)
    def test_false_aware_confirmation_time_rejected(self):
        p=pattern();p.timestamp=p.timestamp.replace(tzinfo=NoOffset());self.assertIsNone(self.qualify(p)[0])
    def test_false_aware_evaluation_time_rejected(self):self.assertIsNone(self.qualify(as_of=NOW.replace(tzinfo=NoOffset()))[0])
    def test_one_second_before_close_cannot_be_actionable(self):
        for early in (timedelta(seconds=1),timedelta(microseconds=1)):
            with self.subTest(early=early):
                p=pattern();p.timestamp=NOW-timedelta(seconds=60)+early
                live,d=self.qualify(p);self.assertIsNone(live);self.assertEqual(d['status'],'NOT_CLOSED')
    def test_boolean_quote_rejected(self):
        p=pattern();p.entry=1.;p.stop_loss=.9;p.take_profit=3.
        self.assertIsNone(self.qualify(p,bid=True,ask=True)[0])
    def test_string_quote_rejected(self):self.assertIsNone(self.qualify(ask='100.1')[0])
    def test_oversized_quote_rejected_without_exception(self):self.assertIsNone(self.qualify(bid=10**400)[0])
    def test_boolean_gap_control_rejected(self):self.assertIsNone(self.qualify(max_gap_r=True)[0])
    def test_invalid_setup_anchor_diagnostic_is_json_safe(self):
        p=pattern();p._setup_entry=float('nan');live,d=self.qualify(p)
        self.assertIsNone(live);json.dumps(d,allow_nan=False);self.assertIsNone(d['setup_entry'])
    def test_extreme_close_timestamp_rejected_without_overflow(self):
        p=pattern();p.timestamp=datetime.max.replace(tzinfo=timezone.utc)
        self.assertIsNone(self.qualify(p)[0])
    def test_live_rr_overflow_cannot_be_actionable(self):
        for quote in (1e-300,1e308):
            with self.subTest(quote=quote):
                p=pattern();p.entry=1e-300;p.stop_loss=5e-301;p.take_profit=1.5e308
                live,d=self.qualify(p,bid=quote,ask=quote);self.assertIsNone(live);json.dumps(d,allow_nan=False)
    def test_dst_duration_uses_elapsed_utc_seconds(self):
        p=pattern();p.timeframe='H4';p.timestamp=datetime(2026,3,8,1,30,tzinfo=ZoneInfo('America/New_York'))
        self.assertIsNotNone(self.qualify(p,as_of=datetime(2026,3,8,10,30,1,tzinfo=timezone.utc))[0])
    def test_dst_wall_clock_sum_cannot_close_one_hour_early(self):
        p=pattern();p.timeframe='H4';p.timestamp=datetime(2026,3,8,1,30,tzinfo=ZoneInfo('America/New_York'))
        self.assertIsNone(self.qualify(p,as_of=datetime(2026,3,8,9,30,1,tzinfo=timezone.utc))[0])
    def test_direction_and_reported_side_must_agree(self):
        p=NS(**pattern().__dict__,signal='SELL');p.stop_loss=102.;p.take_profit=94.
        self.assertIsNone(self.qualify(p)[0])
    def test_batch_timeframe_mismatch_not_actionable(self):
        active,watch=partition_live_signals({'H1':[pattern()]},bid=100.,ask=100.1,as_of=NOW)
        self.assertEqual(active['H1'],[]);self.assertFalse(watch[0]['accepted'])

    def test_exact_close_is_enterable(self):
        p=pattern();p.timestamp=NOW-timedelta(seconds=60)
        self.assertIsNotNone(self.qualify(p)[0])
    def test_valid_sell_uses_bid_and_preserves_source(self):
        p=pattern();p.direction=Direction.BEARISH;p.name='Bearish Engulfing';p.stop_loss=102.;p.take_profit=94.
        before=p.__dict__.copy();live,d=self.qualify(p,bid=99.9,ask=100.)
        self.assertIsNotNone(live);self.assertEqual(live.entry,99.9);self.assertEqual(p.__dict__,before)
        self.assertEqual((live.stop_loss,live.take_profit),(102.,94.));json.dumps(d,allow_nan=False)
    def test_zero_gap_control_supports_exact_entry(self):self.assertIsNotNone(self.qualify(bid=100.,ask=100.,max_gap_r=0)[0])
    def test_requalification_does_not_creep_from_original_anchor(self):
        live,_=self.qualify(bid=100.18,ask=100.19)
        self.assertIsNotNone(live)
        second,d=self.qualify(live,bid=100.5,ask=100.6)
        self.assertIsNone(second);self.assertEqual(d['status'],'MISSED');self.assertEqual(d['setup_entry'],100.)
    def test_fall_back_dst_elapsed_hour_closes_correctly(self):
        p=pattern();p.timeframe='H1';p.timestamp=datetime(2026,11,1,1,30,tzinfo=ZoneInfo('America/New_York'),fold=0)
        self.assertIsNotNone(self.qualify(p,as_of=datetime(2026,11,1,6,30,1,tzinfo=timezone.utc))[0])
    def test_mixed_batch_keeps_valid_pattern(self):
        bad=pattern();bad._setup_entry=float('nan');good=pattern()
        active,watch=partition_live_signals({'M1':[bad,good]},bid=100.,ask=100.1,as_of=NOW)
        self.assertEqual(len(active['M1']),1);self.assertEqual(len(watch),1);json.dumps(watch,allow_nan=False)

class PolicyTests(unittest.TestCase):
    def test_unknown_mode_cannot_fall_back_to_name_confirmation(self):
        p=pattern();p.entry_mode='BROKEN';self.assertEqual(entry_policy(p)[0],'WATCHLIST')
    def test_nontext_mode_cannot_self_confirm(self):
        p=pattern();p.entry_mode=True;self.assertEqual(entry_policy(p)[0],'WATCHLIST')
    def test_unknown_type_cannot_explicitly_confirm(self):
        p=pattern();p.ptype=NS(value='UNKNOWN');p.entry_mode='CONFIRMED_MARKET'
        self.assertEqual(entry_policy(p)[0],'WATCHLIST')
    def test_malformed_name_diagnostic_is_json_safe(self):
        p=pattern();p.name=float('nan');c,w=partition_entry_candidates({'M1':[p]})
        self.assertEqual(c['M1'],[]);json.dumps(w,allow_nan=False)
    def test_wrong_batch_shape_is_typed_error(self):
        with self.assertRaises(ValueError):partition_entry_candidates([])

    def test_valid_explicit_modes_preserved(self):
        for mode in ('CONFIRMED_MARKET','TRIGGERED_MARKET'):
            with self.subTest(mode=mode):
                p=pattern();p.entry_mode=mode;self.assertEqual(entry_policy(p)[0],'CONFIRMED_MARKET')
    def test_explicit_watchlist_cannot_be_overridden_by_name(self):
        for mode in ('SETUP_ONLY','WATCHLIST','LIMIT_RETEST'):
            with self.subTest(mode=mode):
                p=pattern();p.entry_mode=mode;self.assertEqual(entry_policy(p)[0],'WATCHLIST')
    def test_default_context_stays_watchlist(self):
        p=pattern();p.ptype=PatternType.BTC_FLOW;p.name='BTC ETF Bias';self.assertEqual(entry_policy(p)[0],'WATCHLIST')
    def test_known_playbook_confirmation_preserved(self):
        p=pattern();p.name='PB: rejection';p.ptype=PatternType.SMC;self.assertEqual(entry_policy(p)[0],'CONFIRMED_MARKET')

class ResearchSelectionTests(unittest.TestCase):
    def choose(self,**changes):
        p=NS(signal='BUY',confidence=82.,name='probe',entry=100.,stop_loss=98.,take_profit=106.);p.__dict__.update(changes)
        engine=EventBacktester(BacktestConfig(min_confidence=0));return engine._select([p],NOW),engine
    def test_overflow_confidence_skipped_not_crash(self):self.assertIsNone(self.choose(confidence=10**400)[0][0])
    def test_zero_confidence_not_promoted_in_research(self):self.assertIsNone(self.choose(confidence=0)[0][0])
    def test_numeric_string_confidence_rejected(self):self.assertIsNone(self.choose(confidence='82')[0][0])
    def test_string_price_rejected(self):self.assertIsNone(self.choose(entry='100')[0][0])
    def test_custom_calibration_overflow_is_rejected(self):
        e=EventBacktester(BacktestConfig(min_confidence=0),NS(predict=lambda confidence:10**400));e._calibration_cutoff=NOW
        p=NS(signal='BUY',confidence=82.,name='probe',entry=100.,stop_loss=98.,take_profit=106.)
        self.assertIsNone(e._select([p],NOW)[0]);self.assertEqual(e.rejections['invalid_calibration'],1)

    def test_valid_research_candidate_remains_selected(self):
        (item,calibration),e=self.choose();self.assertIsNotNone(item);self.assertIsNone(calibration)
        self.assertEqual(e.rejections['invalid_confidence'],0)
    def test_valid_zero_custom_probability_remains_valid(self):
        e=EventBacktester(BacktestConfig(min_confidence=0),NS(predict=lambda confidence:0.));e._calibration_cutoff=NOW
        p=NS(signal='BUY',confidence=82.,name='probe',entry=100.,stop_loss=98.,take_profit=106.)
        selected,prob=e._select([p],NOW);self.assertIsNotNone(selected);self.assertEqual(prob,0.)
