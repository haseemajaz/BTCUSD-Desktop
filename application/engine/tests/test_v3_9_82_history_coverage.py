"""Known saved-history metadata; no native feed, user history or order calls."""
import copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import server
from report_validation import validate_report_metrics

def coverage():
    return {'complete':True,'requested_timeframes':['H1'],'warmup_bars':150,'requested_bars_per_timeframe':400,'loaded_timeframes':{'H1':{'bars':250,'first_bar_utc':'2026-01-01T00:00:00+00:00','last_bar_utc':'2026-01-11T09:00:00+00:00'}},'skipped_timeframes':{}}

def check(c):return validate_report_metrics({'engine':{'history_coverage':c}})

class CoverageContractTests(unittest.TestCase):
    def test_valid_metadata_is_preserved(self):
        c=coverage();before=copy.deepcopy(c);check(c);self.assertEqual(c,before)
    def test_completeness_requires_literal_bool(self):
        for value in (None,0,1,'true','false',[],{}):
            with self.assertRaises(ValueError):check({**coverage(),'complete':value})
    def test_positive_safe_count_types(self):
        for field in ('warmup_bars','requested_bars_per_timeframe'):
            for value in (None,True,'150',0,-1,.5,2**53,float('inf')):
                with self.assertRaises(ValueError):check({**coverage(),field:value})
    def test_requested_timeframes_are_unique_and_supported(self):
        for value in (None,True,'H1',[],['H1','H1'],[True],['H2'],[['H1']]):
            with self.assertRaises(ValueError):check({**coverage(),'requested_timeframes':value})
    def test_loaded_map_shape_and_keys(self):
        for value in (None,True,[],['H1'],{'H2':{}}):
            with self.assertRaises(ValueError):check({**coverage(),'loaded_timeframes':value})
    def test_skipped_map_shape_and_keys(self):
        for value in (None,True,[],{'H2':'short'}):
            with self.assertRaises(ValueError):check({**coverage(),'skipped_timeframes':value})
    def test_loaded_row_shape(self):
        for value in (None,True,[],1,'loaded'):
            c=coverage();c['loaded_timeframes']['H1']=value
            with self.assertRaises(ValueError):check(c)
    def test_loaded_bars_exceed_recorded_warmup(self):
        for value in (None,True,'250',0,-1,150,149,.5,2**53):
            c=coverage();c['loaded_timeframes']['H1']['bars']=value
            with self.assertRaises(ValueError):check(c)
    def test_timestamps_are_real_aware_iso_instants(self):
        for value in (None,True,0,'bad','2026-01-01','2026-01-01T00:00:00','2026-02-30T00:00:00Z','2026-01-01T24:00:00Z','2026-01-01T00:00:00+24:00','0000-01-01T00:00:00Z'):
            c=coverage();c['loaded_timeframes']['H1']['first_bar_utc']=value
            with self.assertRaises(ValueError):check(c)
    def test_reversed_bounds_rejected(self):
        c=coverage();row=c['loaded_timeframes']['H1'];row['first_bar_utc'],row['last_bar_utc']=row['last_bar_utc'],row['first_bar_utc']
        with self.assertRaises(ValueError):check(c)
    def test_bounds_compare_instants_not_local_strings(self):
        c=coverage();c['loaded_timeframes']['H1'].update(first_bar_utc='2026-01-01T01:00:00+02:00',last_bar_utc='2026-01-01T00:00:00Z');check(c)
    def test_loaded_and_skipped_cannot_overlap(self):
        c=coverage();c['skipped_timeframes']={'H1':'short'}
        with self.assertRaises(ValueError):check(c)
    def test_unrequested_timeframe_rejected(self):
        c=coverage();c['loaded_timeframes']['M5']=c['loaded_timeframes'].pop('H1')
        with self.assertRaises(ValueError):check(c)
    def test_missing_requested_disposition_rejected(self):
        c=coverage();c['requested_timeframes'].append('M5')
        with self.assertRaises(ValueError):check(c)
    def test_complete_and_partial_flags_match_partition(self):
        c=coverage();c['complete']=False
        with self.assertRaises(ValueError):check(c)
        c['requested_timeframes'].append('M5');c['skipped_timeframes']={'M5':'Insufficient history'};check(c)
        c['complete']=True
        with self.assertRaises(ValueError):check(c)
    def test_skipped_reason_requires_nonempty_text(self):
        for value in (None,True,1,[],{},'',' '):
            c=coverage();c['complete']=False;c['loaded_timeframes']={};c['skipped_timeframes']={'H1':value}
            with self.assertRaises(ValueError):check(c)
    def test_partial_legacy_metadata_not_reconstructed(self):
        for c in ({},{'complete':True},{'loaded_timeframes':{'H1':{}}},{'requested_timeframes':['H1']}):
            before=copy.deepcopy(c);check(c);self.assertEqual(c,before)
    def test_absent_engine_compatible_but_invalid_present_coverage_rejected(self):
        for engine in (None,{}):validate_report_metrics({'engine':engine})
        for engine in (True,'legacy',[]):
            with self.assertRaises(ValueError):validate_report_metrics({'engine':engine})
        for c in (None,True,[],0):
            with self.assertRaises(ValueError):check(c)
    def test_partial_metadata_still_checks_known_fields(self):
        for c in ({'complete':'false'},{'warmup_bars':True},{'loaded_timeframes':{'H1':{'first_bar_utc':'bad'}}}):
            with self.assertRaises(ValueError):check(c)
    def test_unknown_extra_fields_preserved_without_inventing_coverage(self):
        c=coverage();c['legacy_note']='<img> literal';before=copy.deepcopy(c);check(c);self.assertEqual(c,before)

