"""Recorded observations + recommendations: contract and executed renderer checks."""
import copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import server
from report_validation import validate_report_metrics

class RegimeContractTests(unittest.TestCase):
    def test_valid_groups_preserved_without_mutation(self):
        r={'regime':{'H1':{'regime':'NEUTRAL','description':'Recorded.','adx':0,'best_strategies':['x'],'avoid_strategies':[]}},'regime_recommendations':{'H1':{'best':['x'],'avoid':[],'confidence_adj':0}}};before=copy.deepcopy(r);self.assertIs(validate_report_metrics(r),r);self.assertEqual(r,before)
    def test_text_types_checked_in_both_groups(self):
        for group in ('regime','regime_recommendations'):
            for field in ('regime','description'):
                for value in (None,True,False,1,[],{},float('nan')):
                    with self.subTest(group=group,field=field,value=value),self.assertRaises(ValueError):validate_report_metrics({group:{'H1':{field:value}}})
    def test_empty_labels_not_upgraded_to_known_regime(self):
        for value in ('',' '):
            for row in (value,{'regime':value}):
                with self.assertRaises(ValueError):validate_report_metrics({'regime':{'H1':row}})
    def test_empty_description_compatible(self):validate_report_metrics({'regime':{'H1':{'description':''}}})
    def test_raw_strategy_aliases_checked(self):
        for field in ('best_strategies','avoid_strategies'):
            for value in (None,True,'x',{},[1],[None]):
                with self.assertRaises(ValueError):validate_report_metrics({'regime':{'H1':{field:value}}})
    def test_string_lists_not_coerced(self):
        for field in ('best','avoid','best_strategies','avoid_strategies'):
            validate_report_metrics({'regime':{'H1':{field:['<img>','']}}})
            with self.assertRaises(ValueError):validate_report_metrics({'regime':{'H1':{field:[True]}}})
    def test_partial_and_unknown_labels_compatible(self):
        for row in ({},{'confidence_adj':0},'UNKNOWN <label>',{'regime':'constructor'}):validate_report_metrics({'regime':{'H1':row}})
    def test_null_lists_rejected_in_recommendations(self):
        for field in ('best','avoid','best_strategies','avoid_strategies'):
            with self.assertRaises(ValueError):validate_report_metrics({'regime_recommendations':{'H1':{field:None}}})
    def test_explicit_measurement_zeros_preserved(self):
        r={'regime':{'H1':{'adx':0,'confidence_adj':0}}};before=copy.deepcopy(r);validate_report_metrics(r);self.assertEqual(r,before)

class RegimeAPITests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.token=server.api_token;self.addCleanup(self.restore);server.api_token='';server.bt_state.update(running=False,step='done',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'result.json';self.patcher=patch.object(server,'RESULTS_FILE',self.path);self.patcher.start();self.addCleanup(self.patcher.stop)
    def restore(self):server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
    def request(self):
        with server.app.test_client() as c:return c.get('/api/backtest/results')
    def test_invalid_current_text_never_falls_back(self):
        self.path.write_text(json.dumps({'regime':{'H1':'NEUTRAL'}}));server.bt_state['results']={'regime':{'H1':{'description':123}}};r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready']);self.assertNotIn('regime',r.get_json())
    def test_invalid_saved_text_is_unavailable(self):
        self.path.write_text(json.dumps({'regime_recommendations':{'H1':{'regime':None}}}));r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])
    def test_invalid_raw_aliases_are_unavailable(self):
        server.bt_state['results']={'regime':{'H1':{'best_strategies':[False]}}};r=self.request();self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])
    def test_modern_groups_returned_without_rewriting(self):
        report={'regime':{'H1':{'regime':'RANGING','adx':0,'description':'Recorded.'}},'regime_recommendations':{'H1':{'regime':'RANGING','best':['x'],'avoid':[],'confidence_adj':0}}};server.bt_state['results']=report;r=self.request();self.assertEqual(r.status_code,200)
        for key in report:self.assertEqual(r.get_json()[key],report[key])
    def test_legacy_split_groups_returned_without_rewriting(self):
        report={'regime':{'H1':{'regime':'NEUTRAL','adx':12}},'regime_recommendations':{'H1':{'best':[],'avoid':[],'confidence_adj':0}}};server.bt_state['results']=report;r=self.request();self.assertEqual(r.status_code,200)
        for key in report:self.assertEqual(r.get_json()[key],report[key])
    def test_literal_text_not_treated_as_markup_by_api(self):
        report={'regime':{'H1':{'regime':'<img>','description':'<img>','best_strategies':['<img>']}}};server.bt_state['results']=report;r=self.request();self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['regime'],report['regime'])

