"""Actual packaged GUI methods; Tk imports replaced, no native UI or broker."""
import copy,unittest,logging
from pathlib import Path
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace as NS
from unittest.mock import patch
from headless_gui_v3_9_85 import dashboard,inputs,observe,Widget
ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,15,12,tzinfo=timezone.utc)

class DesktopStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=inputs(ROOT,NOW)
    def setUp(self):
        self.clock=[NOW];self.obj,self.env=dashboard(ROOT,self.clock);self.data=copy.deepcopy(self.base);self.obj.update(*self.data);self.obj._refresh()
    def refresh(self,data=None):
        if data is not None:self.obj.update(*data)
        self.obj._refresh();return observe(self.obj)
    def cleared(self,v):
        self.assertEqual(v['price'],'$—');self.assertEqual(v['entry'],'—');self.assertEqual(v['best_name'],'No current setup');self.assertEqual(v['signals'],0);self.assertFalse(v['radar_marker']);self.assertIn('UNAVAILABLE',v['status']);self.assertNotIn('LIVE',v['status'])
    def test_valid_actual_producer_sample_preserves_levels_and_counts(self):
        v=observe(self.obj);self.assertEqual(v['price'],'$100.50');self.assertEqual(v['entry'],'$100.00');self.assertEqual(v['best_name'],'CURRENT_PATTERN_MARKER');self.assertEqual(v['signals'],1);self.assertIn('$10,000.00',v['account']);self.assertTrue(v['radar_marker']);self.assertIn('FRESH QUOTE',v['status']);self.assertIn('display only',v['status'])
    def test_explicit_scanner_failure_clears_current_fields(self):
        v=self.refresh(({}, {}, {}, {}, {'ready':False,'recommended_posture':'test failure'}, {}, {}));self.cleared(v);self.assertEqual(v['account'],'Account unavailable')
    def test_empty_signal_map_clears_best_trade_not_valid_quote(self):
        d=list(self.data);d[1]={};v=self.refresh(d);self.assertEqual(v['entry'],'—');self.assertEqual(v['best_name'],'No current setup');self.assertEqual(v['signals'],0);self.assertEqual(v['price'],'$100.50')
    def test_empty_timeframe_list_clears_best_trade(self):
        d=list(self.data);d[1]={'M15':[]};v=self.refresh(d);self.assertEqual(v['entry'],'—');self.assertEqual(v['signals'],0)
    def test_empty_account_is_not_previous_account(self):
        d=list(self.data);d[2]={};self.refresh(d);self.assertEqual(self.obj._account,{});self.assertEqual(self.obj.lbl_acc.text,'Account unavailable')
    def test_none_account_invalidates_previous_account(self):
        d=list(self.data);d[2]=None;self.refresh(d);self.assertEqual(self.obj._account,{});self.assertEqual(self.obj.lbl_acc.text,'Account unavailable')
    def test_account_zero_is_preserved(self):
        d=list(self.data);d[2]={'equity':0,'profit':0,'free_margin':0};self.refresh(d);self.assertIn('$0.00',self.obj.lbl_acc.text)
    def test_bad_account_numbers_are_not_coerced(self):
        for v in (None,True,'100',float('nan'),float('inf')):
            d=copy.deepcopy(list(self.data));d[2]['equity']=v
            with self.assertLogs(self.env['_LOG'],level='ERROR'):state=self.refresh(d)
            self.cleared(state)
    def test_stale_quote_clears_without_new_scanner_update(self):
        self.clock[0]=NOW+timedelta(seconds=31);self.cleared(self.refresh())
    def test_quote_age_boundary_not_widened(self):
        self.clock[0]=NOW+timedelta(seconds=30);v=self.refresh();self.assertIn('FRESH QUOTE',v['status']);self.assertEqual(v['signals'],1)
        self.clock[0]+=timedelta(microseconds=1);self.cleared(self.refresh())
    def test_overly_future_quote_clears(self):
        d=list(self.data);d[0]=dict(d[0],time=NOW+timedelta(seconds=3));self.cleared(self.refresh(d))
    def test_naive_quote_time_clears(self):
        d=list(self.data);d[0]=dict(d[0],time=NOW.replace(tzinfo=None));self.cleared(self.refresh(d))
    def test_missing_quote_time_cannot_be_live(self):
        d=list(self.data);d[0]=dict(d[0]);del d[0]['time'];self.cleared(self.refresh(d))
    def test_bad_bid_ask_and_spread_are_rejected(self):
        for fields in ({'bid':True},{'ask':99.},{'spread':0.}):
            d=list(self.data);d[0]=dict(d[0],**fields);self.cleared(self.refresh(d))
    def test_denied_analysis_blocks_current_recommendation_even_with_fresh_quote(self):
        d=copy.deepcopy(list(self.data));d[4]['ready']=False;self.cleared(self.refresh(d))
    def test_truthy_analysis_flags_not_authorized(self):
        for flag in ('true',1,None):
            d=copy.deepcopy(list(self.data));d[4]['ready']=flag;self.cleared(self.refresh(d))
    def test_stale_primary_analysis_blocks_current_signal_fields(self):
        d=copy.deepcopy(list(self.data));d[4]['generated_utc']=(NOW-timedelta(seconds=31)).isoformat();self.cleared(self.refresh(d))
    def test_empty_legacy_primary_context_is_unknown_not_previous_analysis(self):
        d=list(self.data);d[4]={};v=self.refresh(d);self.assertEqual(v['intelligence'],'Analysis unavailable');self.assertIn('FRESH QUOTE',v['status']);self.assertIn('display only',v['status'])
        d=copy.deepcopy(list(self.data))
        for key in ('bias','psychology','market_regime','risk_state','decision_state','public_sources'):d[4].pop(key,None)
        self.refresh(d);self.assertIn('UNAVAILABLE',self.obj.lbl_intel.text);self.assertIn('UNAVAILABLE',self.obj.lbl_psych.text);self.assertIn('Public: unavailable',self.obj.lbl_sources.text);self.assertNotIn('0/7',self.obj.lbl_sources.text)
    def test_empty_optional_maps_do_not_invent_zero_coverage(self):
        d=list(self.data);d[5]={};d[6]={};self.refresh(d);text=self.obj.hist_text.text;self.assertIn('Candle matrix unavailable',text);self.assertIn('Radar unavailable',text);self.assertNotIn('coverage 0%',text);self.assertNotIn('REAL_SAVED_SETUP',text)
    def test_stale_optional_radar_not_shown_as_current_watchlist(self):
        d=copy.deepcopy(list(self.data));d[5]['generated_utc']=(NOW-timedelta(seconds=31)).isoformat();v=self.refresh(d);self.assertFalse(v['radar_marker']);self.assertEqual(v['signals'],1);self.assertIn('Radar unavailable',self.obj.hist_text.text)
    def test_denied_matrix_does_not_invent_zero(self):
        d=copy.deepcopy(list(self.data));d[6]['ready']=False;self.refresh(d);self.assertIn('Candle matrix unavailable',self.obj.hist_text.text);self.assertNotIn('coverage 0%',self.obj.hist_text.text)
    def test_valid_empty_radar_has_recorded_empty_message(self):
        d=copy.deepcopy(list(self.data));d[5]['candidates']=[];self.refresh(d);self.assertIn('No pre-confirmation setups ready.',self.obj.hist_text.text)
    def test_valid_zero_matrix_coverage_remains_zero(self):
        d=copy.deepcopy(list(self.data));d[6]['coverage_pct']=0;self.refresh(d);self.assertIn('coverage 0%',self.obj.hist_text.text)
    def test_old_context_is_cleared_when_no_context_follows(self):
        self.obj.guide_context.config(text='OLD_CONTEXT_MARKER');self.obj._refresh_guidance({},{});self.assertEqual(self.obj.guide_context.text,'Context unavailable')
    def test_unmeasured_price_change_is_not_zero(self):
        self.assertEqual(self.obj.lbl_chg.text,'Change: —');self.assertNotIn('0.00',self.obj.lbl_chg.text)
        source=(ROOT/'gui_dashboard.py').read_text();self.assertNotIn('text="+0.00 (0.00%)"',source);self.assertIn('self.lbl_chg = tk.Label(topbar, text="Change: —"',source);self.assertNotIn('text="Public: 0/7"',source)
    def test_empty_topbar_directly_clears_previous_price(self):
        self.obj._refresh_topbar({},2);self.assertEqual(self.obj.lbl_price.text,'$—');self.assertEqual(self.obj.lbl_spread.text,'Spread: —')
    def test_historical_alerts_survive_invalidation_but_are_labeled_historical(self):
        self.clock[0]=NOW+timedelta(seconds=31);v=self.refresh();self.assertTrue(v['history_marker']);self.assertIn('historical, not current signals',self.obj.hist_text.text);self.assertEqual(v['best_name'],'No current setup')
    def test_recovery_repopulates_only_from_new_healthy_update(self):
        self.clock[0]=NOW+timedelta(seconds=31);self.cleared(self.refresh());d=copy.deepcopy(list(self.data));d[0]['time']=self.clock[0]
        for index in (4,5,6):d[index]['generated_utc']=self.clock[0].isoformat()
        v=self.refresh(d);self.assertEqual(v['signals'],1);self.assertEqual(v['entry'],'$100.00');self.assertIn('FRESH QUOTE',v['status'])
    def test_inputs_and_pattern_values_not_mutated_by_refresh(self):
        before=copy.deepcopy(self.data);self.refresh();self.assertEqual(self.data,before)
    def test_success_and_unavailable_paths_keep_one_scheduled_callback_each(self):
        count=len(self.obj.root.callbacks);self.refresh();self.assertEqual(len(self.obj.root.callbacks),count+1);self.clock[0]=NOW+timedelta(seconds=31);self.refresh();self.assertEqual(len(self.obj.root.callbacks),count+2);self.assertTrue(all(ms==500 for ms,fn in self.obj.root.callbacks))

class DesktopFaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=inputs(ROOT,NOW)
    def setUp(self):
        self.clock=[NOW];self.obj,self.env=dashboard(ROOT,self.clock);self.data=copy.deepcopy(self.base);self.obj.update(*self.data);self.obj._refresh()
    def test_render_exception_is_visible_logged_and_rescheduled(self):
        before=len(self.obj.root.callbacks)
        with patch.object(self.obj,'_refresh_intelligence',side_effect=ValueError('controlled renderer failure')),self.assertLogs(self.env['_LOG'],level='ERROR') as logs:self.obj._refresh()
        v=observe(self.obj);self.assertIn('UNAVAILABLE',v['status']);self.assertEqual(v['entry'],'—');self.assertEqual(v['signals'],0);self.assertFalse(v['radar_marker']);self.assertEqual(v['scheduled'],before+1);self.assertIn('Desktop refresh failed',' '.join(logs.output))
    def test_invalid_intelligence_known_metric_does_not_leave_old_setup(self):
        d=copy.deepcopy(list(self.data));d[4]['confidence']='80';self.obj.update(*d)
        with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._refresh()
        self.assertEqual(self.obj._b_entry.text,'—');self.assertIn('UNAVAILABLE',self.obj.lbl_status.text)
    def test_invalid_radar_metric_clears_live_view(self):
        d=copy.deepcopy(list(self.data));d[5]['candidates'][0]['readiness']=True;self.obj.update(*d)
        with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._refresh()
        self.assertFalse(observe(self.obj)['radar_marker']);self.assertEqual(self.obj._b_entry.text,'—')
    def test_one_broken_label_does_not_prevent_other_fields_from_clearing(self):
        with patch.object(self.obj.lbl_price,'config',side_effect=RuntimeError('widget fault')),self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._clear_live_view('controlled failure',self.obj._history)
        self.assertEqual(self.obj._b_entry.text,'—');self.assertEqual(self.obj.tree.entries,{});self.assertFalse(observe(self.obj)['radar_marker']);self.assertIn('RuntimeError',self.obj._last_view_error['cleanup_failures'])
    def test_signal_tree_enumeration_failure_does_not_preserve_radar_or_entry(self):
        with patch.object(self.obj.tree,'get_children',side_effect=RuntimeError('tree fault')),self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._clear_live_view('controlled failure',self.obj._history)
        self.assertEqual(self.obj._b_entry.text,'—');self.assertFalse(observe(self.obj)['radar_marker']);self.assertIn('UNAVAILABLE',self.obj.lbl_status.text)
    def test_bad_history_row_always_restores_read_only_text_state(self):
        bad=NS(timestamp=NOW,direction=None,signal='BUY',timeframe='M15',name='bad',entry=None,stop_loss=99.,take_profit=102.,notes='bad')
        with self.assertRaises(TypeError):self.obj._refresh_history([bad],self.data[5],self.data[6])
        self.assertEqual(self.obj.hist_text.props['state'],'disabled')
    def test_snapshot_conversion_error_does_not_keep_old_current_fields(self):
        self.obj._radar=1
        with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj._refresh()
        self.assertEqual(self.obj._b_entry.text,'—');self.assertEqual(self.obj.lbl_price.text,'$—');self.assertIn('UNAVAILABLE',self.obj.lbl_status.text)
    def test_status_method_independently_rechecks_quote(self):
        self.clock[0]=NOW+timedelta(seconds=31);self.obj._refresh_status(self.data[0]);self.assertIn('UNAVAILABLE',self.obj.lbl_status.text);self.assertNotIn('LIVE',self.obj.lbl_status.text)
    def test_gui_keeps_using_shared_unchanged_safety_and_type_validators(self):
        s=(ROOT/'gui_dashboard.py').read_text();self.assertIn('from live_safety import validate_live_quote, evidence_freshness',s);self.assertIn('from console_packets import validate_intelligence, validate_radar, validate_matrix',s)
    def test_interrupt_is_not_silently_converted_to_render_error(self):
        with patch.object(self.obj,'_refresh_intelligence',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.obj._refresh()
        self.assertGreaterEqual(len(self.obj.root.callbacks),2)
