"""Bootstrap precision/reproducibility and executed frontend-statistic tests."""
import json,re,shutil,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from event_backtester import block_bootstrap_equity
from node_harness import extract_function, run_node

class BootstrapBoundaryTests(unittest.TestCase):
    def run_bootstrap(self,values=(1.,),**kwargs):
        settings={'n_simulations':2,'n_trades':2,'seed':23};settings.update(kwargs)
        return block_bootstrap_equity([NS(pnl_r=x) for x in values],**settings)
    def test_none_seed_cannot_disable_repeatability(self):
        with self.assertRaises(ValueError):self.run_bootstrap(seed=None)
    def test_boolean_seed_not_integer_control(self):
        with self.assertRaises(ValueError):self.run_bootstrap(seed=True)
    def test_fractional_seed_not_integer_control(self):
        with self.assertRaises(ValueError):self.run_bootstrap(seed=1.5)
    def test_text_seed_not_integer_control(self):
        with self.assertRaises(ValueError):self.run_bootstrap(seed='23')
    def test_nonzero_risk_fraction_cannot_underflow_to_zero(self):
        with self.assertRaises(ValueError):self.run_bootstrap(risk_pct=5e-324)
    def test_nonzero_initial_risk_stake_cannot_underflow_to_zero(self):
        with self.assertRaises(ValueError):self.run_bootstrap(initial_balance=5e-324,risk_pct=1.)
    def test_nonzero_return_cannot_underflow_into_flat_change(self):
        with self.assertRaises(ValueError):self.run_bootstrap(values=(5e-324,),initial_balance=1.,risk_pct=1.)
    def test_nonzero_change_cannot_disappear_when_added_to_equity(self):
        with self.assertRaises(ValueError):self.run_bootstrap(values=(1e-20,))

    def test_integer_seed_is_reported_and_repeatable(self):
        a=self.run_bootstrap(values=(-1.,2.),seed=7);b=self.run_bootstrap(values=(-1.,2.),seed=7)
        self.assertEqual(a,b);self.assertEqual(a['seed'],7)
    def test_negative_integer_seed_supported(self):self.assertEqual(self.run_bootstrap(seed=-7)['seed'],-7)
    def test_zero_integer_seed_supported(self):self.assertEqual(self.run_bootstrap(seed=0)['seed'],0)
    def test_legitimate_zero_returns_remain_flat(self):
        d=self.run_bootstrap(values=(0.,));self.assertEqual(d['p50'],10000.);self.assertEqual(d['prob_profit'],0.)
    def test_bankruptcy_is_absorbing_without_precision_error(self):
        for initial in [10000.,5e-324]:
            with self.subTest(initial=initial):
                d=self.run_bootstrap(values=(-2.,),risk_pct=100.,initial_balance=initial)
                self.assertEqual(d['p50'],0.);self.assertEqual(d['prob_terminal_half_loss'],100.)
    def test_exact_half_balance_is_not_strictly_below_half(self):
        d=self.run_bootstrap(values=(-.5,),risk_pct=100.,n_trades=1)
        self.assertEqual(d['p50'],5000.);self.assertEqual(d['prob_terminal_half_loss'],0.)
    def test_recovered_path_is_not_terminal_half_loss(self):
        from unittest.mock import patch
        with patch('event_backtester.random.Random') as rng:
            rng.return_value.randrange.return_value=0
            d=self.run_bootstrap(values=(-.6,3.),risk_pct=100.,block_size=2)
        self.assertEqual(d['p50'],16000.);self.assertEqual(d['prob_terminal_half_loss'],0.);self.assertEqual(d['max_drawdown_pct_p50'],60.)
    def test_timestamped_returns_still_sort_by_exit(self):
        rows=[NS(pnl_r=2.,exit_time='2025-01-02T00:00:00Z'),NS(pnl_r=-1.,exit_time='2025-01-01T00:00:00Z')]
        kw=dict(n_trades=5,n_simulations=3,seed=4)
        self.assertEqual(block_bootstrap_equity(rows,**kw),block_bootstrap_equity(list(reversed(rows)),**kw))
    def test_nonfinite_return_still_rejects(self):
        with self.assertRaises(ValueError):self.run_bootstrap(values=(float('nan'),))
    def test_oversized_seed_cannot_escape_strict_numeric_envelope(self):
        with self.assertRaises(ValueError):self.run_bootstrap(seed=10**400)

