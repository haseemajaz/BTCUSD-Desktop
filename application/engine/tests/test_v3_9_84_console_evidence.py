"""Saved-viewer eligibility, atomic output and actual CLI regressions."""
import copy,io,json,tempfile,unittest,subprocess,sys,shutil,importlib.util
from pathlib import Path
from datetime import datetime,timezone,timedelta
from contextlib import redirect_stdout
from unittest.mock import patch
import console_packets as cp
import view_analysis as va
import view_radar as vr
from console_fixtures_v3_9_84 import fixtures
ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,15,12,tzinfo=timezone.utc)

class SavedReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'report.json'
    def put(self,**fields):
        p={'generated_utc':NOW.isoformat(),**fields};self.path.write_text(json.dumps(p));return p
    def read(self):return cp.read_saved_packet(self.path,as_of=NOW)
    def test_valid_packet_is_preserved_and_labeled_saved_not_live(self):
        p=self.put(value=0);got,note=self.read();self.assertEqual(got,p);self.assertIn('SAVED SNAPSHOT',note);self.assertIn('not verified live scanner/broker readiness',note);self.assertIn('0.0s',note)
    def test_existing_age_boundaries_are_not_widened(self):
        for age in (-3,-2,0,30,31):
            self.put(generated_utc=(NOW-timedelta(seconds=age)).isoformat())
            if -2<=age<=30:self.read()
            else:
                with self.assertRaises(ValueError):self.read()
    def test_explicit_denial_and_truthy_flags_never_authorize_display(self):
        for v in (False,None,0,1,'true','false',[],{}):
            self.put(ready=v)
            with self.assertRaises(ValueError):self.read()
    def test_absent_legacy_ready_and_literal_true_remain_compatible(self):
        for fields in ({},{'ready':True}):self.put(**fields);self.read()
    def test_missing_naive_or_invalid_generation_is_not_reconstructed(self):
        for v in (None,True,'bad','2026-10-15T12:00:00'):
            self.put(generated_utc=v)
            with self.assertRaises(ValueError):self.read()
        self.path.write_text('{}')
        with self.assertRaises(ValueError):self.read()
    def test_duplicate_keys_rejected(self):
        self.path.write_text('{"generated_utc":"'+NOW.isoformat()+'","ready":false,"ready":true}')
        with self.assertRaises(ValueError):self.read()
    def test_nonstandard_and_overflow_numbers_rejected(self):
        for v in ('NaN','Infinity','1e999'):
            self.path.write_text('{"generated_utc":"'+NOW.isoformat()+'","value":'+v+'}')
            with self.assertRaises(ValueError):self.read()
    def test_non_object_and_malformed_json_rejected(self):
        for text in ('[]','null','true','{'):
            self.path.write_text(text)
            with self.assertRaises(ValueError):self.read()
    def test_missing_input_is_reported_without_creation_or_traceback(self):
        out=io.StringIO()
        with redirect_stdout(out):status=cp.show_saved('Snapshot',self.path,lambda p:'SHOULD NOT DISPLAY',as_of=NOW)
        self.assertEqual(status,1);self.assertIn('unavailable:',out.getvalue());self.assertNotIn('SHOULD NOT DISPLAY',out.getvalue());self.assertFalse(self.path.exists())
    def test_renderer_failure_cannot_publish_partial_body(self):
        self.put();out=io.StringIO()
        def bad(p):raise ValueError('controlled renderer failure')
        with redirect_stdout(out):status=cp.show_saved('Snapshot',self.path,bad,as_of=NOW)
        self.assertEqual(status,1);self.assertNotIn('SAVED SNAPSHOT',out.getvalue());self.assertIn('controlled renderer failure',out.getvalue())
    def test_no_source_mutation_on_success_or_rejection(self):
        for fields in ({},{'ready':False}):
            self.put(**fields);before=self.path.read_bytes()
            try:self.read()
            except ValueError:pass
            self.assertEqual(self.path.read_bytes(),before)
    def test_interrupt_is_not_swallowed(self):
        self.put()
        with patch.object(cp,'strict_json_read',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):cp.show_saved('Snapshot',self.path,str,as_of=NOW)

