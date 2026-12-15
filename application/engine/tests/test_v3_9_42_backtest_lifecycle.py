"""Standalone backtest lifecycle and executed page functions with doubles."""
import copy,json,re,shutil,subprocess,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import server
from test_v3_9_27_calibration_research import candles,trade

class BacktestWorkerTests(unittest.TestCase):
    def setUp(self):
        self.saved=copy.deepcopy(server.bt_state);self.stop=server._server_stop.is_set();self.token=server.api_token
        self.addCleanup(self.restore);server._server_stop.clear();server.api_token='';server.bt_state.update(running=False,progress=0,step='idle',message='',error='',results=None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'result.json'
        self.feed=NS(symbol='BTCUSDm',connect=Mock(return_value=True),disconnect=Mock(),get_ohlcv=Mock(return_value=candles()),get_tick=Mock(return_value={'bid':100.,'ask':101.,'time':datetime.now(timezone.utc)}))
    def restore(self):
        server.bt_state.clear();server.bt_state.update(self.saved);server.api_token=self.token
        server._server_stop.set() if self.stop else server._server_stop.clear()
    def launch(self,owner,engine=None):
        with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',return_value=self.feed,create=True),patch.object(server,'_web_workers',owner),patch.object(server,'RESULTS_FILE',self.path),patch('event_backtester.EventBacktester',engine or Mock(return_value=NS(run=Mock(return_value=[]),rejections={}))),patch('backtest.detect_regime',return_value={'regime':'NEUTRAL'}),server.app.test_client() as c:return c.post('/api/backtest/run')
    def test_fatal_worker_exit_does_not_leave_running_forever(self):
        captured=[];owner=NS(auxiliary_busy=False,start_auxiliary=lambda f:captured.append(f));self.launch(owner)
        self.feed.connect.side_effect=SystemExit('native exit')
        with patch.object(server,'MT5Feed',return_value=self.feed,create=True),self.assertRaises(SystemExit):captured[0]()
        self.assertFalse(server.bt_state['running']);self.assertEqual(server.bt_state['step'],'error');self.feed.disconnect.assert_called_once()
    def test_fatal_startup_does_not_leave_running_forever(self):
        with self.assertRaises(KeyboardInterrupt):self.launch(NS(auxiliary_busy=False,start_auxiliary=Mock(side_effect=KeyboardInterrupt())))
        self.assertFalse(server.bt_state['running']);self.assertEqual(server.bt_state['step'],'error')
    def test_unformattable_exception_is_diagnosed(self):
        class Broken(Exception):
            def __str__(self):raise RuntimeError('formatting failed')
        self.feed.connect.side_effect=Broken()
        try:self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()))
        except RuntimeError:pass
        self.assertFalse(server.bt_state['running']);self.assertIn('unavailable error message',server.bt_state['error'])
    def test_valid_zero_trade_run_is_completed_not_threshold_advice(self):
        r=self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()));self.assertEqual(r.status_code,200)
        self.assertEqual(server.bt_state['step'],'done');self.assertTrue(self.path.exists());d=json.loads(self.path.read_text());self.assertEqual(d['total_trades'],0);self.assertFalse(d['adequate_sample']);self.assertNotIn('lower',json.dumps(d).lower())
    def test_completed_report_discloses_partial_timeframe_coverage(self):
        self.feed.get_ohlcv.side_effect=lambda tf,**kw:None if tf=='H1' else candles()
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()),Mock(return_value=NS(run=Mock(return_value=[trade()]),rejections={})))
        d=server.bt_state['results'];self.assertIsNotNone(d);coverage=d['engine']['history_coverage'];self.assertEqual(coverage['requested_timeframes'],['M5','M15','H1']);self.assertIn('H1',coverage['skipped_timeframes']);self.assertFalse(coverage['complete'])
    def test_status_does_not_duplicate_full_results_payload(self):
        server.bt_state.update(results={'large':'x'*10000},step='done')
        with server.app.test_client() as c:d=c.get('/api/backtest/status').get_json()
        self.assertNotIn('results',d);self.assertEqual(d['step'],'done')

    def test_ordinary_startup_exception_returns_503_and_resets_state(self):
        r=self.launch(NS(auxiliary_busy=False,start_auxiliary=Mock(side_effect=ValueError('allocation'))));self.assertEqual(r.status_code,503);self.assertFalse(server.bt_state['running']);self.assertIn('allocation',r.get_json()['error'])
    def test_all_histories_below_entry_requirement_do_not_publish(self):
        self.feed.get_ohlcv.return_value=candles().iloc[:150]
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()));self.assertEqual(server.bt_state['step'],'error');self.assertFalse(self.path.exists());self.feed.get_tick.assert_not_called()
    def test_zero_trade_report_keeps_rules_and_has_no_bootstrap(self):
        configs=[]
        def engine(config):configs.append(config);return NS(run=Mock(return_value=[]),rejections={'low_confidence':2})
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()),engine);d=server.bt_state['results'];self.assertNotIn('monte_carlo',d);self.assertEqual(configs[0].min_confidence,68.);self.assertEqual(d['engine']['rejections']['M5']['low_confidence'],2)
    def test_complete_coverage_records_sample_bounds(self):
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()));coverage=server.bt_state['results']['engine']['history_coverage'];self.assertTrue(coverage['complete']);self.assertEqual(coverage['loaded_timeframes']['M5']['bars'],200);self.assertTrue(coverage['loaded_timeframes']['M5']['first_bar_utc'].endswith('+00:00'))
    def test_publication_failure_cannot_mark_done(self):
        with patch.object(server,'atomic_json_write',side_effect=OSError('disk')):self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()))
        self.assertEqual(server.bt_state['step'],'error');self.assertFalse(server.bt_state['running']);self.assertIsNone(server.bt_state['results']);self.assertFalse(self.path.exists())
    def test_shutdown_still_cancels_zero_trade_publication(self):
        def engine(config):
            def run(*a,**k):server._server_stop.set();return []
            return NS(run=run,rejections={})
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:f()),engine);self.assertEqual(server.bt_state['step'],'error');self.assertFalse(self.path.exists())
    def test_fatal_worker_exit_is_preserved_for_owner_diagnostics(self):
        from web_workers import WebWorkers
        owner=WebWorkers({'unused':lambda e:None});captured=[]
        self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:captured.append(f)));self.feed.connect.side_effect=SystemExit('exit')
        with patch.object(server,'MT5Feed',return_value=self.feed,create=True):owner._run('backtest',captured[0],auxiliary=True)
        self.assertFalse(server.bt_state['running']);self.assertIn('SystemExit',owner.failures[0][1])
    def test_results_do_not_fallback_after_fatal_exit(self):
        captured=[];self.launch(NS(auxiliary_busy=False,start_auxiliary=lambda f:captured.append(f)));self.path.write_text('{"old":true}');self.feed.connect.side_effect=SystemExit()
        with patch.object(server,'MT5Feed',return_value=self.feed,create=True),self.assertRaises(SystemExit):captured[0]()
        with patch.object(server,'RESULTS_FILE',self.path),server.app.test_client() as c:r=c.get('/api/backtest/results')
        self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready']);self.assertNotIn('old',r.get_json())

