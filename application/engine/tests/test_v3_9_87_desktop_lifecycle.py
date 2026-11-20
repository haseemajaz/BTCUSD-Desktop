"""Real lifecycle qualifier + packaged refresh/build methods, not native Tk."""
import copy,unittest
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from desktop_fixtures_v3_9_87 import fresh_data,dashboard_at,NOW,observe,build,UIWidget
from desktop_eligibility import filter_display_signals
from signal_lifecycle import TIMEFRAME_SECONDS
ROOT=Path(__file__).resolve().parents[1]
class DisplayEligibilityTests(unittest.TestCase):
 def setUp(self):self.data=fresh_data(ROOT);self.p=self.data[1]['M1'][0]
 def check(self,data=None,now=NOW):
  d=self.data if data is None else data;return filter_display_signals(d[1],bid=d[0]['bid'],ask=d[0]['ask'],as_of=now)
 def hidden(self,now=NOW):
  rows,s=self.check(now=now);self.assertEqual(rows['M1'],[]);self.assertEqual(s['withheld'],1);self.assertEqual(s['checked'],0);self.assertEqual(s['legacy_unverified'],0);return s
 def test_real_qualified_buy_is_kept(self):
  rows,s=self.check();self.assertIs(rows['M1'][0],self.p);self.assertEqual(s['checked'],1);self.assertEqual(s['withheld'],0)
 def test_real_qualified_sell_is_kept(self):
  d=fresh_data(ROOT,side='SELL');rows,s=self.check(d);self.assertIs(rows['M1'][0],d[1]['M1'][0]);self.assertEqual(s['checked'],1)
 def test_exact_entry_window_end_remains_inclusive(self):self.assertEqual(self.check(now=NOW+timedelta(seconds=1))[1]['checked'],1)
 def test_microsecond_after_entry_window_is_withheld(self):self.assertEqual(self.hidden(NOW+timedelta(seconds=1,microseconds=1))['rejections'][0]['status'],'MISSED')
 def test_all_eight_existing_timeframe_windows_before_boundary(self):
  for tf,seconds in TIMEFRAME_SECONDS.items():
   with self.subTest(tf=tf):d=fresh_data(ROOT,tf=tf,delay=min(300,max(15,seconds*.25))-1);self.assertEqual(self.check(d)[1]['checked'],1)
 def test_all_eight_existing_timeframe_windows_after_boundary(self):
  for tf,seconds in TIMEFRAME_SECONDS.items():
   with self.subTest(tf=tf):d=fresh_data(ROOT,tf=tf,delay=min(300,max(15,seconds*.25))-1);rows,s=self.check(d,NOW+timedelta(seconds=2));self.assertEqual(rows[tf],[]);self.assertEqual(s['withheld'],1)
 def test_future_confirmation_is_not_current(self):self.p.timestamp=NOW;self.assertEqual(self.hidden()['rejections'][0]['status'],'NOT_CLOSED')
 def test_naive_confirmation_timestamp_is_withheld(self):self.p.timestamp=self.p.timestamp.replace(tzinfo=None);self.hidden()
 def test_absent_lifecycle_is_legacy_unverified_not_checked(self):
  del self.p._lifecycle;rows,s=self.check();self.assertIs(rows['M1'][0],self.p);self.assertEqual(s['legacy_unverified'],1);self.assertEqual(s['checked'],0)
 def test_explicit_denial_is_not_legacy_absence(self):self.p._lifecycle['accepted']=False;self.hidden()
 def test_truthy_accepted_flags_are_not_literal_true(self):
  for flag in ('true',1,[],{},[True],None):
   with self.subTest(flag=flag):self.p._lifecycle['accepted']=flag;self.hidden()
 def test_present_malformed_lifecycle_is_not_legacy(self):
  for value in (None,False,True,[],{},'ACTIONABLE'):
   with self.subTest(value=value):self.p._lifecycle=value;self.hidden()
 def test_missing_accepted_flag_is_withheld(self):self.p._lifecycle.pop('accepted');self.hidden()
 def test_non_actionable_status_is_withheld(self):
  for status in ('WATCHLIST','EXPIRED','actionable',None,1):
   with self.subTest(status=status):self.p._lifecycle['status']=status;self.hidden()
 def test_missing_original_setup_is_withheld(self):del self.p._setup_entry;self.hidden()
 def test_invalid_original_setup_is_withheld(self):
  for value in (None,False,'100',0,-1,float('nan'),float('inf')):
   with self.subTest(value=value):self.p._setup_entry=value;self.hidden()
 def test_invalid_price_geometry_is_withheld(self):self.p.stop_loss=100.1;self.hidden()
 def test_executable_price_gap_uses_shared_threshold(self):
  self.data[0]['bid']=100.25;self.data[0]['ask']=100.3;self.assertEqual(self.hidden()['rejections'][0]['status'],'MISSED')
 def test_insufficient_remaining_reward_uses_shared_threshold(self):self.p.take_profit=101.;self.assertEqual(self.hidden()['rejections'][0]['status'],'TOO_LATE')
 def test_explicit_watchlist_policy_is_not_promoted(self):self.p.entry_mode='WATCHLIST';self.hidden()
 def test_bad_confidence_is_withheld_by_real_qualifier(self):
  for value in (True,'80',0,101,None,float('nan'),float('inf')):
   with self.subTest(value=value):self.p.confidence=value;self.hidden()
 def test_batch_timeframe_mismatch_is_withheld(self):self.p.timeframe='M5';self.hidden()
 def test_legacy_batch_mismatch_is_not_promoted(self):del self.p._lifecycle;self.p.timeframe='M5';self.hidden()
 def test_bad_maps_timeframes_and_sequence_shapes_raise(self):
  for rows in (None,[],{'H2':[]},{'M1':None},{'M1':{}},{1:[]}):
   with self.subTest(rows=rows):
    with self.assertRaises(ValueError):filter_display_signals(rows,bid=99.95,ask=100.,as_of=NOW)
 def test_invalid_quote_numbers_do_not_reach_legacy_bypass(self):
  del self.p._lifecycle
  for bid,ask in ((True,100.),(101.,100.),(0,100.),(99.95,float('nan')),(99.95,'100')):
   with self.subTest(bid=bid,ask=ask):
    with self.assertRaises(ValueError):filter_display_signals(self.data[1],bid=bid,ask=ask,as_of=NOW)
 def test_naive_evaluation_clock_is_rejected(self):
  with self.assertRaises(ValueError):self.check(now=NOW.replace(tzinfo=None))
 def test_input_and_claim_are_not_mutated(self):
  before=copy.deepcopy(self.data);self.check();self.assertEqual(self.data,before);self.check(now=NOW+timedelta(seconds=2));self.assertEqual(self.data,before)
 def test_recorded_entry_is_not_rebased_by_display_check(self):self.p.entry=100.05;rows,s=self.check();self.assertEqual(rows['M1'][0].entry,100.05);self.assertEqual(s['checked'],1)
 def test_mixed_qualified_legacy_denied_counts_are_independent(self):
  legacy=copy.deepcopy(self.p);del legacy._lifecycle;denied=copy.deepcopy(self.p);denied._lifecycle['accepted']=False;self.data[1]['M1'] += [legacy,denied];rows,s=self.check();self.assertEqual(rows['M1'],[self.p,legacy]);self.assertEqual((s['checked'],s['legacy_unverified'],s['withheld']),(1,1,1))
 def test_empty_maps_and_empty_sequences_are_actual_empty(self):
  self.data[1]={};self.assertEqual(self.check()[0],{});self.data[1]={'M1':()};self.assertEqual(self.check()[0],{'M1':[]});self.assertEqual(self.check()[1]['withheld'],0)
 def test_exception_from_qualifier_is_not_success(self):
  with patch('desktop_eligibility.qualify_live_pattern',side_effect=ValueError('controlled qualifier failure')):
   with self.assertRaises(ValueError):self.check()
 def test_rejection_diagnostic_does_not_coerce_bad_pattern_name(self):self.p.name=None;self.assertEqual(self.hidden()['rejections'][0]['pattern'],'')

