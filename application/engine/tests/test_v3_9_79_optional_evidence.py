"""Optional simulation/regime evidence; no broker or native terminal."""
import copy,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import server
from report_validation import validate_report_metrics
from event_backtester import block_bootstrap_equity,summarize
from backtest import monte_carlo


def bootstrap():
    return block_bootstrap_equity([NS(pnl_r=2.),NS(pnl_r=-1.)],n_trades=4,n_simulations=5,seed=23)


class OptionalValidationTests(unittest.TestCase):
    def setUp(self):self.mc=bootstrap()
    def check(self,value):return validate_report_metrics({'monte_carlo':value})
    def test_real_bootstrap_unchanged(self):
        before=copy.deepcopy(self.mc);self.check(self.mc);self.assertEqual(self.mc,before)
    def test_real_legacy_model_unchanged(self):
        mc=monte_carlo(50,2,-1,n_trades=4,n_simulations=5);before=copy.deepcopy(mc)
        self.check(mc);self.assertEqual(mc,before);self.assertNotIn('historical_trades',mc)
    def test_percentage_types_and_bounds(self):
        for field in ('prob_profit','prob_terminal_half_loss','prob_ruin','max_drawdown_pct_p50','max_drawdown_pct_p95'):
            for bad in (None,True,False,'1',[],{},-.01,100.01,float('nan'),float('inf')):
                with self.subTest(field=field,bad=bad),self.assertRaises(ValueError):self.check({**self.mc,field:bad})
    def test_percentile_types_ranges_and_order(self):
        for field in ('p5','p25','p50','p75','p95'):
            for bad in (None,True,'0',-1,float('inf'),float('nan')):
                with self.subTest(field=field,bad=bad),self.assertRaises(ValueError):self.check({**self.mc,field:bad})
        with self.assertRaises(ValueError):self.check({**self.mc,'p5':self.mc['p95']+1})
    def test_simulation_count_contract(self):
        for field in ('n_simulations','n_trades','historical_trades','block_size'):
            for bad in (None,True,'1',-1,.5,2**53):
                with self.subTest(field=field,bad=bad),self.assertRaises(ValueError):self.check({**self.mc,field:bad})
        for field in ('n_simulations','n_trades','block_size'):
            with self.assertRaises(ValueError):self.check({**self.mc,field:0})
    def test_path_structure_and_values(self):
        for bad in (None,{},[[]],[None],[[1],[1,2]],[[True]],[[None]],[['100']],[[-1]],[[float('inf')]]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.check({**self.mc,'sample_curves':bad})
    def test_zero_and_empty_display_paths_remain_valid(self):
        for paths in ([],[[0]],[[100,0],[100,100]]):self.check({**self.mc,'sample_curves':paths})
        self.check({**self.mc,'p5':0,'p25':0,'p50':0,'p75':0,'p95':0,'prob_profit':0,'prob_ruin':100,'prob_terminal_half_loss':100})
    def test_legacy_alias_supported_without_new_key(self):
        mc=dict(self.mc);del mc['prob_terminal_half_loss'];self.check(mc)
        self.check({**mc,'prob_terminal_half_loss':0,'prob_ruin':100})
    def test_method_and_limits_not_coerced(self):
        for field in ('method','model_limits'):
            for bad in (None,True,123,[],{},'',' '):
                with self.assertRaises(ValueError):self.check({**self.mc,field:bad})
        self.check({**self.mc,'method':'<img>','model_limits':'<script>literal</script>'})
    def test_partial_and_absent_legacy_metadata_compatible(self):
        for value in ({},{'monte_carlo':None},{'monte_carlo':{}},{'monte_carlo':{'p50':0}}):
            validate_report_metrics(value)
    def test_non_object_simulation_rejected(self):
        for value in (True,False,0,'bootstrap',[]):
            with self.assertRaises(ValueError):self.check(value)
    def test_recorded_regime_numeric_values_are_not_coerced(self):
        for group in ('regime','regime_recommendations'):
            for field in ('adx','confidence_adj'):
                for bad in (None,True,False,'12',[],{},float('nan'),float('inf')):
                    with self.subTest(group=group,field=field),self.assertRaises(ValueError):validate_report_metrics({group:{'M5':{field:bad}}})
            for bad in (-1,101):
                with self.assertRaises(ValueError):validate_report_metrics({group:{'M5':{'adx':bad}}})
    def test_regime_structure_and_strategy_lists(self):
        for value in (None,[],{'M5':None},{'M5':12},{'M5':{'best':'one'}},{'M5':{'avoid':[1]}}):
            with self.assertRaises(ValueError):validate_report_metrics({'regime':value})
        validate_report_metrics({'regime':{'M5':'RANGING'},'regime_recommendations':{'M5':{'best':['<img>'],'avoid':[]}}})
    def test_zero_recorded_values_preserved(self):
        value={'regime_recommendations':{'M5':{'adx':0,'confidence_adj':0}}};before=copy.deepcopy(value)
        validate_report_metrics(value);self.assertEqual(value,before)
    def test_simulation_percentage_boundaries_are_valid(self):
        for number in (0,100):self.check({**self.mc,'prob_profit':number,'prob_terminal_half_loss':number,'prob_ruin':number})


class OptionalAPITests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.token=server.api_token;self.addCleanup(self.restore)
        server.api_token='';server.bt_state.update(running=False,step='done',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'report.json'
        self.patcher=patch.object(server,'RESULTS_FILE',self.path);self.patcher.start();self.addCleanup(self.patcher.stop)
        self.base=summarize([]);self.mc=bootstrap()
    def restore(self):server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
    def request(self):
        with server.app.test_client() as c:return c.get('/api/backtest/results')
    def unavailable(self):
        r=self.request();self.assertEqual(r.status_code,503);self.assertIs(r.get_json()['ready'],False);self.assertNotIn('total_r',r.get_json())
    def test_current_invalid_simulation_never_falls_back(self):
        self.path.write_text(json.dumps(self.base))
        for field,bad in [('p95',None),('prob_profit',140),('sample_curves',[['100']])]:
            server.bt_state['results']={**self.base,'monte_carlo':{**self.mc,field:bad}};self.unavailable()
    def test_saved_invalid_simulation_rejected(self):
        self.path.write_text(json.dumps({**self.base,'monte_carlo':{**self.mc,'p5':None}}));self.unavailable()
    def test_real_bootstrap_is_returned_unchanged(self):
        server.bt_state['results']={**self.base,'monte_carlo':self.mc};r=self.request()
        self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['monte_carlo'],self.mc)
    def test_real_legacy_model_is_returned_unchanged(self):
        mc=monte_carlo(50,2,-1,n_trades=4,n_simulations=5)
        server.bt_state['results']={**self.base,'monte_carlo':mc};r=self.request()
        self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['monte_carlo'],mc)
    def test_invalid_recorded_adx_rejected(self):
        server.bt_state['results']={**self.base,'regime_recommendations':{'M5':{'adx':'12','confidence_adj':0}}};self.unavailable()
    def test_zero_recorded_adx_and_adjustment_survive(self):
        rows={'M5':{'adx':0,'confidence_adj':0}}
        server.bt_state['results']={**self.base,'regime_recommendations':rows};r=self.request()
        self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['regime_recommendations'],rows)
    def test_valid_refresh_after_invalid_metadata(self):
        server.bt_state['results']={**self.base,'monte_carlo':{**self.mc,'p95':None}};self.unavailable()
        server.bt_state['results']={**self.base,'monte_carlo':self.mc};self.assertIs(self.request().get_json()['ready'],True)
