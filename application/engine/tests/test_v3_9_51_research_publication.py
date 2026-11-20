"""Research CLI evidence preservation, path ownership and no-fold config validation."""
import contextlib,io,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import research_backtest as research
import fib_fvg_research_cli as fvg
from event_backtester import BacktestConfig
from walk_forward import run_walk_forward

def candles(tf='15min',rows=30):
    return pd.DataFrame({'Open':[100.]*rows,'High':[101.]*rows,'Low':[99.]*rows,'Close':[100.]*rows,'Volume':[10.]*rows},index=pd.date_range('2025-01-01',periods=rows,freq=tf,tz='UTC'))

class ResearchPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.bars=self.root/'bars.csv';candles().to_csv(self.bars,index_label='time')
        self.htf=self.root/'h1.csv';candles('60min',8).to_csv(self.htf,index_label='time')
        self.news=self.root/'news.csv';self.news.write_text('time_utc,currency,impact,title\n2025-01-01T00:45:00+00:00,USD,HIGH,event\n')
        self.output=self.root/'result.json'
    def cli(self,kind='research',source=None,output=None,extra=(),engine_hook=None,fvg_hook=None):
        module=research if kind=='research' else fvg
        argv=[kind,str(source if source is not None else self.bars),'--output',str(output if output is not None else self.output),*extra]
        with patch('sys.argv',argv),contextlib.redirect_stdout(io.StringIO()),patch.object(research.EventBacktester,'run',return_value=[],side_effect=engine_hook),patch.object(fvg,'backtest_fvg_timeframe',return_value={'status':'INSUFFICIENT_SAMPLE','sample_size':0,'metrics':{}},side_effect=fvg_hook):module.main()
    def reject_preserving(self,kind,output,extra=()):
        before={p:p.read_bytes() for p in [self.bars,self.htf,self.news]}
        with self.assertRaises(ValueError):self.cli(kind,output=output,extra=extra)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
    def test_research_output_cannot_replace_base_csv(self):self.reject_preserving('research',self.bars)
    def test_research_output_cannot_replace_additional_frame(self):self.reject_preserving('research',self.htf,('--frame','H1='+str(self.htf)))
    def test_research_output_cannot_replace_news_evidence(self):self.reject_preserving('research',self.news,('--news-calendar',str(self.news)))
    def test_fvg_output_cannot_replace_base_csv(self):self.reject_preserving('fvg',self.bars)
    def test_research_output_symlink_alias_rejects(self):
        alias=self.root/'alias';alias.symlink_to(self.bars);self.reject_preserving('research',alias)
    def test_fvg_output_hardlink_alias_rejects(self):
        alias=self.root/'alias';os.link(self.bars,alias);self.reject_preserving('fvg',alias)
    def relative_inputs(self,kind):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(elsewhere)
            with patch('runtime_utils.PROJECT_DIR',self.root):self.cli(kind,source='bars.csv',output='result.json')
            self.assertTrue(self.output.exists());self.assertFalse((elsewhere/'result.json').exists())
        finally:os.chdir(cwd)
    def test_research_relative_inputs_follow_project_root(self):self.relative_inputs('research')
    def test_fvg_relative_inputs_follow_project_root(self):self.relative_inputs('fvg')
    def test_research_output_does_not_create_unrelated_cwd_directory(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(elsewhere)
            with patch('runtime_utils.PROJECT_DIR',self.root):self.cli(output='reports/result.json')
            self.assertTrue((self.root/'reports/result.json').exists());self.assertFalse((elsewhere/'reports').exists())
        finally:os.chdir(cwd)
    def test_no_fold_walk_forward_still_validates_warmup_type(self):
        with self.assertRaises(ValueError):run_walk_forward(candles(),lambda _:[],BacktestConfig(warmup_bars=True))
    def test_no_fold_walk_forward_still_validates_spread(self):
        for cfg in [BacktestConfig(spread=float('nan')),BacktestConfig(spread_column='missing')]:
            with self.subTest(cfg=cfg),self.assertRaises(ValueError):run_walk_forward(candles(),lambda _:[],cfg)
    def test_invalid_no_fold_cli_cannot_replace_previous_report(self):
        self.output.write_text('previous report')
        with self.assertRaises(ValueError):self.cli(extra=('--walk-forward','--spread','nan'))
        self.assertEqual(self.output.read_text(),'previous report')
    def test_news_symlink_output_alias_rejects(self):
        alias=self.root/'alias';alias.symlink_to(self.news);self.reject_preserving('research',alias,('--news-calendar',str(self.news)))
    def test_additional_frame_hardlink_output_alias_rejects(self):
        alias=self.root/'alias';os.link(self.htf,alias);self.reject_preserving('research',alias,('--frame','H1='+str(self.htf)))
    def test_dotdot_normalized_output_alias_rejects(self):
        (self.root/'sub').mkdir();self.reject_preserving('research',self.root/'sub/../bars.csv')
    def test_fvg_symlink_output_alias_rejects(self):
        alias=self.root/'alias';alias.symlink_to(self.bars);self.reject_preserving('fvg',alias)
    def test_research_alias_rejected_before_reading_source(self):
        with patch.object(research,'load_ohlc') as load:
            with self.assertRaises(ValueError):self.cli(output=self.bars)
            load.assert_not_called()
    def test_fvg_alias_rejected_before_reading_source(self):
        with patch.object(fvg,'read_ohlc_csv') as load:
            with self.assertRaises(ValueError):self.cli('fvg',output=self.bars)
            load.assert_not_called()
    def test_research_destination_rechecked_after_computation(self):
        alias=self.root/'alias';before=self.bars.read_bytes()
        def retarget(*args,**kwargs):alias.symlink_to(self.bars);return []
        with self.assertRaises(ValueError):self.cli(output=alias,engine_hook=retarget)
        self.assertEqual(self.bars.read_bytes(),before)
    def test_fvg_destination_rechecked_after_computation(self):
        alias=self.root/'alias';before=self.bars.read_bytes()
        def retarget(*args,**kwargs):alias.symlink_to(self.bars);return {'status':'INSUFFICIENT_SAMPLE','metrics':{}}
        with self.assertRaises(ValueError):self.cli('fvg',output=alias,fvg_hook=retarget)
        self.assertEqual(self.bars.read_bytes(),before)
    def test_relative_additional_frame_and_news_follow_project_root(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(elsewhere)
            with patch('runtime_utils.PROJECT_DIR',self.root):self.cli(source='bars.csv',output='result.json',extra=('--frame','H1=h1.csv','--news-calendar','news.csv'))
            import json
            self.assertEqual(set(json.loads(self.output.read_text())['data_quality']),{'M15','H1'})
        finally:os.chdir(cwd)
    def publication_failure(self,kind):
        self.output.write_text('previous report');before=self.bars.read_bytes()
        with patch('runtime_utils.os.replace',side_effect=OSError('disk failure')):
            with self.assertRaises(OSError):self.cli(kind)
        self.assertEqual(self.output.read_text(),'previous report');self.assertEqual(self.bars.read_bytes(),before)
        self.assertEqual(list(self.root.glob('result.json.*.tmp')),[])
    def test_research_disk_failure_preserves_report(self):self.publication_failure('research')
    def test_fvg_disk_failure_preserves_report(self):self.publication_failure('fvg')
    def test_invalid_ohlc_preserves_existing_report(self):
        self.bars.write_text('not a candle CSV\n');self.output.write_text('previous report')
        with self.assertRaises(ValueError):self.cli()
        self.assertEqual(self.output.read_text(),'previous report')
    def test_valid_no_fold_configuration_remains_empty(self):
        self.assertEqual(run_walk_forward(candles(),lambda _:[],BacktestConfig()),[])
    def test_invalid_base_confidence_not_repaired_by_trials(self):
        with self.assertRaises(ValueError):run_walk_forward(candles(),lambda _:[],BacktestConfig(warmup_bars=2,min_confidence=101),train_bars=10,test_bars=5,embargo_bars=0)
    def test_invalid_base_config_object_has_typed_error_without_folds(self):
        with self.assertRaises(ValueError):run_walk_forward(candles(),lambda _:[],None)
    def test_valid_cli_publication_preserves_all_source_bytes(self):
        before={p:p.read_bytes() for p in [self.bars,self.htf,self.news]}
        for kind in ['research','fvg']:
            with self.subTest(kind=kind):self.cli(kind);self.assertTrue(self.output.exists())
        self.assertEqual(before,{p:p.read_bytes() for p in before})
    def test_actual_single_run_cli_publishes_zero_trade_control(self):
        import json
        before=self.bars.read_bytes()
        with patch('sys.argv',['research',str(self.bars),'--output',str(self.output)]),contextlib.redirect_stdout(io.StringIO()):research.main()
        self.assertEqual(json.loads(self.output.read_text())['summary']['total_trades'],0)
        self.assertEqual(self.bars.read_bytes(),before)
    def test_actual_fvg_cli_publishes_valid_insufficient_sample_control(self):
        import json
        before=self.bars.read_bytes()
        with patch('sys.argv',['fvg',str(self.bars),'--timeframe','M15','--output',str(self.output)]),contextlib.redirect_stdout(io.StringIO()):fvg.main()
        result=json.loads(self.output.read_text());self.assertEqual(result['sample_size'],0)
        self.assertEqual(self.bars.read_bytes(),before)
    def test_missing_requested_news_preserves_existing_report(self):
        self.output.write_text('previous report')
        with self.assertRaises(ValueError):self.cli(extra=('--news-calendar',str(self.root/'missing.csv')))
        self.assertEqual(self.output.read_text(),'previous report')
    def test_library_csv_loader_keeps_caller_cwd_semantics(self):
        elsewhere=self.root/'elsewhere';elsewhere.mkdir();cwd=os.getcwd()
        try:
            os.chdir(self.root)
            with patch('runtime_utils.PROJECT_DIR',elsewhere):self.assertEqual(len(research.load_ohlc('bars.csv')),30)
        finally:os.chdir(cwd)
