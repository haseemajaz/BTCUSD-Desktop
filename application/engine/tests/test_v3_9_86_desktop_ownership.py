"""Packaged GUI ownership/commit tests with retained Tk widget doubles."""
import copy,threading,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from headless_gui_v3_9_85 import dashboard,inputs,observe
from patterns import MarketContext
ROOT=Path(__file__).resolve().parents[1];NOW=datetime(2026,10,15,12,tzinfo=timezone.utc)

class DesktopOwnershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=inputs(ROOT,NOW)
    def setUp(self):
        self.obj,self.env=dashboard(ROOT,[NOW]);self.data=copy.deepcopy(list(self.base));self.obj.update(*self.data);self.obj._refresh()
    def refresh(self):self.obj._refresh();return observe(self.obj)
    def assert_rejected(self):
        self.assertTrue(self.obj._input_error);self.assertEqual(self.obj._tick,{});self.assertEqual(self.obj._scan_res,{});self.assertEqual(self.obj._account,{});self.assertEqual(self.obj._ctx_map,{});self.assertEqual(self.obj._radar,{});self.assertEqual(self.obj._candle_matrix,{});self.assertIs(self.obj._intelligence['ready'],False)
        v=self.refresh();self.assertIn('UNAVAILABLE',v['status']);self.assertIn('Input update rejected:',v['status']);self.assertEqual(v['price'],'$—');self.assertEqual(v['entry'],'—');self.assertEqual(v['signals'],0);self.assertFalse(v['radar_marker'])
    def rejected(self,data):
        count=self.obj._scan_count
        with self.assertLogs(self.env['_LOG'],level='ERROR'):self.assertIsNone(self.obj.update(*data))
        self.assertEqual(self.obj._scan_count,count+1);self.assert_rejected()
    def test_tick_mutation_does_not_change_published_quote(self):
        self.data[0].update(mid=777.,bid=776.5,ask=777.5);self.assertEqual(self.refresh()['price'],'$100.50')
    def test_account_mutation_does_not_change_published_equity(self):
        self.data[2]['equity']=777.;self.assertIn('$10,000.00',self.refresh()['account'])
    def test_pattern_mutation_does_not_change_current_or_history(self):
        p=self.data[1]['M15'][0];p.entry=777.;p.name='MUTATED';v=self.refresh();self.assertEqual(v['entry'],'$100.00');self.assertEqual(v['best_name'],'CURRENT_PATTERN_MARKER');self.assertEqual(self.obj._history[0].entry,100.)
    def test_mutable_pattern_levels_are_detached(self):
        self.data[1]['M15'][0].key_levels.append({'level':[99.]});self.obj.update(*self.data);self.data[1]['M15'][0].key_levels[0]['level'][0]=777.
        self.assertEqual(self.obj._scan_res['M15'][0].key_levels[0]['level'],[99.]);self.assertEqual(self.obj._history[0].key_levels,[])
    def test_signal_list_mutation_does_not_remove_owned_patterns(self):
        self.data[1]['M15'].clear();self.assertEqual(self.refresh()['signals'],1)
    def test_signal_map_mutation_does_not_remove_owned_timeframes(self):
        self.data[1].clear();self.assertEqual(self.refresh()['signals'],1)
    def test_context_object_mutation_does_not_change_guidance(self):
        ctx=MarketContext();ctx.grade='A';ctx.entry_advice='OWNED_CONTEXT';self.data[3]['M15']=ctx;self.obj.update(*self.data);ctx.entry_advice='MUTATED_CONTEXT';self.refresh();self.assertIn('OWNED_CONTEXT',self.obj.guide_context.text);self.assertNotIn('MUTATED_CONTEXT',self.obj.guide_context.text)
    def test_primary_nested_packet_mutation_does_not_change_owner(self):
        self.data[4]['reasons']=['ORIGINAL'];self.obj.update(*self.data);self.data[4]['reasons'][0]='MUTATED';self.assertEqual(self.obj._intelligence['reasons'],['ORIGINAL'])
    def test_radar_nested_packet_mutation_does_not_change_view(self):
        self.data[5]['candidates'][0]['setup']='MUTATED_RADAR';self.refresh();self.assertNotIn('MUTATED_RADAR',self.obj.hist_text.text);self.assertIn('REAL_SAVED_SETUP',self.obj.hist_text.text)
    def test_matrix_nested_packet_mutation_does_not_change_owner(self):
        key=next(iter(self.data[6]['frames']));old=self.obj._candle_matrix['frames'][key]['score'];self.data[6]['frames'][key]['score']=777.;self.assertEqual(self.obj._candle_matrix['frames'][key]['score'],old)
    def test_all_packets_and_nested_signal_are_distinct_from_caller(self):
        for owner,source in zip((self.obj._tick,self.obj._scan_res,self.obj._account,self.obj._ctx_map,self.obj._intelligence,self.obj._radar,self.obj._candle_matrix),self.data,strict=True):self.assertIsNot(owner,source)
        self.assertIsNot(self.obj._scan_res['M15'][0],self.data[1]['M15'][0])
    def test_update_does_not_mutate_caller_objects(self):
        before=copy.deepcopy(self.data);self.obj.update(*self.data);self.assertEqual(self.data,before)
    def test_none_optional_packets_are_normalized_without_positive_defaults(self):
        self.assertIsNone(self.obj.update(self.data[0],self.data[1]));self.assertEqual(self.obj._account,{});self.assertEqual(self.obj._intelligence,{});self.assertEqual(self.refresh()['intelligence'],'Analysis unavailable')
    def test_empty_signal_map_is_valid_update(self):
        d=list(self.data);d[1]={};self.obj.update(*d);self.assertIsNone(self.obj._input_error);self.assertEqual(self.refresh()['signals'],0)
    def test_tuple_signal_sequence_is_supported(self):
        d=list(self.data);d[1]={'M15':tuple(d[1]['M15'])};self.obj.update(*d);self.assertEqual(self.refresh()['signals'],1)
    def test_genuine_zero_account_is_preserved(self):
        d=list(self.data);d[2]={'equity':0.,'profit':0.,'free_margin':0.};self.obj.update(*d);self.assertIn('$0.00',self.refresh()['account'])
    def test_same_name_new_values_do_not_rewrite_first_history_event(self):
        self.data[1]['M15'][0].entry=101.;self.obj.update(*self.data);self.assertEqual(self.refresh()['entry'],'$101.00');self.assertEqual(len(self.obj._history),1);self.assertEqual(self.obj._history[0].entry,100.)
    def test_current_owner_mutation_cannot_rewrite_history(self):
        self.obj._scan_res['M15'][0].entry=777.;self.assertEqual(self.obj._history[0].entry,100.)
    def test_distinct_history_events_are_detached_and_ordered(self):
        self.data[1]['M15'][0].name='SECOND';self.obj.update(*self.data);self.data[1]['M15'][0].entry=777.;self.assertEqual([p.name for p in self.obj._history],['SECOND','CURRENT_PATTERN_MARKER']);self.assertEqual(self.obj._history[0].entry,100.)
    def test_history_capacity_remains_100(self):
        for i in range(105):self.data[1]['M15'][0].name=f'SYNTHETIC_{i}';self.obj.update(*self.data)
        self.assertEqual(len(self.obj._history),100);self.assertEqual(self.obj._history[0].name,'SYNTHETIC_104');self.assertEqual(self.obj._history[-1].name,'SYNTHETIC_5')
    def test_renderer_cannot_mutate_owned_signal_or_history(self):
        original=self.obj._refresh_signals
        def mutate(rows):rows['M15'][0].entry=777.;original(rows)
        self.obj._refresh_signals=mutate;self.refresh();self.assertEqual(self.obj._scan_res['M15'][0].entry,100.);self.assertEqual(self.obj._history[0].entry,100.)
    def test_renderer_cannot_mutate_owned_radar_or_matrix(self):
        original=self.obj._refresh_history;frame=next(iter(self.obj._candle_matrix['frames']));score=self.obj._candle_matrix['frames'][frame]['score']
        def mutate(history,radar,matrix):radar['candidates'][0]['setup']='RENDERER_MUTATED';matrix['frames'][frame]['score']=77.;original(history,radar,matrix)
        self.obj._refresh_history=mutate;self.refresh();self.assertEqual(self.obj._radar['candidates'][0]['setup'],'REAL_SAVED_SETUP');self.assertEqual(self.obj._candle_matrix['frames'][frame]['score'],score)
    def test_renderer_cannot_mutate_owned_history(self):
        original=self.obj._refresh_history
        def mutate(history,radar,matrix):history[0].entry=777.;original(history,radar,matrix)
        self.obj._refresh_history=mutate;self.refresh();self.assertEqual(self.obj._history[0].entry,100.);self.assertEqual(self.obj._scan_res['M15'][0].entry,100.)
    def test_rejected_tick_shapes_fail_closed(self):
        for value in (None,[],False,'tick'):
            with self.subTest(value=value):d=list(self.data);d[0]=value;self.rejected(d)
    def test_rejected_signal_maps_fail_closed(self):
        for value in (None,[],False,'signals'):
            with self.subTest(value=value):d=list(self.data);d[1]=value;self.rejected(d)
    def test_rejected_signal_sequence_shapes_fail_closed(self):
        for value in (None,{},'signal',False):
            with self.subTest(value=value):d=list(self.data);d[1]={'M15':value};self.rejected(d)
    def test_rejected_optional_packet_shapes_are_not_empty_defaults(self):
        for index in range(2,7):
            for value in (False,0,[],['x'],'packet'):
                with self.subTest(index=index,value=value):d=list(self.data);d[index]=value;self.rejected(d)
    def test_rejected_pattern_types_fail_closed_before_commit(self):
        for value in (None,{},object(),'pattern'):
            with self.subTest(value=type(value).__name__):d=list(self.data);d[1]={'M15':[value]};self.rejected(d)
    def test_rejected_timeframe_key_shapes_fail_closed(self):
        for key in (None,1,''):
            with self.subTest(key=key):d=list(self.data);d[1]={key:d[1]['M15']};self.rejected(d)
    def test_late_ranking_failure_does_not_publish_partial_update(self):
        d=copy.deepcopy(self.data);p=copy.deepcopy(d[1]['M15'][0]);p.name='BAD';p.confidence=None;d[1]['M15'].append(p);d[0]['mid']=777.;self.rejected(d)
    def test_ingress_deepcopy_failure_publishes_unavailable(self):
        with patch.object(self.env['copy'],'deepcopy',side_effect=ValueError('controlled copy failure')):
            with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj.update(*self.data)
        self.assert_rejected()
    def test_history_detach_failure_publishes_no_partial_state(self):
        original=copy.deepcopy;d=copy.deepcopy(self.data);d[1]['M15'][0].name='SECOND';calls=[]
        def fail_second(value):
            calls.append(value)
            if len(calls)==2:raise ValueError('controlled history detach failure')
            return original(value)
        with patch.object(self.env['copy'],'deepcopy',side_effect=fail_second):
            with self.assertLogs(self.env['_LOG'],level='ERROR'):self.obj.update(*d)
        self.assertEqual(self.obj._history[0].name,'CURRENT_PATTERN_MARKER');self.assert_rejected()
    def test_rejected_update_keeps_only_detached_historical_events(self):
        d=list(self.data);d[1]={'M15':None};self.rejected(d);self.data[1]['M15'][0].entry=777.;self.assertEqual(self.obj._history[0].entry,100.);self.assertIn('historical, not current signals',self.obj.hist_text.text)
    def test_healthy_update_recovers_after_rejection(self):
        d=list(self.data);d[1]={'M15':None};self.rejected(d);self.obj.update(*self.data);self.assertIsNone(self.obj._input_error);self.assertEqual(self.refresh()['entry'],'$100.00')
    def test_keyboard_interrupt_does_not_commit_candidate(self):
        before=self.obj._scan_count
        with patch.object(self.env['copy'],'deepcopy',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.obj.update(*self.data)
        self.assertEqual(self.obj._scan_count,before);self.assertEqual(self.refresh()['entry'],'$100.00')
    def test_render_snapshot_copy_failure_clears_current_view(self):
        with patch.object(self.env['copy'],'deepcopy',side_effect=ValueError('controlled frame copy failure')):
            with self.assertLogs(self.env['_LOG'],level='ERROR'):v=self.refresh()
        self.assertEqual(v['price'],'$—');self.assertEqual(v['entry'],'—');self.assertIn('UNAVAILABLE',v['status']);self.assertEqual(self.obj._scan_res['M15'][0].entry,100.)
    def test_update_is_serialized_before_preparation(self):
        entered=threading.Event();done=threading.Event();failures=[]
        def run():
            entered.set()
            try:self.obj.update(*self.data)
            except BaseException as exc:failures.append(type(exc).__name__)
            finally:done.set()
        with self.obj._lock:
            t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(2));self.assertFalse(done.wait(.05))
        t.join(3);self.assertFalse(t.is_alive());self.assertEqual(failures,[]);self.assertEqual(self.refresh()['signals'],1)
    def test_render_uses_detached_frame_while_new_update_commits(self):
        original=self.obj._refresh_signals;d=copy.deepcopy(self.data);d[1]['M15'][0].name='NEW_GENERATION';finished=threading.Event()
        def render(rows):
            t=threading.Thread(target=lambda:(self.obj.update(*d),finished.set()));t.start();t.join(3);self.assertFalse(t.is_alive());self.assertTrue(finished.is_set());self.assertEqual(rows['M15'][0].name,'CURRENT_PATTERN_MARKER');original(rows)
        self.obj._refresh_signals=render;self.refresh();self.assertEqual(self.obj._scan_res['M15'][0].name,'NEW_GENERATION');self.obj._refresh_signals=original;self.assertEqual(self.refresh()['best_name'],'NEW_GENERATION')
    def test_repeated_attempt_counts_and_single_schedule_are_preserved(self):
        before=self.obj._scan_count;callbacks=len(self.obj.root.callbacks);self.obj.update(*self.data);self.assertEqual(self.obj._scan_count,before+1);self.refresh();self.assertEqual(len(self.obj.root.callbacks),callbacks+1)
    def test_shared_freshness_and_signal_eligibility_are_not_retuned(self):
        text=(ROOT/'gui_dashboard.py').read_text();self.assertIn('from live_safety import validate_live_quote, evidence_freshness',text);self.assertNotIn('evaluate_signal(',text);self.assertNotIn('partition_live_signals(',text)

if __name__=='__main__':unittest.main()