class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=fixtures()
    def test_real_producer_outputs_render_unchanged(self):
        before=copy.deepcopy(self.data)
        for key,renderer in (('intelligence',va.render_intelligence),('radar',vr.render_radar),('candle_matrix',vr.render_matrix)):
            text=renderer(self.data[key]);self.assertTrue(text)
        self.assertEqual(self.data,before);self.assertIn('REAL_SAVED_SETUP',vr.render_radar(self.data['radar']))
    def test_intelligence_primary_numbers_not_coerced(self):
        for name in ('confidence','composite_score','advisory_risk_multiplier'):
            for v in (None,True,'0',float('nan'),float('inf')):
                p=copy.deepcopy(self.data['intelligence']);p[name]=v
                with self.assertRaises(ValueError):va.render_intelligence(p)
    def test_radar_readiness_and_prices_not_coerced(self):
        for name in ('readiness','trigger','target1','target2','invalidation'):
            for v in (None,True,'0',float('nan'),float('inf')):
                p=copy.deepcopy(self.data['radar']);p['candidates'][0][name]=v
                with self.assertRaises(ValueError):vr.render_radar(p)
    def test_matrix_aggregates_and_scores_not_coerced(self):
        for name in ('coverage_pct','alignment_pct','consensus_score'):
            for v in (None,True,'0',float('nan'),float('inf')):
                p=copy.deepcopy(self.data['candle_matrix']);p[name]=v
                with self.assertRaises(ValueError):vr.render_matrix(p)
    def test_percentages_require_recorded_range(self):
        for kind,name,renderer in (('intelligence','confidence',va.render_intelligence),('candle_matrix','coverage_pct',vr.render_matrix)):
            for v in (-1,101):
                p=copy.deepcopy(self.data[kind]);p[name]=v
                with self.assertRaises(ValueError):renderer(p)
    def test_legitimate_zero_and_missing_optional_measurements_are_not_invented(self):
        p=copy.deepcopy(self.data['intelligence']);p.update(confidence=0,composite_score=0,options_score=None,funding_rate_8h=None);text=va.render_intelligence(p);self.assertIn('Confidence: 0%',text);self.assertIn('Options n/a',text);self.assertIn('Funding    : None',text)
        p=copy.deepcopy(self.data['radar']);p['candidates'][0]['readiness']=0;self.assertIn('(0% ready)',vr.render_radar(p))
    def test_no_default_zero_for_missing_required_matrix_metric(self):
        for name in ('coverage_pct','alignment_pct','consensus_score','consensus_bias'):
            p=copy.deepcopy(self.data['candle_matrix']);del p[name]
            with self.assertRaises(ValueError):vr.render_matrix(p)
    def test_text_list_shapes_checked(self):
        for kind,name,renderer in (('intelligence','warnings',va.render_intelligence),('intelligence','missing_inputs',va.render_intelligence)):
            for v in ('text',{},[1],None):
                p=copy.deepcopy(self.data[kind]);p[name]=v
                with self.assertRaises(ValueError):renderer(p)
        p=copy.deepcopy(self.data['radar']);p['candidates'][0]['blockers']='x'
        with self.assertRaises(ValueError):vr.render_radar(p)
    def test_container_shapes_checked(self):
        for kind,name,renderer in (('intelligence','scenarios',va.render_intelligence),('intelligence','mt5_timeframes',va.render_intelligence),('radar','candidates',vr.render_radar),('candle_matrix','frames',vr.render_matrix)):
            p=copy.deepcopy(self.data[kind]);p[name]=None
            with self.assertRaises(ValueError):renderer(p)
    def test_invalid_late_intelligence_row_leaves_no_positive_output(self):
        p=copy.deepcopy(self.data['intelligence']);p['mt5_timeframes']['LAST']={'score':'bad'};p['generated_utc']=NOW.isoformat()
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'report.json';path.write_text(json.dumps(p));out=io.StringIO()
            with redirect_stdout(out):status=cp.show_saved('Intelligence snapshot',path,va.render_intelligence,as_of=NOW)
        self.assertEqual(status,1);self.assertNotIn('Bias       :',out.getvalue());self.assertNotIn('POSTURE',out.getvalue())
    def test_empty_real_packets_still_render(self):
        p=copy.deepcopy(self.data['radar']);p['candidates']=[];self.assertIn('No radar candidates',vr.render_radar(p))
        p=copy.deepcopy(self.data['candle_matrix']);p.update(frames={},coverage_pct=0,alignment_pct=0,consensus_score=0);self.assertIn('coverage 0%',vr.render_matrix(p))
    def test_viewer_modules_are_import_safe(self):
        for file in ('view_analysis.py','view_radar.py'):
            spec=importlib.util.spec_from_file_location('test_import_'+file[:-3],ROOT/file);module=importlib.util.module_from_spec(spec);out=io.StringIO()
            with redirect_stdout(out),patch.object(cp,'show_saved',side_effect=AssertionError('import must not read or display')):spec.loader.exec_module(module)
            self.assertEqual(out.getvalue(),'')

class ActualCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=fixtures()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir();(self.root/'data').mkdir();self.foreign=Path(self.tmp.name)/'elsewhere';self.foreign.mkdir();(self.foreign/'data').mkdir()
        for name in ('view_analysis.py','view_radar.py','console_packets.py','runtime_utils.py','live_safety.py'):shutil.copy2(ROOT/name,self.root/name)
        for kind,p in self.data.items():self.put(kind,p)
    def put(self,kind,value):
        p=copy.deepcopy(value);p['generated_utc']=datetime.now(timezone.utc).isoformat();(self.root/'data'/f'latest_{kind}.json').write_text(json.dumps(p));return p
    def run_cli(self,file,cwd=None):return subprocess.run([sys.executable,str(self.root/file)],capture_output=True,text=True,timeout=10,cwd=cwd or self.root)
    def rejected(self,p):self.assertEqual(p.returncode,1,p.stdout);self.assertFalse(p.stderr);self.assertIn('unavailable:',p.stdout)
    def test_actual_healthy_commands_succeed_and_label_saved(self):
        for name in ('view_analysis.py','view_radar.py'):
            p=self.run_cli(name);self.assertEqual(p.returncode,0,p.stderr);self.assertIn('SAVED SNAPSHOT',p.stdout);self.assertFalse(p.stderr)
    def test_foreign_cwd_cannot_supply_decoy_radar(self):
        d=copy.deepcopy(self.data['radar']);d['candidates'][0]['setup']='DECOY_UNRELATED_DIRECTORY';(self.foreign/'data/latest_radar.json').write_text(json.dumps(d));p=self.run_cli('view_radar.py',self.foreign);self.assertEqual(p.returncode,0);self.assertIn('REAL_SAVED_SETUP',p.stdout);self.assertNotIn('DECOY_UNRELATED_DIRECTORY',p.stdout)
    def test_analysis_also_works_from_foreign_cwd(self):
        p=self.run_cli('view_analysis.py',self.foreign);self.assertEqual(p.returncode,0);self.assertIn('Bias       :',p.stdout)
    def test_explicit_denial_rejects_entire_section(self):
        for kind,p in self.data.items():self.put(kind,{**p,'ready':False})
        for name in ('view_analysis.py','view_radar.py'):
            p=self.run_cli(name);self.rejected(p);self.assertNotIn('Bias       :',p.stdout);self.assertNotIn('REAL_SAVED_SETUP',p.stdout)
    def test_stale_files_are_not_shown_as_recent_analysis(self):
        for kind,p in self.data.items():
            path=self.root/'data'/f'latest_{kind}.json';p=copy.deepcopy(p);p['generated_utc']=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat();path.write_text(json.dumps(p))
        for name in ('view_analysis.py','view_radar.py'):self.rejected(self.run_cli(name))
    def test_duplicate_and_nonstandard_json_fail_cleanly(self):
        for raw in ('{"ready":false,"ready":true}','{"value":NaN}'):
            for path in (self.root/'data').iterdir():path.write_text(raw)
            for name in ('view_analysis.py','view_radar.py'):self.rejected(self.run_cli(name))
    def test_missing_files_have_nonzero_controlled_result(self):
        for path in (self.root/'data').iterdir():path.unlink()
        for name in ('view_analysis.py','view_radar.py'):self.rejected(self.run_cli(name))
    def test_failed_matrix_does_not_suppress_independent_healthy_radar(self):
        (self.root/'data/latest_candle_matrix.json').write_text('{');p=self.run_cli('view_radar.py');self.rejected(p);self.assertIn('REAL_SAVED_SETUP',p.stdout);self.assertNotIn('Candle consensus:',p.stdout)
    def test_failed_radar_does_not_invent_empty_candidates_or_hide_matrix(self):
        (self.root/'data/latest_radar.json').write_text('{');p=self.run_cli('view_radar.py');self.rejected(p);self.assertIn('Candle consensus:',p.stdout);self.assertNotIn('No radar candidates',p.stdout)
    def test_valid_retry_after_bad_file_needs_no_restart_or_state_repair(self):
        (self.root/'data/latest_intelligence.json').write_text('{');self.rejected(self.run_cli('view_analysis.py'));self.put('intelligence',self.data['intelligence']);self.assertEqual(self.run_cli('view_analysis.py').returncode,0)
    def test_windows_launchers_anchor_directory_and_preserve_exit_code(self):
        for name,script in (('VIEW_ANALYSIS.bat','view_analysis.py'),('VIEW_RADAR.bat','view_radar.py')):
            s=(ROOT.parents[1]/'documentation'/'legacy-launchers'/(name+'.txt')).read_text();self.assertLess(s.index('cd /d "%~dp0"'),s.index('if not exist'));at=s.index('set "VIEW_EXIT=%ERRORLEVEL%"');self.assertGreater(at,s.index(script));self.assertLess(at,s.rfind('pause'));self.assertIn('exit /b %VIEW_EXIT%',s)
    def test_cli_reads_do_not_rewrite_packet_bytes(self):
        files=list((self.root/'data').iterdir());before={p:p.read_bytes() for p in files};self.run_cli('view_analysis.py');self.run_cli('view_radar.py');self.assertEqual({p:p.read_bytes() for p in files},before)
