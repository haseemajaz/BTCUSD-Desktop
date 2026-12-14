"""Historical read endpoints and executed dashboard functions with doubles."""
import io,json,re,shutil,sqlite3,subprocess,tempfile,unittest
from contextlib import redirect_stdout,closing
from pathlib import Path
from unittest.mock import patch
import database,server

class ReadEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.multiple(database,DB_PATH=Path(self.tmp.name)/'db.sqlite3',DATA_DIR=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        with redirect_stdout(io.StringIO()):database.init_db()
    def seed(self,**changes):
        row=dict(name='valid',direction='BULLISH',signal='BUY',timeframe='M1',entry=100,sl=99,tp=102,confidence=85);row.update(changes);database.save_all_signal(row)
    def request(self,path):
        with server.app.test_client() as c:return c.get(path)
    def test_invalid_limit_is_not_silently_clamped_or_success(self):
        for value in ['0','1001','bad','1.5','-1']:
            with self.subTest(value=value):self.assertEqual(self.request('/api/db/signals?limit='+value).status_code,400)
    def test_duplicate_signal_filter_is_rejected(self):
        self.assertEqual(self.request('/api/db/signals?tf=M1&tf=M5').status_code,400)
    def test_nonfinite_stored_signal_blocks_payload(self):
        self.seed()
        with closing(database.get_conn()) as c:c.execute('UPDATE all_signals SET confidence=?',(float('inf'),));c.commit()
        r=self.request('/api/db/signals');self.assertEqual(r.status_code,503);self.assertEqual(r.get_json()['signals'],[])
    def test_signal_read_error_is_structured_unavailable(self):
        with patch.object(database,'get_conn',side_effect=sqlite3.OperationalError('storage')):r=self.request('/api/db/signals')
        self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])
    def test_signal_failed_query_closes_owned_connection(self):
        c=database.get_conn();closed=[]
        class Spy:
            def __getattr__(self,k):return getattr(c,k)
            def execute(self,*a):raise sqlite3.OperationalError('query')
            def close(self):closed.append(True);c.close()
        try:
            with patch.object(database,'get_conn',return_value=Spy()):self.request('/api/db/signals')
            self.assertEqual(closed,[True])
        finally:
            if not closed:c.close()
    def test_signal_database_unavailable_returns_503(self):
        with patch.object(server,'DB_AVAILABLE',False):r=self.request('/api/db/signals')
        self.assertEqual(r.status_code,503)
    def test_stats_read_error_is_json_not_html(self):
        with patch.object(server,'get_db_stats',side_effect=sqlite3.OperationalError('storage')):r=self.request('/api/db/stats')
        self.assertEqual(r.status_code,503);self.assertIsInstance(r.get_json(),dict)
    def test_analytics_read_error_is_json_not_html(self):
        with patch.object(server,'get_backtest_analytics',side_effect=sqlite3.OperationalError('storage')):r=self.request('/api/db/backtest')
        self.assertEqual(r.status_code,503);self.assertIsInstance(r.get_json(),dict)

    def test_valid_signal_read_is_historical_not_live_approval(self):
        self.seed();r=self.request('/api/db/signals');self.assertEqual(r.status_code,200);d=r.get_json()
        self.assertTrue(d['ready']);self.assertFalse(d['live_entry_approval']);self.assertEqual(d['returned'],1);self.assertIn('historical',d['evidence_role']);json.dumps(d,allow_nan=False)
    def test_signal_filter_and_limit_are_consistent(self):
        self.seed(name='one');self.seed(name='two',timeframe='M5');self.seed(name='three')
        d=self.request('/api/db/signals?tf=m1&limit=1').get_json();self.assertEqual(d['returned'],1);self.assertEqual(d['signals'][0]['name'],'three');self.assertEqual(d['timeframe'],'M1')
    def test_bad_stored_signal_fields_block_selected_batch(self):
        self.seed()
        with closing(database.get_conn()) as c:original=dict(c.execute('SELECT * FROM all_signals').fetchone())
        changes=[('rr',99),('stop_loss',101),('signal','SELL'),('name',''),('notes',b'bad'),('confidence',-1),('fired_at','naive'),('fired_ts',float('inf'))]
        for key,value in changes:
            with self.subTest(key=key):
                with closing(database.get_conn()) as c:c.execute('UPDATE all_signals SET '+key+'=?',(value,));c.commit()
                r=self.request('/api/db/signals');self.assertEqual(r.status_code,503);self.assertEqual(r.get_json()['invalid_signal_records'],1)
                with closing(database.get_conn()) as c:c.execute('UPDATE all_signals SET '+key+'=?',(original[key],));c.commit()
        self.assertEqual(self.request('/api/db/signals').status_code,200)
    def test_future_signal_timestamp_is_blocked_read_only(self):
        from datetime import datetime,timedelta,timezone
        self.seed();future=datetime.now(timezone.utc)+timedelta(days=1)
        with closing(database.get_conn()) as c:c.execute('UPDATE all_signals SET fired_at=?,fired_ts=?',(future.isoformat(),future.timestamp()));c.commit()
        self.assertEqual(self.request('/api/db/signals').status_code,503)
        with closing(database.get_conn()) as c:self.assertEqual(c.execute('SELECT fired_at FROM all_signals').fetchone()[0],future.isoformat())
    def test_native_helper_parameters_are_validated_before_sql(self):
        with patch.object(database,'get_conn',side_effect=AssertionError('early connection')):
            for value in [True,0,1001,1.,'1',None]:
                with self.subTest(limit=value),self.assertRaises(ValueError):database.get_recent_signals(value)
            with self.assertRaises(ValueError):database.get_recent_signals(timeframe=[])
    def test_equal_record_times_use_descending_id_tie_break(self):
        self.seed(name='a');self.seed(name='b')
        with closing(database.get_conn()) as c:
            row=c.execute('SELECT fired_at,fired_ts FROM all_signals ORDER BY id LIMIT 1').fetchone();c.execute('UPDATE all_signals SET fired_at=?,fired_ts=?',tuple(row));c.commit()
        rows=self.request('/api/db/signals').get_json()['signals'];self.assertEqual([r['name'] for r in rows],['b','a'])
    def test_custom_sql_columns_are_not_exposed_in_signal_json(self):
        self.seed()
        with closing(database.get_conn()) as c:c.execute('ALTER TABLE all_signals ADD COLUMN private_note TEXT');c.execute("UPDATE all_signals SET private_note='not for endpoint'");c.commit()
        self.assertNotIn('private_note',self.request('/api/db/signals').get_json()['signals'][0])
    def test_selected_row_validation_is_not_entire_history_certification(self):
        self.seed(name='old')
        with closing(database.get_conn()) as c:c.execute('UPDATE all_signals SET confidence=?',(float('inf'),));c.commit()
        self.seed(name='new');r=self.request('/api/db/signals?limit=1');self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['signals'][0]['name'],'new')
        self.assertEqual(self.request('/api/db/signals?limit=2').status_code,503)
    def test_stats_are_raw_status_counts_and_unknowns_are_visible(self):
        sid=database.save_setup(dict(name='x',direction='BUY',timeframe='M1',entry=100,sl=99,tp=102,confidence=85))
        with closing(database.get_conn()) as c:c.execute("UPDATE setups SET outcome='other' WHERE id=?",(sid,));c.commit()
        d=self.request('/api/db/stats').get_json();self.assertEqual(d['unknown_outcomes'],1);self.assertIn('raw',d['scope']);self.assertEqual(d['total'],1)
    def test_stats_use_one_cross_table_sql_snapshot(self):
        database.save_setup(dict(name='x',direction='BUY',timeframe='M1',entry=100,sl=99,tp=102,confidence=85))
        original=database.get_conn;mutations=[]
        def mutate():
            with closing(sqlite3.connect(str(database.DB_PATH))) as c,c:
                c.execute("INSERT INTO setups (fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,take_profit,rr,confidence) SELECT fired_at,fired_ts,'later',direction,timeframe,entry,stop_loss,take_profit,rr,confidence FROM setups LIMIT 1")
            mutations.append(True)
        class Proxy:
            def __init__(self,c):self.c=c
            def __getattr__(self,k):return getattr(self.c,k)
            def execute(self,sql,*params):
                result=self.c.execute(sql,*params)
                if sql.startswith('SELECT COUNT(*)') and not mutations:
                    captured=result.fetchone();mutate();return type('Cursor',(),{'fetchone':lambda self:captured})()
                return result
        with patch.object(database,'get_conn',side_effect=lambda:Proxy(original())):d=database.get_db_stats()
        self.assertEqual(d['total'],1);self.assertEqual(d['pending'],1);self.assertEqual(mutations,[True])
    def test_stats_nonfinite_return_is_blocked_before_json(self):
        with patch.object(server,'get_db_stats',return_value={'total':float('inf')}):r=self.request('/api/db/stats')
        self.assertEqual(r.status_code,503);json.dumps(r.get_json(),allow_nan=False)
    def test_analytics_wrong_result_shape_is_unavailable(self):
        with patch.object(server,'get_backtest_analytics',return_value=[]):r=self.request('/api/db/backtest')
        self.assertEqual(r.status_code,503);self.assertFalse(r.get_json()['ready'])
    def test_noncanonical_and_duplicate_limit_queries_are_rejected(self):
        for query in ['limit=01','limit=+1','limit=1&limit=2','limit=','tf=BAD','limit=١']:
            with self.subTest(query=query):self.assertEqual(self.request('/api/db/signals?'+query).status_code,400)
    def test_blocked_analytics_preserves_validation_message(self):
        with patch.object(server,'get_backtest_analytics',return_value={'ready':False,'message':'Review history','validation_errors':[{'id':1}]}):r=self.request('/api/db/backtest')
        self.assertEqual(r.status_code,200);self.assertEqual(r.get_json()['message'],'Review history');self.assertFalse(r.get_json()['ready'])
    def test_asof_requires_aware_datetime_before_read(self):
        from datetime import datetime
        with patch.object(database,'get_conn',side_effect=AssertionError('early connection')),self.assertRaises(ValueError):database.get_recent_signals(as_of=datetime(2026,1,1))

