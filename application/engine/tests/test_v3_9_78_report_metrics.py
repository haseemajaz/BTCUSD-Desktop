"""Strict presentation metrics and bounded browser request regressions."""
import copy,json,shutil,subprocess,tempfile,unittest,re
from pathlib import Path
from unittest.mock import patch
import server
from report_validation import validate_report_metrics,MAX_SAFE_COUNT
from event_backtester import summarize
from backtest import analyze_results,BacktestTrade
from test_v3_9_27_calibration_research import trade

class MetricTests(unittest.TestCase):
    def setUp(self):
        self.report=summarize([trade(2),trade(-1)])
    def test_valid_event_summary_unchanged(self):
        before=copy.deepcopy(self.report)
        self.assertIs(validate_report_metrics(self.report),self.report)
        self.assertEqual(self.report,before)
    def test_valid_zero_summary_and_null_factor_unchanged(self):
        report=summarize([]);before=copy.deepcopy(report)
        validate_report_metrics(report);self.assertEqual(report,before)
        self.assertEqual(report['win_rate'],0);self.assertIsNone(report['profit_factor'])
    def test_legacy_summary_unchanged(self):
        t=BacktestTrade(1,'probe','CHART','BUY','M5',100.,99.,102.,2.,80.,10,'2025-01-01T00:00:00+00:00',outcome='win',exit_price=102.,exit_bar=11,pnl_r=2.,bars_held=1)
        report=analyze_results([t]);before=copy.deepcopy(report)
        validate_report_metrics(report);self.assertEqual(report,before)
        self.assertIsInstance(report['trades'],list)
    def test_primary_numbers_reject_null_boolean_string_and_containers(self):
        for name in ('win_rate','total_r','expectancy','expectancy_r','avg_win_r','avg_loss_r','max_drawdown_r'):
            for bad in (None,True,False,'0',[],{},float('nan'),float('inf'),float('-inf')):
                with self.subTest(name=name,bad=bad),self.assertRaises(ValueError):
                    validate_report_metrics({**self.report,name:bad})
    def test_counts_require_safe_nonnegative_integers(self):
        for name in ('total_trades','total_records','wins','losses','expired','breakeven'):
            for bad in (None,True,False,'0',-1,.5,MAX_SAFE_COUNT+1,float('nan'),float('inf')):
                with self.subTest(name=name,bad=bad),self.assertRaises(ValueError):
                    validate_report_metrics({**self.report,name:bad})
    def test_win_rate_bounds_include_zero_and_hundred(self):
        for value in (0,100):validate_report_metrics({**self.report,'win_rate':value})
        for value in (-.01,100.01):
            with self.assertRaises(ValueError):validate_report_metrics({**self.report,'win_rate':value})
    def test_profit_factor_is_nullable_nonnegative_number(self):
        for value in (None,0,2.5):validate_report_metrics({**self.report,'profit_factor':value})
        for value in (-1,'2.5',True,False,[],float('inf')):
            with self.assertRaises(ValueError):validate_report_metrics({**self.report,'profit_factor':value})
    def test_drawdown_cannot_be_negative(self):
        with self.assertRaises(ValueError):validate_report_metrics({**self.report,'max_drawdown_r':-1})
    def test_generated_label_type_is_not_coerced(self):
        for value in (None,True,123,[],{},'','  '):
            with self.assertRaises(ValueError):validate_report_metrics({**self.report,'generated':value})
    def test_legacy_partial_api_objects_remain_compatible(self):
        for value in ({},{'trades':99},{'total_trades':0}):
            self.assertIs(validate_report_metrics(value),value)
    def test_breakdown_numeric_validation(self):
        for group in ('by_strategy','by_type'):
            for field,bad in [('total',-1),('total',True),('win_rate',None),('win_rate',101),('total_r','1'),('avg_r',False)]:
                with self.subTest(group=group,field=field),self.assertRaises(ValueError):
                    validate_report_metrics({**self.report,group:{'probe':{field:bad}}})
    def test_breakdown_structure_validation(self):
        for group in ('by_strategy','by_type'):
            for value in (None,[],{'probe':None},{'probe':[]}):
                with self.assertRaises(ValueError):validate_report_metrics({**self.report,group:value})
    def test_equity_values_are_finite_without_coercion(self):
        for value in (None,True,'1',float('nan'),float('inf')):
            with self.assertRaises(ValueError):validate_report_metrics({**self.report,'equity_curve':[{'cum_r':value}]})
        validate_report_metrics({**self.report,'equity_curve':[{'cum_r':0},{'cum_r':-1}]})
    def test_equity_structure_validation(self):
        for value in (None,{},[None],[{}],[[]]):
            with self.assertRaises(ValueError):validate_report_metrics({**self.report,'equity_curve':value})