class CoverageAPITests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.token=server.api_token;self.addCleanup(self.restore);server.api_token='';server.bt_state.update(running=False,step='done',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'result.json';self.patcher=patch.object(server,'RESULTS_FILE',self.path);self.patcher.start();self.addCleanup(self.patcher.stop)
    def restore(self):server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
    def request(self):
        with server.app.test_client() as c:return c.get('/api/backtest/results')
    def test_current_invalid_flag_never_falls_back(self):
        self.path.write_text(json.dumps({'engine':{'history_coverage':coverage()}}));server.bt_state['results']={'engine':{'history_coverage':{'complete':'false'}}};r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready']);self.assertNotIn('engine',r.get_json())
    def test_saved_invalid_partition_is_unavailable(self):
        c=coverage();c['complete']=False;self.path.write_text(json.dumps({'engine':{'history_coverage':c}}));r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])
    def test_valid_complete_metadata_returned_unchanged(self):
        c=coverage();server.bt_state['results']={'engine':{'history_coverage':c}};r=self.request();self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['engine']['history_coverage'],c)
    def test_valid_partial_metadata_returned_unchanged(self):
        c=coverage();c.update(complete=False,requested_timeframes=['H1','M5'],skipped_timeframes={'M5':'short'});server.bt_state['results']={'engine':{'history_coverage':c}};r=self.request();self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['engine']['history_coverage'],c)
    def test_partial_legacy_coverage_remains_api_compatible(self):
        server.bt_state['results']={'engine':{'history_coverage':{'complete':True}}};r=self.request();self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['engine']['history_coverage'],{'complete':True})
    def test_invalid_timestamp_is_unavailable(self):
        c=coverage();c['loaded_timeframes']['H1']['first_bar_utc']='2026-02-30T00:00:00Z';server.bt_state['results']={'engine':{'history_coverage':c}};r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])

