import json
import tempfile
import unittest
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from types import SimpleNamespace as NS
from dataclasses import replace
from unittest.mock import patch
from patterns import Pattern, PatternType, Direction
from strategy_voter import vote
from signal_filter import (compute_mtf_confluence, recalibrate_confidence_detailed,
                           SignalFilter, SignalDedup, in_killzone)
from portfolio_risk import PortfolioRiskGuard, PortfolioRiskConfig, session_name
from trade_ledger import TradeLedger
from mtf_engine import MTFDecisionFunction

NOW=datetime(2026,1,1,8,tzinfo=timezone.utc)
class NoOffset(tzinfo):
    def utcoffset(self, dt): return None

def p(ptype=PatternType.SMC,confidence=80,direction=Direction.BULLISH):
    return Pattern('Engulfing probe',ptype,direction,confidence,'M15',NOW,100.,99.,102.,'probe',setup_atr=1.)

class VotingTests(unittest.TestCase):
    def test_zero_confidence_cannot_supply_second_group(self):
        r=vote({'M15':[p(),p(PatternType.VOLUME,0)]});self.assertEqual(r.side,'WAIT');self.assertEqual(r.agreeing_groups,1)
    def test_boolean_confidence_cannot_supply_group(self):
        self.assertEqual(vote({'M15':[p(),p(PatternType.VOLUME,True)]}).side,'WAIT')
    def test_string_confidence_cannot_supply_group(self):
        self.assertEqual(vote({'M15':[p(),p(PatternType.VOLUME,'80')]}).side,'WAIT')
    def test_unknown_type_cannot_supply_group(self):
        bad=p();bad.ptype=NS(value='UNREGISTERED')
        self.assertEqual(vote({'M15':[p(),bad]}).side,'WAIT')
    def test_oversized_confidence_skipped(self):
        self.assertEqual(vote({'M15':[p(),p(PatternType.VOLUME,10**400)]}).side,'WAIT')
    def test_missing_signal_metadata_skipped(self):
        self.assertEqual(vote({'M15':[object(),p()]}).side,'WAIT')
    def test_unhashable_side_skipped(self):
        self.assertEqual(vote({'M15':[NS(signal=[],ptype=NS(value='VOLUME'),confidence=80),p()]}).side,'WAIT')
    def test_wrong_results_shape_typed_error(self):
        with self.assertRaises(ValueError):vote([])
    def test_wrong_pattern_collection_typed_error(self):
        with self.assertRaises(ValueError):vote({'M15':None})
    def test_oversized_min_groups_typed_error(self):
        with self.assertRaises(ValueError):vote({},10**400)
    def test_confluence_excludes_zero_and_nonfinite_counts(self):
        r=compute_mtf_confluence({'M15':[p(),p(PatternType.VOLUME,0),p(PatternType.CANDLE,float('nan'))]},{'bias':'NEUTRAL','strength':0})
        self.assertEqual(r['buy'],1);self.assertEqual(r['agreeing_groups'],1)
    def test_confluence_invalid_string_does_not_crash_or_vote(self):
        r=compute_mtf_confluence({'M15':[p(),p(PatternType.VOLUME,'bad')]},{'bias':'NEUTRAL','strength':0});self.assertEqual(r['buy'],1)
    def test_duplicate_group_counts_once(self):
        r=vote({'M15':[p(),p(PatternType.CHART,90)],'H1':[p(PatternType.VOLUME)]})
        self.assertEqual(r.side,'BUY');self.assertEqual(r.agreeing_groups,2)
    def test_valid_opposition_still_blocks(self):
        r=vote({'M15':[p(),p(PatternType.VOLUME),p(PatternType.SMC,90,Direction.BEARISH),p(PatternType.VOLUME,90,Direction.BEARISH)]})
        self.assertEqual(r.side,'WAIT');self.assertTrue(r.conflict)

    def test_invalid_only_evidence_is_json_safe_wait(self):
        result=vote({'M15':[p(confidence=float('nan')),p(confidence=0)]})
        self.assertEqual(result.side,'WAIT');self.assertEqual(result.groups,{'BUY':{},'SELL':{}})
        json.dumps(result.__dict__,allow_nan=False)
    def test_type_taxonomy_has_no_unregistered_pattern_enums(self):
        from strategy_voter import GROUPS
        self.assertEqual(set(GROUPS),{v.value for v in PatternType})
    def test_invalid_candidates_do_not_hide_valid_two_groups(self):
        r=vote({'M15':[object(),p(),p(PatternType.VOLUME),p(confidence='bad')]})
        self.assertEqual(r.side,'BUY');self.assertEqual(r.agreeing_groups,2)

