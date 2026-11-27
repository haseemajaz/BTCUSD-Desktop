"""Execute stored-panel JavaScript validation with Node; no broker/user data."""
import shutil,unittest
from pathlib import Path

from node_harness import extract_function, run_node

@unittest.skipUnless(shutil.which('node'),'Node required')
class StoredPanelTests(unittest.TestCase):
    def run_js(self,commands):
        page=(Path(__file__).resolve().parents[1]/'dashboard.html').read_text()+(Path(__file__).resolve().parents[1]/'backtest_shared.js').read_text();sources=[]
        for name in ['btEscape','btFR','btCol','btValidateSummary','btEquityValues','btRenderStats','btRenderGrades','btRenderTF','btRenderStrategies','btRenderRecentTrades','btRenderEquity']:
            sources.append(extract_function(page,name))
        prefix="""const assert=require('node:assert/strict');const elements={};const document={getElementById(id){return elements[id]??={style:{},textContent:'old',innerHTML:'old',getContext(){return {}}}}};let btEqChart=null;const Chart=class{static defaults={};constructor(c,config){globalThis.curve=config.data.datasets[0].data}};const themeChartDefaults=()=>{};const PALETTE={chartUp:'#23d6a2',grid:'#1c2a42',blue:'#8ac0ff',bitcoin:'#f0b429',green:'#88ddba',muted:'#7893ad',candleDown:'#e88ca0'};const paletteRgba=(hex,a)=>{const n=parseInt(String(hex).slice(1),16);return 'rgba('+((n>>16)&255)+','+((n>>8)&255)+','+(n&255)+','+a+')'};
const base={total_trades:2,wins:1,losses:1,expired:1,win_rate:50,total_r:1,expectancy:.5,avg_win_r:2,avg_loss_r:-1,max_drawdown_r:1,profit_factor:2,generated:'2026-01-01 00:00'};const group={total:1,win_rate:0,total_r:-1};const trade={name:'<img src=x>',grade:'A',direction:'BUY',timeframe:'H4',outcome:'win',pnl_r:2};
"""
        result=run_node(prefix+'\n'.join(sources)+'\n'+commands);self.assertEqual(result.returncode,0,result.stderr)
    def test_summary_null_is_not_zero(self):self.run_js("for(const k of ['win_rate','total_r','expectancy','avg_win_r','max_drawdown_r'])assert.throws(()=>btRenderStats({...base,[k]:null}));")
    def test_summary_metric_types(self):self.run_js("for(const k of ['win_rate','total_r','expectancy','avg_win_r','max_drawdown_r'])for(const v of [true,false,'0',NaN,Infinity,{},[]])assert.throws(()=>btRenderStats({...base,[k]:v}));")
    def test_summary_count_types(self):self.run_js("for(const k of ['wins','losses','expired','total_trades'])for(const v of [null,true,'0',-1,.5,2**53])assert.throws(()=>btRenderStats({...base,[k]:v}));")
    def test_summary_ranges(self):self.run_js("for(const v of [-1,101])assert.throws(()=>btRenderStats({...base,win_rate:v}));assert.throws(()=>btRenderStats({...base,max_drawdown_r:-1}));")
    def test_summary_pf_contract(self):self.run_js("for(const v of [undefined,true,'1',-1,Infinity,NaN])assert.throws(()=>btRenderStats({...base,profit_factor:v}));btRenderStats({...base,profit_factor:null});assert.equal(elements['btv-pf'].textContent,'N/A');")
    def test_genuine_zero_and_negative_r(self):self.run_js("btRenderStats({...base,total_r:0,expectancy:0,avg_win_r:0,max_drawdown_r:0,win_rate:0,profit_factor:0});assert.equal(elements['btv-r'].textContent,'+0.00R');assert.equal(elements['btv-wr'].textContent,'0.0%');assert.equal(btFR(-1),'-1.00R');")
    def test_summary_validates_before_dom_write(self):self.run_js("btRenderStats(base);const before=elements['btv-wr'].textContent;assert.throws(()=>btRenderStats({...base,expectancy:null}));assert.equal(elements['btv-wr'].textContent,before);")
    def test_r_formatter_never_parses_numeric_text(self):self.run_js("for(const v of ['2','2oops',null,true,Infinity,NaN])assert.throws(()=>btFR(v));assert.equal(btFR(2),'+2.00R');")
    def test_grade_bad_metrics(self):self.run_js("for(const k of ['total','win_rate','total_r'])for(const v of [null,true,'0',Infinity,NaN])assert.throws(()=>btRenderGrades({A:{...group,[k]:v}}));")
    def test_group_shapes(self):self.run_js("for(const v of [null,[],true,'x']){assert.throws(()=>btRenderGrades(v));assert.throws(()=>btRenderTF(v));assert.throws(()=>btRenderStrategies(v));}")
    def test_all_supported_timeframes(self):self.run_js("btRenderTF(Object.fromEntries(['M1','M5','M15','M30','H1','H4','D1','W1'].map(t=>[t,group])));const s=elements['bt-tf-section'].innerHTML;for(const t of ['M30','H4','D1','W1'])assert(s.includes('>'+t+'<'));")
    def test_timeframe_bad_metrics(self):self.run_js("for(const k of ['total','win_rate','total_r'])for(const v of [null,true,'0',Infinity,NaN])assert.throws(()=>btRenderTF({H4:{...group,[k]:v}}));")
    def test_empty_groups_replace_old(self):self.run_js("btRenderGrades({A:group});btRenderGrades({});assert(elements['bt-grade-section'].innerHTML.includes('No grade'));btRenderTF({H4:group});btRenderTF({});assert(elements['bt-tf-section'].innerHTML.includes('No timeframe'));")
    def test_strategy_type_validation(self):self.run_js("for(const k of ['win_rate','total_r'])for(const v of [null,true,'0',Infinity,NaN])assert.throws(()=>btRenderStrategies({x:{...group,[k]:v}}));btRenderStrategies({'<img>':{win_rate:60,total_r:-1}});assert(elements['bt-strat-list'].innerHTML.includes('&lt;img&gt;'));")
    def test_recent_trade_fields(self):self.run_js("for(const [k,vs] of Object.entries({grade:['<img>','D',null],direction:['<img>','buy',null],timeframe:['<img>','H2',null],outcome:['<img>','WIN',null],name:[null,'',true],pnl_r:[null,true,'2',Infinity,NaN]}))for(const v of vs)assert.throws(()=>btRenderRecentTrades([{...trade,[k]:v}]));")
    def test_recent_empty_and_limit(self):self.run_js("btRenderRecentTrades(Array(20).fill(trade));assert.equal((elements['bt-trades-list'].innerHTML.match(/bt-strat-row/g)||[]).length,15);btRenderRecentTrades([]);assert(elements['bt-trades-list'].innerHTML.includes('No recent'));for(const v of [null,{},true,'x'])assert.throws(()=>btRenderRecentTrades(v));")
    def test_recent_name_escaped_and_outcomes(self):self.run_js("for(const outcome of ['win','loss','expired','pending'])btRenderRecentTrades([{...trade,outcome,pnl_r:0}]);btRenderRecentTrades([trade]);assert(!elements['bt-trades-list'].innerHTML.includes('<img'));assert(elements['bt-trades-list'].innerHTML.includes('&lt;img'));")
    def test_equity_finite_only(self):self.run_js("for(const v of [null,{},[null],[{cum_r:null}],[{cum_r:'2'}],[{cum_r:true}],[{cum_r:Infinity}]])assert.throws(()=>btRenderEquity({equity_curve:v}));btRenderEquity({equity_curve:[{cum_r:0},{cum_r:-1}]});assert.deepEqual(globalThis.curve,[0,-1]);")
    def test_group_failure_does_not_partially_commit(self):self.run_js("btRenderGrades({A:group});const before=elements['bt-grade-section'].innerHTML;assert.throws(()=>btRenderGrades({A:group,B:{...group,total_r:'<img>'}}));assert.equal(elements['bt-grade-section'].innerHTML,before);")
    def test_absent_equity_is_not_fabricated(self):self.run_js("btRenderEquity({});btRenderEquity({equity_curve:[]});assert.equal(globalThis.curve,undefined);")

if __name__=='__main__':unittest.main()