class BootstrapFrontendTests(unittest.TestCase):
    def run_js(self,page,body):
        if not shutil.which('node'):self.fail('Node required for renderer regressions')
        text=Path(page).read_text()+Path(page).with_name('backtest_shared.js').read_text();name='btRenderMC' if page=='dashboard.html' else 'renderMC'
        functions=[]
        for f in ['btEscape','btPointwiseMedian','mcPointwiseMedian','btMcMetadataValid','btMcEvidence',name]:
            if not re.search(r'^function '+f+r'\(',text,re.M):continue
            functions.append(extract_function(text,f))
        fixture={'sample_curves':[[100,100],[100,101],[100,1000]],'p5':100,'p50':101,'p95':1000,'prob_profit':50,'prob_ruin':25,'n_simulations':3,'historical_trades':3,'block_size':1}
        setup='''let rendered;let btMcChart=null,mcChart=null;const elements={};const document={getElementById(id){return elements[id]||(elements[id]={innerHTML:'',style:{},getContext(){return {}}});}};class Chart{constructor(ctx,cfg){rendered=cfg;}destroy(){}};const window={Chart};const PALETTE={blue:'#8ac0ff',bitcoin:'#f0b429',grid:'#1c2a42',green:'#88ddba',muted:'#7893ad',candleDown:'#e88ca0'};const paletteRgba=(hex,a)=>{const n=parseInt(String(hex).slice(1),16);return 'rgba('+((n>>16)&255)+','+((n>>8)&255)+','+(n&255)+','+a+')'};const themeChartDefaults=()=>{};'''
        script=setup+'\n'+'\n'.join(functions)+'\nconst mc='+json.dumps(fixture)+';\n'+body.replace('RENDER',name)
        result=run_node(script,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_dashboard_uses_pointwise_median_not_mean(self):
        self.run_js('dashboard.html',"RENDER(mc);if(rendered.data.datasets.at(-1).data[1]!==101)throw Error('mean masquerades as median');")
    def test_standalone_uses_pointwise_median_not_mean(self):
        self.run_js('backtest.html',"RENDER(mc);if(rendered.data.datasets.at(-1).data[1]!==101)throw Error('mean masquerades as median');")
    def test_missing_curve_point_not_zero_imputed(self):
        self.run_js('backtest.html',"mc.sample_curves[1].pop();let rejected=false;try{RENDER(mc)}catch(e){rejected=true}if(!rejected)throw Error('missing point became zero');")
    def test_dashboard_does_not_call_terminal_half_loss_ruin(self):
        self.run_js('dashboard.html',"RENDER(mc);if(elements['bt-mc-note'].innerHTML.includes('Ruin risk'))throw Error('terminal threshold labeled bankruptcy');")
    def test_even_number_of_paths_uses_middle_pair(self):
        self.run_js('backtest.html',"mc.sample_curves=[[100,0],[100,10],[100,30],[100,1000]];RENDER(mc);if(rendered.data.datasets.at(-1).data[1]!==20)throw Error('incorrect even median');")
    def test_legitimate_zero_point_is_not_missing(self):
        self.run_js('dashboard.html',"mc.sample_curves=[[100,0]];RENDER(mc);if(rendered.data.datasets.at(-1).data[1]!==0)throw Error('zero lost');")
    def test_nan_point_rejects(self):
        self.run_js('backtest.html',"mc.sample_curves[0][1]=NaN;let ok=false;try{RENDER(mc)}catch(e){ok=true}if(!ok)throw Error('NaN accepted');")
    def test_infinite_point_rejects(self):
        self.run_js('dashboard.html',"mc.sample_curves[0][1]=Infinity;let ok=false;try{RENDER(mc)}catch(e){ok=true}if(!ok)throw Error('Infinity accepted');")
    def test_negative_point_rejects(self):
        self.run_js('backtest.html',"mc.sample_curves[0][1]=-1;let ok=false;try{RENDER(mc)}catch(e){ok=true}if(!ok)throw Error('negative equity accepted');")
    def test_numeric_text_point_rejects(self):
        self.run_js('dashboard.html',"mc.sample_curves[0][1]='100';let ok=false;try{RENDER(mc)}catch(e){ok=true}if(!ok)throw Error('text accepted');")
    def test_sparse_point_rejects(self):
        self.run_js('backtest.html',"delete mc.sample_curves[0][1];let ok=false;try{RENDER(mc)}catch(e){ok=true}if(!ok)throw Error('sparse point accepted');")
    def test_empty_paths_leave_numbers_without_constructing_chart(self):
        self.run_js('dashboard.html',"mc.sample_curves=[];RENDER(mc);if(rendered)throw Error('invented chart');if(!elements['bt-mc-note'].innerHTML.includes('Median'))throw Error('numbers hidden');")
    def test_new_terminal_metric_preferred_over_legacy_alias(self):
        self.run_js('backtest.html',"mc.prob_terminal_half_loss=7;RENDER(mc);if(!elements['mc-note'].innerHTML.includes('>7%</span>'))throw Error('new field ignored');if(!rendered.data.datasets.at(-1).label.includes('Displayed-path'))throw Error('population overstated');")
    def test_legacy_probability_text_is_escaped_in_dashboard(self):
        self.run_js('dashboard.html',"mc.prob_ruin='<img src=x onerror=bad>';mc.prob_profit='<img>';RENDER(mc);if(elements['bt-mc-note'].innerHTML.includes('<img'))throw Error('markup injected');")