class FilterTests(unittest.TestCase):
    def score(self,item=None,htf=None,regime=None,active=False):
        return recalibrate_confidence_detailed(item or p(),htf or {'bias':'NEUTRAL','strength':0},regime or {'name':'NEUTRAL'},active,'London Open')
    def assert_block(self,result):self.assertEqual(result[:2],(0.,'X'));self.assertIn('BLOCKED',result[2])
    def test_zero_base_score_not_promoted(self):self.assert_block(self.score(p(confidence=0)))
    def test_boolean_base_score_rejected(self):self.assert_block(self.score(p(confidence=True)))
    def test_string_base_score_rejected(self):self.assert_block(self.score(p(confidence='80')))
    def test_oversized_base_score_blocks(self):self.assert_block(self.score(p(confidence=10**400)))
    def test_unknown_htf_bias_blocks(self):self.assert_block(self.score(htf={'bias':'BUL','strength':8}))
    def test_out_of_range_htf_strength_blocks(self):self.assert_block(self.score(htf={'bias':'BULL','strength':11}))
    def test_unknown_regime_blocks(self):self.assert_block(self.score(regime={'name':'BROKEN'}))
    def test_truthy_nonboolean_session_blocks(self):self.assert_block(self.score(active='false'))
    def test_wrong_side_target_blocks(self):
        item=p();item.take_profit=98.;self.assert_block(self.score(item))
    def test_filter_boolean_threshold_rejected(self):
        with self.assertRaises(ValueError):SignalFilter(min_confidence=True)
    def test_filter_oversized_threshold_typed_error(self):
        with self.assertRaises(ValueError):SignalFilter(min_confidence=10**400)
    def test_dedup_oversized_window_typed_error(self):
        with self.assertRaises(ValueError):SignalDedup(10**400)
    def test_false_aware_killzone_rejected(self):
        with self.assertRaises(ValueError):in_killzone(NOW.replace(tzinfo=NoOffset()))
    def test_false_aware_dedup_rejected(self):
        with self.assertRaises(ValueError):SignalDedup().register(p(),NOW.replace(tzinfo=NoOffset()))
    def test_filter_process_skips_malformed_geometry(self):
        item=p();item.take_profit=98.
        out,*_=SignalFilter(min_confidence=0,min_grade='D').process({'M15':[item]}, {},as_of=NOW,apply_dedup=False)
        self.assertEqual(out['M15'],[])

    def test_valid_aligned_score_preserves_correlation_cap(self):
        score,grade,reason,components=self.score(htf={'bias':'BULL','strength':7},regime={'name':'TRENDING_UP'})
        self.assertEqual(reason,'');self.assertGreater(score,80);self.assertEqual(grade,'A')
        self.assertEqual(components['regime'],0)
    def test_actual_opposing_htf_still_blocks(self):
        self.assert_block(self.score(htf={'bias':'BEAR','strength':7}))
    def test_valid_sell_geometry_keeps_directional_score(self):
        item=p(direction=Direction.BEARISH);item.stop_loss=101.;item.take_profit=98.
        self.assertEqual(self.score(item,htf={'bias':'BEAR','strength':7})[2],'')
    def test_filter_valid_process_preserves_source_and_levels(self):
        item=p();before=item.__dict__.copy()
        out,*_=SignalFilter(min_confidence=0,min_grade='D').process({'M15':[item]}, {},as_of=NOW,apply_dedup=False)
        self.assertEqual(len(out['M15']),1);self.assertIsNot(out['M15'][0],item)
        self.assertEqual(item.__dict__,before);self.assertEqual((out['M15'][0].stop_loss,out['M15'][0].take_profit),(99.,102.))
    def test_tuple_pattern_collection_supported(self):
        self.assertEqual(vote({'M15':(p(),p(PatternType.VOLUME))}).side,'BUY')
    def test_malformed_direction_skipped_without_abort(self):
        item=p();item.direction=[]
        out,*_=SignalFilter(min_confidence=0,min_grade='D').process({'M15':[item,p()]}, {},as_of=NOW,apply_dedup=False)
        self.assertEqual(len(out['M15']),1)
    def test_false_aware_dedup_check_rejected(self):
        with self.assertRaises(ValueError):SignalDedup().is_duplicate(p(),NOW.replace(tzinfo=NoOffset()))
    def test_mtf_boolean_threshold_rejected_at_construction(self):
        with self.assertRaises(ValueError):MTFDecisionFunction({},min_confidence=True)
    def test_mtf_oversized_threshold_typed_error(self):
        with self.assertRaises(ValueError):MTFDecisionFunction({},min_confidence=10**400)
    def test_mtf_missing_timeframe_collection_typed_error(self):
        with self.assertRaises(ValueError):MTFDecisionFunction({},scan_timeframes=None)