@unittest.skipUnless(shutil.which('node'),'Node required')
class RegimeRendererTests(unittest.TestCase):
    def run_js(self,commands):
        root=Path(__file__).resolve().parents[1]
        for file,name,id in [('backtest.html','renderRegime','regime-grid'),('dashboard.html','btRenderRegime','bt-regime-list')]:
            page=(root/file).read_text()+(root/'backtest_shared.js').read_text();extract=lambda n:page[(a:=re.search(r'^function '+n+r'\(',page,re.M).start()):a+re.search(r'^}',page[a:],re.M).end()]
            prefix="const assert=require('node:assert/strict'),elements={};const document={getElementById(id){return elements[id]??={innerHTML:'old'}}};const raw={H1:{regime:'RANGING',description:'Recorded context.',adx:0,confidence_adj:0,best_strategies:['raw'],avoid_strategies:['avoid']}};const rec={H1:{best:['preferred'],avoid:[],confidence_adj:0}};"
            script=prefix+extract('btEscape')+'\n'+extract('btRenderRegimeInto')+'\n'+extract(name)+f"\nconst render={name};const html=()=>elements[{json.dumps(id)}].innerHTML;"+commands
            result=subprocess.run(['node','-e',script],capture_output=True,text=True,timeout=10);self.assertEqual(result.returncode,0,file+': '+result.stderr)
    def test_modern_groups_keep_recorded_measurement(self):self.run_js("render(raw,{H1:{...rec.H1,regime:'RANGING',description:'Recommendation text.'}});assert(html().includes('ADX:0'));assert(html().includes('Recorded context.'));assert(html().includes('preferred'));")
    def test_legacy_split_groups_keep_label(self):self.run_js("render(raw,rec);assert(html().includes('RANGING'));assert(html().includes('ADX:0'));assert(!html().includes('[object Object]'));")
    def test_empty_recommendations_keep_observations(self):self.run_js("render(raw,{});assert(html().includes('RANGING'));assert(html().includes('raw'));assert(html().includes('avoid'));")
    def test_recommendations_only_does_not_invent_adx(self):self.run_js("render({},rec);assert(html().includes('Regime not recorded'));assert(!html().includes('ADX:'));assert(html().includes('preferred'));")
    def test_union_preserves_timeframes(self):self.run_js("render(raw,{M5:{regime:'NEUTRAL',best:[]}});assert(html().includes('H1'));assert(html().includes('M5'));")
    def test_zero_adjustment_not_substituted_for_adx(self):self.run_js("render({H1:{confidence_adj:0}},{});assert(!html().includes('ADX:'));assert(html().includes('adjustment:+0%'));")
    def test_does_not_mutate_either_group(self):self.run_js("const before=JSON.stringify([raw,rec]);render(raw,rec);assert.equal(JSON.stringify([raw,rec]),before);")
    def test_conflicting_facts_rejected(self):self.run_js("for(const [field,value] of [['regime','NEUTRAL'],['adx',1],['confidence_adj',1]])assert.throws(()=>render(raw,{H1:{[field]:value}}));")
    def test_invalid_text_rejected_before_dom_write(self):self.run_js("render(raw,rec);const before=html();for(const field of ['regime','description'])for(const value of [null,true,1,[],{}])assert.throws(()=>render({H1:{[field]:value}},{}));assert.equal(html(),before);")
    def test_invalid_lists_rejected(self):self.run_js("for(const field of ['best','avoid','best_strategies','avoid_strategies'])for(const value of [null,true,'x',[1]])assert.throws(()=>render({H1:{[field]:value}},{}));")
    def test_raw_strategy_aliases_work_without_recommendations(self):self.run_js("render(raw);assert(html().includes('raw'));assert(html().includes('avoid'));")
    def test_explicit_empty_recommendation_lists_respected(self):self.run_js("render(raw,{H1:{best:[],avoid:[]}});assert(!html().includes('>raw<'));assert(!html().includes('>avoid<'));")
    def test_observation_description_retained(self):self.run_js("render(raw,{H1:{description:'Different supplemental text.'}});assert(html().includes('Recorded context.'));assert(!html().includes('Different supplemental'));")
    def test_unknown_and_html_like_labels_are_literal(self):self.run_js("for(const regime of ['constructor','__proto__','<img src=x>']){render({H1:{regime,description:'<img>',best:['<img>']}},{});assert(!html().includes('<img'));assert(!html().includes('function Object'));}")
    def test_group_and_row_shapes_checked(self):self.run_js("for(const value of [null,[],true,'x']){assert.throws(()=>render(value,{}));assert.throws(()=>render({},value));}for(const value of [null,[],true,1])assert.throws(()=>render({H1:value},{}));")
    def test_empty_and_partial_records_explicit(self):self.run_js("render({},{});assert(html().includes('No recorded regime'));render({H1:{}},{});assert(html().includes('Regime not recorded'));assert(!html().includes('[object Object]'));")
    def test_complete_description_retains_decimals_and_sentences(self):self.run_js("const description='High volatility (ATR=16, 2.2x avg). Recorded context.';render({H1:{regime:'VOLATILE',description}},{});assert(html().includes(description));")
    def test_legacy_string_observation_combines_with_recommendations(self):self.run_js("render({H1:'RANGING'},rec);assert(html().includes('RANGING'));assert(html().includes('preferred'));assert(!html().includes('ADX:'));")

class FixtureClockTests(unittest.TestCase):
    def test_aged_import_anchor_does_not_change_identity_tests_or_leak_clock(self):
        import test_v3_9_71_feed_identity as identity
        web=identity.webtests
        for cls,method in [(identity.CollectionTests,'test_stable_batch_preserves_both_frames'),(identity.WebIdentityTests,'test_live_account_phase_alias_change_blocks_ready_state'),(identity.StandaloneIdentityTests,'test_research_cache_resets_across_identity_change_with_identical_bars')]:
            aged=web.pd.Timestamp.now(tz='UTC')-web.pd.Timedelta(minutes=5)
            with patch.object(web,'FIXTURE_ANCHOR',aged):
                result=unittest.TestResult();cls(method).run(result)
                self.assertEqual(result.failures,[]);self.assertEqual(result.errors,[])
                self.assertEqual(web.FIXTURE_ANCHOR,aged)

if __name__=='__main__':unittest.main()