@unittest.skipUnless(shutil.which('node'),'Node required for executed backtest page functions')
class BacktestPageTests(unittest.TestCase):
    def run_js(self,names,commands,payload=None,ok=True):
        text=(Path(__file__).resolve().parents[1]/'backtest.html').read_text()+(Path(__file__).resolve().parents[1]/'backtest_shared.js').read_text()
        def extract(name):
            m=re.search(r'^(?:async )?function '+re.escape(name)+r'\(',text,re.M)
            if not m:raise AssertionError('Missing function '+name)
            tail=text[m.start():];end=re.search(r'^}',tail,re.M);return tail[:end.end()]
        helpers=['btFetchJSON','btEscape','mcPointwiseMedian','btPointwiseMedian','stopPolling','backtestFailure','clearResultVisuals','btFR','btCol','btValidateSummary','btEquityValues','btMcMetadataValid','btMcEvidence','btRenderRegimeInto','btStatusLine','btAdequacyFragment']  # Round 101: loadResults calls btStatusLine, which calls btAdequacyFragment
        sources=[extract(n) for n in helpers if n not in names and re.search(r'^(?:async )?function '+n+r'\(',text,re.M)]+[extract(n) for n in names]
        if 'renderStratTable' in names:  # Round 77: render/paint split for sorting
            sources.insert(0,re.search(r'^let stratEntries=.*$',text,re.M).group(0));sources.append(extract('paintStratTable'))
        prefix=r'''
const window={Chart:{}};const elements={};const document={getElementById(id){return elements[id]??={style:{display:'block'},textContent:'',innerHTML:'old',disabled:true,classList:{add(){},remove(){}}};},querySelectorAll(){return[];},querySelector(){return null;}};
let pollTimer=null,pollBusy=false,btUiGeneration=0,resultRequest=0,startBusy=false;
let eqChart=null,mcChart=null,typeChart=null,stratChart=null;
const timers=[],deadlines=[];function setInterval(fn){timers.push(fn);return timers.length;}function setTimeout(fn,ms){if(ms===8000){deadlines.push(fn);return -deadlines.length;}timers.push(fn);return timers.length;}function clearInterval(){}function clearTimeout(){}
let rendered=[];function renderModelScope(){}function renderEquityScope(){}function renderStats(d){rendered.push(d.total_trades);}function renderEquity(){}function renderMC(){}function renderStratTable(){}function renderTypeChart(){}function renderStratChart(){}function renderRegime(){}function showProgress(){}function updateProgress(){}function col(){return 'gray';}
'''
        prefix+=f"let fetch=async()=>({{ok:{str(ok).lower()},status:{200 if ok else 503},json:async()=>({json.dumps(payload if payload is not None else {'ready':False,'error':'blocked'})}),text:async()=>'<img src=x onerror=bad>'}});\n"
        script=prefix+'\n'.join(sources)+'\n(async()=>{'+commands+'})().catch(e=>{console.error(e);process.exit(1)});'
        r=subprocess.run(['node','-e',script],capture_output=True,text=True,timeout=10);self.assertEqual(r.returncode,0,r.stderr)
    def test_explicit_ready_true_is_required(self):
        self.run_js(['loadResults'],"await loadResults();if(rendered.length)throw Error('rendered missing readiness');",{'total_trades':3})
    def test_blocked_results_release_button_and_hide_old_metrics(self):
        self.run_js(['loadResults'],"await loadResults();if(document.getElementById('run-btn').disabled||document.getElementById('results').style.display!=='none')throw Error('stale/stuck');")
    def test_network_error_releases_button_and_hides_results(self):
        self.run_js(['loadResults'],"fetch=async()=>{throw Error('offline')};await loadResults();if(document.getElementById('run-btn').disabled||document.getElementById('results').style.display!=='none')throw Error('stale/stuck');")
    def test_superseded_result_response_cannot_replace_new_result(self):
        self.run_js(['loadResults'],"const pending=[];fetch=()=>new Promise(r=>pending.push(r));const a=loadResults(),b=loadResults();pending[1]({ok:true,json:async()=>({ready:true,total_trades:2})});await b;pending[0]({ok:true,json:async()=>({ready:true,total_trades:1})});await a;if(rendered.length!==1||rendered[0]!==2)throw Error('stale result');")
    def test_failed_start_message_is_literal_text(self):
        self.run_js(['startBacktest'],"await startBacktest();if(document.getElementById('error-panel').innerHTML.includes('<img'))throw Error('raw markup');",{},False)
    def test_start_hides_previous_results_even_if_start_fails(self):
        self.run_js(['startBacktest'],"await startBacktest();if(document.getElementById('results').style.display!=='none')throw Error('stale displayed');",{},False)
    def test_poll_error_is_visible_and_releases_button(self):
        self.run_js(['startPolling'],"startPolling();await timers[0]();if(document.getElementById('run-btn').disabled)throw Error('stuck');",{'error':'storage'},False)
    def test_poll_does_not_overlap_slow_status_requests(self):
        self.run_js(['startPolling'],"let count=0,release;fetch=()=>{count++;return new Promise(r=>release=r)};startPolling();const a=timers[0](),b=timers[0]();if(count!==1)throw Error('overlap');release({ok:true,json:async()=>({running:true,step:'loading',progress:1})});await Promise.all([a,b]);")
    def test_strategy_names_are_not_html(self):
        self.run_js(['renderStratTable'],"renderStratTable({'<img src=x onerror=bad>':{total:1,win_rate:0,total_r:-1,avg_r:-1}});if(document.getElementById('strat-tbody').innerHTML.includes('<img'))throw Error('markup');")
    def test_regime_names_and_recommendations_are_not_html(self):
        self.run_js(['renderRegime'],"renderRegime({'<img>':{regime:'<img>',description:'<img>',best:['<img>'],avoid:['<img>']}});if(document.getElementById('regime-grid').innerHTML.includes('<img>'))throw Error('markup');")
    def test_duplicate_start_is_not_sent_twice(self):
        self.run_js(['startBacktest'],"let count=0,release;fetch=()=>{count++;return new Promise(r=>release=r)};const a=startBacktest(),b=startBacktest();if(count!==1)throw Error('duplicate');release({ok:false,status:503,text:async()=> 'fail',json:async()=>({error:'fail'})});await Promise.all([a,b]);")
    def test_missing_optional_panels_are_cleared_between_results(self):
        self.run_js(['loadResults'],"let destroyed=0;mcChart={destroy(){destroyed++}};document.getElementById('regime-grid').innerHTML='old';await loadResults();if(!destroyed||document.getElementById('regime-grid').innerHTML==='old')throw Error('old panels');",{'ready':True,'total_trades':0})
    def test_valid_explicit_ready_report_is_rendered(self):
        self.run_js(['loadResults'],"await loadResults();if(rendered[0]!==3||document.getElementById('results').style.display!=='block')throw Error('not rendered');",{'ready':True,'total_trades':3,'generated':'2025','win_rate':50})
    def test_ready_report_over_http_error_is_not_rendered(self):
        self.run_js(['loadResults'],"await loadResults();if(rendered.length||document.getElementById('run-btn').disabled)throw Error('error rendered');",{'ready':True,'total_trades':3},False)
    def test_running_results_resume_polling_without_stale_metrics(self):
        self.run_js(['loadResults','startPolling'],"await loadResults();if(!timers.length||!document.getElementById('run-btn').disabled||rendered.length)throw Error('running mishandled');",{'ready':False,'running':True})
    def test_initial_running_status_does_not_read_previous_results(self):
        self.run_js(['checkRunningStatus','loadResults','startPolling'],"let calls=0;fetch=async()=>{calls++;return {ok:true,json:async()=>({running:true,step:'loading',progress:10})}};await checkRunningStatus();if(calls!==1||!timers.length||rendered.length)throw Error('startup race');")
    def test_idle_initial_status_reads_saved_report_once(self):
        self.run_js(['checkRunningStatus','loadResults'],"let calls=0;fetch=async()=>({ok:true,json:async()=>++calls===1?{running:false,step:'idle',progress:0}:{ready:true,total_trades:0,result_source:'persisted_previous_run'}});await checkRunningStatus();if(calls!==2||rendered.length!==1)throw Error('init');")
    def test_poll_failure_details_are_literal_text(self):
        self.run_js(['startPolling'],"startPolling();await timers[0]();if(document.getElementById('error-panel').innerHTML.includes('<img'))throw Error('markup');",{'running':False,'step':'error','error':'<img src=x onerror=bad>'})
    def test_completed_poll_loads_results_and_does_not_schedule_next_poll(self):
        self.run_js(['startPolling','loadResults'],"let calls=0;fetch=async()=>({ok:true,json:async()=>++calls===1?{running:false,step:'done',progress:100}:{ready:true,total_trades:0}});startPolling();await timers[0]();if(calls!==2||timers.length!==1||rendered.length!==1)throw Error('completion');")
    def test_unknown_idle_poll_is_visible_not_infinite_wait(self):
        self.run_js(['startPolling'],"startPolling();await timers[0]();if(document.getElementById('run-btn').disabled)throw Error('stuck idle');",{'running':False,'step':'idle','progress':0})
    def test_report_rendering_exception_does_not_leave_enabled_readiness(self):
        self.run_js(['loadResults'],"renderStats=()=>{throw Error('bad schema')};await loadResults();if(document.getElementById('results').style.display!=='none'||document.getElementById('run-btn').disabled)throw Error('partial displayed');",{'ready':True,'total_trades':1})
    def test_start_invalidates_older_result_response(self):
        self.run_js(['loadResults','startBacktest','startPolling'],"let resolve;fetch=(url)=>url.includes('/results')?new Promise(r=>resolve=r):Promise.resolve({ok:true,json:async()=>({status:'started'})});const old=loadResults();await startBacktest();resolve({ok:true,json:async()=>({ready:true,total_trades:9})});await old;if(rendered.length)throw Error('old run rendered');")
    def test_absent_chart_library_keeps_report_numbers_available(self):
        self.run_js(['loadResults','renderEquity','renderMC','renderTypeChart','renderStratChart'],"window.Chart=null;await loadResults();if(rendered.length!==1||!document.getElementById('run-coverage').textContent.includes('Chart library unavailable'))throw Error('CDN failure hides numbers');",{'ready':True,'total_trades':0,'monte_carlo':{'sample_curves':[]}})
    def test_strategy_win_rate_cannot_inject_style(self):
        self.run_js(['renderStratTable'],"let rejected=false;try{renderStratTable({probe:{total:1,win_rate:'1%\" onclick=bad',total_r:1,avg_r:1}})}catch(e){rejected=true}if(!rejected)throw Error('bad rate accepted');")
    def test_chart_cleanup_exception_releases_start_guard(self):
        self.run_js(['startBacktest'],"eqChart={destroy(){throw Error('plugin cleanup')}};await startBacktest();if(startBusy||document.getElementById('run-btn').disabled||document.getElementById('results').style.display!=='none')throw Error('stuck cleanup');")
    def test_obsolete_poll_failure_cannot_stop_new_poll_generation(self):
        self.run_js(['startPolling'],"let release;fetch=()=>new Promise(r=>release=r);startPolling();const old=timers[0]();startPolling();release({ok:false,json:async()=>({error:'obsolete'})});await old;if(!document.getElementById('run-btn').disabled||timers.length!==2)throw Error('obsolete failure applied');")