class MetricsAPITests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.token=server.api_token
        self.addCleanup(self.restore);server.api_token='';server.bt_state.update(running=False,step='idle',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'results.json'
        self.patcher=patch.object(server,'RESULTS_FILE',self.path);self.patcher.start();self.addCleanup(self.patcher.stop)
    def restore(self):
        server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
    def request(self):
        with server.app.test_client() as c:return c.get('/api/backtest/results')
    def test_current_bad_summary_is_unavailable_without_fallback(self):
        self.path.write_text(json.dumps(summarize([])))
        for field,value in [('total_trades',-1),('win_rate',None),('win_rate',140),('profit_factor','2.5'),('expectancy',None)]:
            server.bt_state['results']={**summarize([]),field:value};r=self.request()
            self.assertEqual(r.status_code,503);self.assertIs(r.get_json()['ready'],False);self.assertNotIn('total_r',r.get_json())
    def test_saved_bad_summary_is_unavailable(self):
        for field,value in [('total_trades',True),('win_rate',None),('avg_loss_r','-1')]:
            self.path.write_text(json.dumps({**summarize([]),field:value}));r=self.request()
            self.assertEqual(r.status_code,503);self.assertIs(r.get_json()['ready'],False)
    def test_invalid_breakdowns_do_not_leave_primary_report_ready(self):
        server.bt_state['results']={**summarize([]),'by_type':{'probe':{'win_rate':None}}}
        r=self.request();self.assertEqual(r.status_code,503);self.assertNotIn('total_trades',r.get_json())
    def test_valid_retry_preserves_zero_and_null(self):
        server.bt_state['results']={**summarize([]),'win_rate':None};self.assertEqual(self.request().status_code,503)
        server.bt_state['results']=summarize([]);r=self.request();self.assertEqual(r.status_code,200)
        self.assertEqual(r.get_json()['win_rate'],0);self.assertIsNone(r.get_json()['profit_factor'])

@unittest.skipUnless(shutil.which('node'),'Node required')
class RequestDeadlineTests(unittest.TestCase):
    def run_js(self,commands):
        html=(Path(__file__).resolve().parents[1]/'backtest.html').read_text()
        m=re.search(r'^async function btFetchJSON\(',html,re.M);tail=html[m.start():];end=re.search(r'^}',tail,re.M);source=tail[:end.end()]
        prefix="const assert=require('node:assert/strict');const {setTimeout:native,clearTimeout:nativeClear}=require('node:timers');let ms=[],cleared=0,signal;function setTimeout(fn,n){ms.push(n);return native(fn,15)}function clearTimeout(id){cleared++;nativeClear(id)};"
        run=subprocess.run(['node','-e',prefix+source+'\n(async()=>{'+commands+'})().catch(e=>{console.error(e);process.exit(1)});'],capture_output=True,text=True,timeout=5)
        self.assertEqual(run.returncode,0,run.stderr)
    def test_header_stall_times_out_even_when_abort_ignored(self):
        self.run_js("fetch=async(u,o)=>{signal=o.signal;return new Promise(()=>{})};await assert.rejects(btFetchJSON('/status'),/timed out/);assert(signal.aborted);assert.deepEqual(ms,[8000]);assert.equal(cleared,1);")
    def test_body_stall_is_also_bounded(self):
        self.run_js("fetch=async(u,o)=>{signal=o.signal;return {ok:true,json:()=>new Promise(()=>{})}};await assert.rejects(btFetchJSON('/results'),/timed out/);assert(signal.aborted);assert.equal(cleared,1);")
    def test_success_preserves_response_options_and_zero_values(self):
        self.run_js("let opts;const body={ready:true,win_rate:0,profit_factor:null};fetch=async(u,o)=>{opts=o;return {ok:true,status:200,json:async()=>body}};const {r,d}=await btFetchJSON('/results',{cache:'no-store'});assert.equal(r.status,200);assert.equal(d,body);assert.equal(opts.cache,'no-store');assert(!opts.signal.aborted);assert.equal(cleared,1);")
    def test_http_error_not_retried_or_upgraded(self):
        self.run_js("let calls=0;fetch=async()=>{calls++;return {ok:false,status:503,json:async()=>({ready:false})}};const {r,d}=await btFetchJSON('/run',{method:'POST'});assert.equal(calls,1);assert.equal(r.status,503);assert.equal(d.ready,false);assert.equal(cleared,1);")
    def test_network_error_cleans_deadline(self):
        self.run_js("fetch=async()=>{throw Error('offline')};await assert.rejects(btFetchJSON('/status'),/offline/);assert.equal(cleared,1);")
    def test_body_decode_error_cleans_deadline(self):
        self.run_js("fetch=async()=>({ok:true,json:async()=>{throw Error('malformed JSON')}});await assert.rejects(btFetchJSON('/results'),/malformed JSON/);assert.equal(cleared,1);")