@unittest.skipUnless(shutil.which('node'),'Node required for executed dashboard-function tests')
class DashboardReadTests(unittest.TestCase):
    def run_js(self,names,commands,payload=None,ok=False):
        page=(Path(__file__).resolve().parents[1]/'dashboard.html').read_text()+(Path(__file__).resolve().parents[1]/'backtest_shared.js').read_text()
        def extract(name):
            m=re.search(r'^(?:async )?function '+re.escape(name)+r'\(',page,re.M)
            if not m:raise AssertionError('function absent: '+name)
            tail=page[m.start():];end=re.search(r'^}',tail,re.M)
            return tail[:end.end()]
        sources=[]
        if re.search(r'^function btEscape\(',page,re.M):sources.append(extract('btEscape'))
        sources.extend(extract(name) for name in names)
        prefix=r'''
const elements={};const document={getElementById(id){return elements[id]??=( {style:{display:'block'},textContent:'',innerHTML:'old',disabled:false} );}};
let rendered=0,reloaded=0,errors=[];let btPollTimer=null;let btEqChart=null,btMcChart=null;let btLoadRequest=0,btClearing=false;
const SETUP_STATE={replayCache:{old:{total:1}}};const window={};
function btCol(){return "gray";}function btSetProg(){}function btStartPoll(){}function btError(m){errors.push(m);}function btLoadResults(){reloaded++;}
function dashboardWidgetVisible(){return true;} // Round 99 gate stub: the replay tests exercise the visible path; the hidden path is covered by test_round99_claims_hygiene.py
function btRenderStats(){rendered++;}function ensureChartJS(cb){cb();}function btRenderEquity(){}function btRenderMC(){}function btRenderStrategies(){}
function btRenderGrades(){}
function btRenderTF(){}
function btRenderRecentTrades(){}function btRenderRegime(){}
function confirm(){return true;}function setTimeout(){}function clearInterval(){}function setInterval(){return 1;}
'''
        prefix+=f"let fetch=async()=>({{ok:{str(ok).lower()},status:{200 if ok else 503},json:async()=>({json.dumps(payload or {'ready':False,'message':'blocked'})})}});\n"
        script=prefix+'\n'.join(sources)+'\n(async()=>{'+commands+'})().catch(e=>{console.error(e);process.exit(1)});'
        result=subprocess.run(['node','-e',script],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);return json.loads(result.stdout)
    def test_blocked_analytics_is_not_rendered_as_zero_performance(self):
        r=self.run_js(['btLoadResults'],"await btLoadResults();console.log(JSON.stringify({rendered,errors}));",ok=True)
        self.assertEqual(r['rendered'],0);self.assertTrue(r['errors'])
    def test_failed_replay_refresh_clears_old_statistics(self):
        r=self.run_js(['loadReplayStats'],"await loadReplayStats();console.log(JSON.stringify(SETUP_STATE.replayCache));")
        self.assertEqual(r,{})
    def test_clear_failure_does_not_reload_as_if_successful(self):
        r=self.run_js(['btClear'],"await btClear();console.log(JSON.stringify({reloaded,errors}));",payload={'error':'disk'})
        self.assertEqual(r['reloaded'],0);self.assertTrue(r['errors'])
    def test_error_message_is_escaped_before_html_rendering(self):
        r=self.run_js(['btError'],"btError('<img src=x>');console.log(JSON.stringify(elements['bt-idle'].innerHTML));")
        self.assertNotIn('<img',r);self.assertIn('&lt;img',r)
    def test_ready_historical_analytics_can_render(self):
        r=self.run_js(['btLoadResults'],"await btLoadResults();console.log(JSON.stringify({rendered,errors}));",payload={'ready':True,'by_strategy':{},'total_trades':1},ok=True)
        self.assertEqual(r['rendered'],1);self.assertEqual(r['errors'],[])
    def test_missing_ready_flag_is_not_implicit_approval(self):
        r=self.run_js(['btLoadResults'],"await btLoadResults();console.log(JSON.stringify({rendered,errors}));",payload={'total_trades':1},ok=True)
        self.assertEqual(r['rendered'],0);self.assertTrue(r['errors'])
    def test_http_failure_blocks_even_ready_body(self):
        r=self.run_js(['btLoadResults'],"await btLoadResults();console.log(JSON.stringify({rendered,errors}));",payload={'ready':True})
        self.assertEqual(r['rendered'],0);self.assertTrue(r['errors'])
    def test_replay_network_failure_clears_cache(self):
        r=self.run_js(['loadReplayStats'],"fetch=async()=>{throw new Error('offline')};await loadReplayStats();console.log(JSON.stringify(SETUP_STATE.replayCache));")
        self.assertEqual(r,{})
    def test_slow_replay_response_cannot_restore_after_new_block(self):
        commands="let release;let calls=0;fetch=async()=>{if(++calls===1)return new Promise(r=>release=r);return {ok:true,json:async()=>({ready:false})}};const old=loadReplayStats();await loadReplayStats();release({ok:true,json:async()=>({ready:true,by_strategy:{old:{total:1}}})});await old;console.log(JSON.stringify(SETUP_STATE.replayCache));"
        self.assertEqual(self.run_js(['loadReplayStats'],commands),{})
    def test_slow_analytics_response_cannot_overwrite_new_block(self):
        commands="let release;let calls=0;fetch=async()=>{if(++calls===1)return new Promise(r=>release=r);return {ok:true,json:async()=>({ready:false,message:'blocked'})}};const old=btLoadResults();await btLoadResults();release({ok:true,json:async()=>({ready:true,total_trades:1})});await old;console.log(JSON.stringify({rendered,errors}));"
        r=self.run_js(['btLoadResults'],commands);self.assertEqual(r['rendered'],0);self.assertEqual(len(r['errors']),1)
    def test_unavailable_panel_hides_old_metrics_and_keeps_refresh_label(self):
        r=self.run_js(['btError'],"btError('unavailable');console.log(JSON.stringify({display:elements['bt-data'].style.display,label:elements['bt-run-btn'].textContent}));")
        self.assertEqual(r['display'],'none');self.assertIn('Refresh',r['label'])
    def test_confirmed_clear_refreshes_once_and_invalidates_cache(self):
        r=self.run_js(['btClear'],"await btClear();console.log(JSON.stringify({reloaded,errors,cache:SETUP_STATE.replayCache}));",payload={'ok':True},ok=True)
        self.assertEqual(r['reloaded'],1);self.assertEqual(r['errors'],[]);self.assertEqual(r['cache'],{})
    def test_double_clear_click_sends_one_request(self):
        commands="let release;let calls=0;fetch=async()=>{calls++;return new Promise(r=>release=r)};const first=btClear();await btClear();release({ok:true,json:async()=>({ok:true})});await first;console.log(JSON.stringify({calls,reloaded}));"
        r=self.run_js(['btClear'],commands);self.assertEqual(r,{'calls':1,'reloaded':1})
    def test_legacy_mini_run_alias_only_refreshes_stored_data(self):
        r=self.run_js(['runMiniBacktest'],"await runMiniBacktest();console.log(JSON.stringify({reloaded}));")
        self.assertEqual(r['reloaded'],1)
    def test_existing_check_uses_same_checked_loader(self):
        r=self.run_js(['btCheckExisting'],"await btCheckExisting();console.log(JSON.stringify({reloaded}));")
        self.assertEqual(r['reloaded'],1)
    def test_strategy_names_are_literal_and_win_rate_is_not_edge_claim(self):
        command="btRenderStrategies({'<img src=x>':{win_rate:60,total_r:-10}});console.log(JSON.stringify(elements['bt-strat-list'].innerHTML));"
        r=self.run_js(['btRenderStrategies'],command);self.assertNotIn('<img',r);self.assertIn('&lt;img',r);self.assertNotIn('EDGE',r);self.assertIn('WR ≥55%',r)
    def test_recent_trade_names_are_literal_text(self):
        command="btRenderRecentTrades([{name:'<img src=x>',grade:'A',direction:'BUY',timeframe:'M1',outcome:'win',pnl_r:2}]);console.log(JSON.stringify(elements['bt-trades-list'].innerHTML));"
        r=self.run_js(['btRenderRecentTrades'],command);self.assertNotIn('<img',r);self.assertIn('&lt;img',r)