@unittest.skipUnless(shutil.which('node'),'Node required')
class CoveragePageTests(unittest.TestCase):
    def coverage_js(self,commands):
        page=(Path(__file__).resolve().parents[1]/'backtest.html').read_text();a=page.index('  function coverageLabel(');b=page.index('\n  }',a)+4;function='\n'.join(line[2:] for line in page[a:b].splitlines());script="const assert=require('node:assert/strict');const c="+json.dumps(coverage())+';\n'+function+'\n'+commands
        result=subprocess.run(['node','-e',script],capture_output=True,text=True,timeout=10);self.assertEqual(result.returncode,0,result.stderr)
    def test_complete_partial_and_missing_are_distinct(self):self.coverage_js("assert(coverageLabel({history_coverage:c}).startsWith('All requested'));c.complete=false;c.requested_timeframes.push('M5');c.skipped_timeframes.M5='short';assert(coverageLabel({history_coverage:c}).includes('PARTIAL HISTORY'));assert(coverageLabel({}).includes('not fully recorded'));")
    def test_partial_legacy_flag_cannot_claim_completeness(self):self.coverage_js("for(const x of [{complete:true},{loaded_timeframes:{H1:{}}},{}])assert(coverageLabel({history_coverage:x}).includes('not fully recorded'));")
    def test_known_invalid_metadata_rejected(self):self.coverage_js("for(const x of [{complete:'false'},{complete:1},{history:'x',loaded_timeframes:null},{skipped_timeframes:{H1:true}},{loaded_timeframes:{H1:{bars:true}}}])assert.throws(()=>coverageLabel({history_coverage:x}));")
    def test_calendar_and_offset_validation(self):self.coverage_js("for(const value of ['2026-02-30T00:00:00Z','2026-01-01T24:00:00Z','2026-01-01T00:00:00','bad']){const x=structuredClone(c);x.loaded_timeframes.H1.first_bar_utc=value;assert.throws(()=>coverageLabel({history_coverage:x}));}c.loaded_timeframes.H1.first_bar_utc='2026-01-01T01:00:00+02:00';c.loaded_timeframes.H1.last_bar_utc='2026-01-01T00:00:00Z';assert(coverageLabel({history_coverage:c}).startsWith('All requested'));")
    def test_python_js_known_metadata_decision_matrix(self):
        values=[coverage(),{}, {'complete':True},{'complete':'false'},{'warmup_bars':True},{'loaded_timeframes':None},{'requested_timeframes':['H1','H1']},{'skipped_timeframes':{'H1':True}}]
        for field,value in [('complete',False),('requested_timeframes',['M5']),('skipped_timeframes',{'H1':'short'})]:values.append({**coverage(),field:value})
        expected=[]
        for v in values:
            try:check(v);expected.append(True)
            except ValueError:expected.append(False)
        self.coverage_js('const values='+json.dumps(values)+';assert.deepEqual(values.map(c=>{try{coverageLabel({history_coverage:c});return true}catch(e){return false}}),'+json.dumps(expected)+');')
    def test_breakeven_counts_render_without_inventing_missing_values(self):
        root=Path(__file__).resolve().parents[1]
        for file,name in [('backtest.html','renderStats'),('dashboard.html','btRenderStats')]:
            s=(root/file).read_text()+(root/'backtest_shared.js').read_text();extract=lambda n:s[(a:=re.search(r'^function '+n+r'\(',s,re.M).start()):a+re.search(r'^}',s[a:],re.M).end()]
            helpers='\n'.join(extract(n) for n in (['fR','btFR','btValidateSummary'] if file=='backtest.html' else ['btFR','btValidateSummary']))
            prefix="const assert=require('node:assert/strict'),els={};const document={getElementById(id){return els[id]??={style:{},textContent:''}}};function col(){return 'gray'}function btCol(){return 'gray'}const base={wins:1,losses:1,expired:0,total_trades:3,win_rate:33.333,total_r:1,expectancy:1/3,avg_win_r:2,avg_loss_r:-1,max_drawdown_r:1,profit_factor:2,generated:'2026-01-01'};"
            commands=f"const render={name};const id="+json.dumps('s-wr2' if file=='backtest.html' else 'bts-wr')+";render({...base,breakeven:1});assert(els[id].textContent.includes('1 breakeven'));render({...base,breakeven:0});assert(els[id].textContent.includes('0 breakeven'));render(base);assert(!els[id].textContent.includes('breakeven'));for(const value of [null,true,'1',-1,.5])assert.throws(()=>render({...base,breakeven:value}));"
            result=subprocess.run(['node','-e',prefix+helpers+'\n'+extract(name)+'\n'+commands],capture_output=True,text=True,timeout=10);self.assertEqual(result.returncode,0,file+result.stderr)

if __name__=='__main__':unittest.main()