class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=TradeLedger(Path(self.tmp.name)/'l.db');self.addCleanup(self.ledger.close)
        self.plan=NS(approved=True,risk_pct=.5)
    def evaluate(self,cfg=None,plan=None):return PortfolioRiskGuard(self.ledger,cfg).evaluate(plan or self.plan,NOW)
    def test_oversized_numeric_config_fails_closed(self):
        self.assertFalse(self.evaluate(replace(PortfolioRiskConfig(),max_open_risk_pct=10**400)).allowed)
    def test_unrepresentable_cooldown_blocks_without_trades(self):
        self.assertFalse(self.evaluate(replace(PortfolioRiskConfig(),loss_cooldown_hours=1e308)).allowed)
    def test_underflow_cooldown_not_silently_zero(self):
        self.assertFalse(self.evaluate(replace(PortfolioRiskConfig(),loss_cooldown_hours=1e-300)).allowed)
    def test_oversized_plan_risk_fails_closed(self):
        self.assertFalse(self.evaluate(plan=NS(approved=True,risk_pct=10**400)).allowed)
    def test_wrong_config_object_fails_closed(self):self.assertFalse(self.evaluate(object()).allowed)
    def test_false_config_not_defaulted(self):self.assertFalse(self.evaluate(False).allowed)
    def test_naive_session_time_rejected(self):
        with self.assertRaises(ValueError):session_name(NOW.replace(tzinfo=None))
    def test_invalid_config_prevents_paper_admission(self):
        guard=PortfolioRiskGuard(self.ledger,replace(PortfolioRiskConfig(),loss_cooldown_hours=1e308))
        entry_check=NS()
        with patch.object(guard.ledger,'open_paper_trade',side_effect=AssertionError('unexpected insertion')):
            trade,decision=guard.admit_paper_trade('missing','BTCUSD',p(),self.plan,entry_check=lambda:(_ for _ in ()).throw(AssertionError('unexpected entry check')))
        self.assertIsNone(trade);self.assertFalse(decision.allowed);self.assertFalse(self.ledger.db.in_transaction)
    def test_invalid_config_diagnostics_are_json_safe(self):
        r=self.evaluate(replace(PortfolioRiskConfig(),max_open_risk_pct=10**400))
        json.dumps(r.__dict__,allow_nan=False);self.assertFalse(r.allowed)
    def test_session_uses_utc_not_display_zone(self):
        from datetime import timedelta
        self.assertEqual(session_name(NOW),session_name(NOW.astimezone(timezone(timedelta(hours=5)))))
    def test_valid_zero_cooldown_stays_supported(self):self.assertTrue(self.evaluate(replace(PortfolioRiskConfig(),loss_cooldown_hours=0)).allowed)