class DesktopLifecycleIntegrationTests(unittest.TestCase):
 def setUp(self):
  self.clock=[NOW];self.obj,self.env=dashboard_at(ROOT,self.clock);self.data=fresh_data(ROOT);self.obj.update(*self.data);self.obj._refresh()
 def test_entry_expiry_clears_rows_levels_bias_and_counts_with_fresh_quote(self):
  self.clock[0]+=timedelta(seconds=2);self.obj._refresh();v=observe(self.obj);self.assertEqual(v['signals'],0);self.assertEqual(v['entry'],'—');self.assertEqual(v['best_name'],'No current setup');self.assertIn('0 total patterns',self.obj.lbl_bias_counts.text);self.assertIn('1 withheld',self.obj.guide_reason.text);self.assertIn('FRESH QUOTE',v['status'])
 def test_entry_expiry_preserves_recorded_historical_event(self):
  self.clock[0]+=timedelta(seconds=2);self.obj._refresh();self.assertEqual(len(self.obj._history),1);self.assertEqual(self.obj._history[0].entry,100.);self.assertIn('historical, not current signals',self.obj.hist_text.text)
 def test_explicit_denial_blocks_old_setup_before_quote_expiry(self):
  self.data[1]['M1'][0]._lifecycle['accepted']=False;self.obj.update(*self.data);self.obj._refresh();self.assertEqual(observe(self.obj)['signals'],0);self.assertIn('1 withheld',self.obj.guide_reason.text)
 def test_metadata_null_does_not_become_unverified_legacy(self):
  self.data[1]['M1'][0]._lifecycle=None;self.obj.update(*self.data);self.obj._refresh();self.assertEqual(observe(self.obj)['signals'],0);self.assertIn('0 legacy/unverified',self.obj.guide_reason.text)
 def test_legacy_row_is_visible_but_explicitly_unverified(self):
  del self.data[1]['M1'][0]._lifecycle;self.obj.update(*self.data);self.obj._refresh();self.assertEqual(observe(self.obj)['entry'],'$100.00');self.assertIn('1 legacy/unverified',self.obj.guide_reason.text);self.assertIn('Not trade authorization',self.obj.guide_reason.text)
 def test_healthy_new_confirmation_recovers_after_expiry(self):
  self.clock[0]+=timedelta(seconds=2);self.obj._refresh();self.obj.update(*fresh_data(ROOT,now=self.clock[0],delay=0));self.obj._refresh();self.assertEqual(observe(self.obj)['signals'],1);self.assertIn('1 lifecycle-checked',self.obj.guide_reason.text)
 def test_display_check_does_not_rewrite_owned_patterns_or_lifecycle(self):
  before=copy.deepcopy(self.obj._scan_res);self.clock[0]+=timedelta(seconds=2);self.obj._refresh();self.assertEqual(self.obj._scan_res,before);self.assertEqual(len(self.obj._scan_res['M1']),1)
 def test_qualifier_exception_uses_existing_whole_view_invalidation(self):
  with patch('desktop_eligibility.qualify_live_pattern',side_effect=ValueError('controlled qualifier failure')):
   with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._refresh()
  self.assertEqual(observe(self.obj)['entry'],'—');self.assertIn('UNAVAILABLE',self.obj.lbl_status.text)
 def test_quote_staleness_still_invalidates_every_current_section(self):
  self.clock[0]+=timedelta(seconds=31);self.obj._refresh();v=observe(self.obj);self.assertEqual(v['price'],'$—');self.assertEqual(v['signals'],0);self.assertFalse(v['radar_marker']);self.assertIn('UNAVAILABLE',v['status'])
 def test_full_builder_completes_guidance_and_status_sections(self):
  obj,_=build(ROOT,[NOW]);self.assertEqual(len(obj.root.children),6);self.assertTrue(all(hasattr(obj,n) for n in ('tree','guide_context','best_frame','hist_text','lbl_status','notes_var')))
 def test_constructed_confidence_heading_says_score_not_percent(self):
  obj,_=build(ROOT,[NOW]);self.assertEqual(obj.tree.props['headings']['conf']['text'],'Score')
 def test_constructed_labels_do_not_claim_best_trade_right_now(self):
  obj,_=build(ROOT,[NOW]);labels=[]
  def visit(w):
   labels.append(w.text)
   for child in w.children:visit(child)
  visit(obj.root);self.assertNotIn('BEST TRADE RIGHT NOW',labels);self.assertIn('RECORDED TOP SETUP — not order advice',labels)
 def test_selected_row_details_do_not_double_currency_symbols(self):
  obj,_=build(ROOT,[NOW]);obj._refresh_signals(self.data[1]);key=obj.tree.get_children()[0];obj.tree.selected=(key,);obj._on_select(None);self.assertIn('Entry $100.00',obj.notes_var.text);self.assertNotIn('$$',obj.notes_var.text);self.assertIn('Not trade authorization',obj.notes_var.text)
 def test_redraw_clears_previous_selected_details(self):
  obj,_=build(ROOT,[NOW]);obj.notes_var.set('OLD_SELECTED_LEVELS');obj._refresh_signals({});self.assertNotIn('OLD_SELECTED_LEVELS',obj.notes_var.text);self.assertIn('No current selection',obj.notes_var.text)
 def test_invalidation_clears_previous_selected_details(self):
  obj,_=build(ROOT,[NOW]);obj.notes_var.set('OLD_SELECTED_LEVELS');obj._clear_live_view('controlled failure');self.assertIn('No current selection',obj.notes_var.text);self.assertEqual(obj.hist_text.props['state'],'disabled')
 def test_missing_selected_row_is_safe_unknown_not_old_details(self):
  obj,_=build(ROOT,[NOW]);obj.notes_var.set('OLD_SELECTED_LEVELS');obj.tree.selected=('removed',);obj._on_select(None);self.assertIn('No current selection',obj.notes_var.text)
  obj.tree.entries['short']={'values':('BUY','M1')};obj.tree.selected=('short',);obj.notes_var.set('OLD_SELECTED_LEVELS');obj._on_select(None);self.assertIn('No current selection',obj.notes_var.text)

if __name__=='__main__':unittest.main()
