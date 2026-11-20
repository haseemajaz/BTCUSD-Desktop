"""Request-local publication transitions; synthetic state, files and calculations."""
import copy,json,tempfile,time,threading,unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import server,backtest

class RequestConsistencyTests(unittest.TestCase):
 def setUp(self):
  saved=copy.deepcopy(server.state);cache=copy.deepcopy(server.terminal_cache);stopped=server._server_stop.is_set()
  def restore():
   server.state.clear();server.state.update(saved);server.terminal_cache.clear();server.terminal_cache.update(cache)
   if stopped:server._server_stop.set()
   else:server._server_stop.clear()
  self.addCleanup(restore);server._server_stop.clear()
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  server.state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=self.now(),history_quality={},timeframes_ready=8)
  server.state['signals']=[dict(name='TEST RSI',type='CHART',direction='BULLISH',confidence=90,timeframe='M1',entry=100,sl=90,tp=120,notes='test',expires_utc=(datetime.now(timezone.utc)+timedelta(seconds=20)).isoformat())]
  server.terminal_cache.update(symbol='BTCUSDm',timeframes={'M1':[{'t':(datetime.now(timezone.utc)-timedelta(minutes=250-i)).isoformat(),'o':100,'h':102,'l':99,'c':101,'v':10} for i in range(220)]})
 def now(self):return datetime.now(timezone.utc).isoformat()
 def renew(self,quote=True):
  server.state['last_success_monotonic']=time.monotonic()
  if quote:server.state['quote_time_utc']=self.now()
 def block(self):server._block_live_publication('request boundary test')
 def get(self,url):
  with server.app.test_client() as c:return c.get(url)
 def score(self,*args):return {'score':9,'max_score':10,'grade':'A','action':'BUY','reasons':['test']}
 def regime(self,action):
  def calculate(df):action();return {'regime':'TRENDING'}
  with patch.object(backtest,'detect_regime',side_effect=calculate):return self.get('/api/regime').get_json()
 def confluence(self,action):
  def calculate(*args):action();return self.score()
  with patch.object(backtest,'confluence_score',side_effect=calculate):return self.get('/api/confluence').get_json()
 def packet(self):
  p=self.root/'latest_radar.json';p.write_text(json.dumps({'ready':True,'generated_utc':self.now(),'candidates':[{'note':'retained diagnostic'}]}));return p
 def read_hook(self,action):
  original=server.strict_json_read
  def read(path):p=original(path);action();return p
  return patch.object(server,'strict_json_read',side_effect=read)
 def export(self,action):
  p=self.packet();p.rename(self.root/'latest_ai_export_source.json')
  with patch.object(server,'DATA_DIR',self.root),self.read_hook(action),patch.object(server,'export_latest_to_desktop',return_value=self.root/'out.txt') as writer,server.app.test_client() as c:response=c.post('/api/export-ai-analysis')
  return response,writer
 def terminal(self,action):
  class Boundary:
   def __enter__(inner):return inner
   def __exit__(inner,*args):action()
  with patch.object(server,'terminal_lock',Boundary()):return self.get('/api/terminal/candles?tf=M1').get_json()
 def test_regime_block_during_calculation(self):
  p=self.regime(self.block);self.assertFalse(p['ready']);self.assertNotIn('M1',p)
 def test_regime_new_completed_cycle_cannot_authorize_old_calculation(self):
  p=self.regime(self.renew);self.assertFalse(p['ready']);self.assertEqual(p['publication_gate']['phase'],'CHANGED')
 def test_same_quote_with_new_cycle_is_still_a_transition(self):
  self.assertFalse(self.regime(lambda:self.renew(False))['ready'])
 def test_stable_regime_preserves_timeframe_result(self):
  p=self.regime(lambda:None);self.assertTrue(p['ready']);self.assertEqual(p['M1'],{'regime':'TRENDING'})
 def test_no_qualified_regime_frames_is_not_ready(self):
  server.terminal_cache['timeframes']={'M1':server.terminal_cache['timeframes']['M1'][:50]}
  self.assertFalse(self.get('/api/regime').get_json()['ready'])
 def test_regime_rechecks_readiness_even_without_generation_change(self):
  with patch.object(server,'_publication_gate',side_effect=[{'ready':True},{'ready':False,'reason':'expired'}]),patch.object(backtest,'detect_regime',return_value={'regime':'TRENDING'}):p=self.get('/api/regime').get_json()
  self.assertFalse(p['ready']);self.assertEqual(p['publication_gate']['reason'],'expired')
 def test_confluence_block_during_scoring_clears_high_score(self):
  p=self.confluence(self.block);self.assertFalse(p['ready']);self.assertEqual(p['buy']['score'],0)
 def test_confluence_new_cycle_during_scoring_is_unavailable(self):
  p=self.confluence(self.renew);self.assertFalse(p['ready']);self.assertEqual(p['sell']['score'],0)
 def test_confluence_expired_signal_recheck_clears_score(self):
  signals=copy.deepcopy(server.state['signals'])
  with patch.object(server,'_live_signal_rows',side_effect=[signals,[]]),patch.object(backtest,'confluence_score',side_effect=self.score):p=self.get('/api/confluence').get_json()
  self.assertFalse(p['ready']);self.assertIn('expired',p['publication_gate']['reason']);self.assertEqual(p['buy']['score'],0)
 def test_stable_confluence_retains_scores_with_metadata(self):
  p=self.confluence(lambda:None);self.assertTrue(p['ready']);self.assertTrue(p['publication_gate']['ready']);self.assertEqual(p['buy']['score'],9)
 def test_no_live_signals_preserves_real_zero_score(self):
  server.state['signals']=[];p=self.get('/api/confluence').get_json();self.assertTrue(p['ready']);self.assertEqual(p['buy']['score'],0)
 def test_terminal_changed_cycle_marks_diagnostic_rows_cached(self):
  p=self.terminal(self.renew);self.assertFalse(p['ready']);self.assertTrue(p['cached_previous_analysis']);self.assertEqual(p['count'],220)
 def test_terminal_block_during_cache_read(self):
  p=self.terminal(self.block);self.assertFalse(p['ready']);self.assertFalse(p['publication_gate']['ready'])
 def test_terminal_stable_snapshot_remains_eligible(self):
  p=self.terminal(lambda:None);self.assertTrue(p['ready']);self.assertFalse(p['cached_previous_analysis']);self.assertEqual(p['symbol'],'BTCUSDm')
 def test_packet_new_cycle_during_read_is_diagnostic(self):
  path=self.packet()
  with self.read_hook(self.renew):p=server._history_annotated_packet(path)
  self.assertFalse(p['ready']);self.assertTrue(p['cached_previous_analysis']);self.assertEqual(p['candidates'][0]['note'],'retained diagnostic')
 def test_packet_becoming_blocked_during_read_is_diagnostic(self):
  path=self.packet()
  with self.read_hook(self.block):p=server._history_annotated_packet(path)
  self.assertFalse(p['publication_gate']['ready'])
 def test_packet_blocked_at_start_cannot_borrow_later_readiness(self):
  path=self.packet();self.block()
  def complete():server.state['connected']=True;server.state['publication_state']='READY';self.renew()
  with self.read_hook(complete):p=server._history_annotated_packet(path)
  self.assertFalse(p['ready'])
 def test_stable_packet_fields_and_explicit_readiness_preserved(self):
  p=server._history_annotated_packet(self.packet());self.assertTrue(p['ready']);self.assertEqual(len(p['candidates']),1)
 def test_export_new_cycle_aborts_before_writer(self):
  response,writer=self.export(self.renew);self.assertEqual(response.status_code,409);writer.assert_not_called()
 def test_export_becoming_blocked_aborts_before_writer(self):
  response,writer=self.export(self.block);self.assertEqual(response.status_code,409);writer.assert_not_called()
 def test_stable_export_still_uses_checked_source(self):
  response,writer=self.export(lambda:None);self.assertEqual(response.status_code,200);self.assertEqual(writer.call_args.kwargs['snapshot']['candidates'][0]['note'],'retained diagnostic')
 def test_real_threaded_regime_transition_is_rejected(self):
  entered=threading.Event();release=threading.Event();responses=[];errors=[]
  def calculate(df):
   entered.set()
   if not release.wait(5):raise RuntimeError('test rendezvous timeout')
   return {'regime':'TRENDING'}
  def request():
   try:responses.append(self.get('/api/regime').get_json())
   except BaseException as e:errors.append(e)
  with patch.object(backtest,'detect_regime',side_effect=calculate):
   thread=threading.Thread(target=request);thread.start()
   try:self.assertTrue(entered.wait(5));self.renew()
   finally:release.set();thread.join(5)
  self.assertFalse(thread.is_alive());self.assertEqual(errors,[]);self.assertFalse(responses[0]['ready'])

 def test_confluence_reports_earliest_live_signal_expiry(self):
  first=copy.deepcopy(server.state['signals'][0]);second=copy.deepcopy(first)
  first['expires_utc']=(datetime.now(timezone.utc)+timedelta(seconds=10)).isoformat()
  second['expires_utc']=(datetime.now(timezone.utc)+timedelta(seconds=5)).isoformat()
  server.state['signals']=[first,second]
  p=self.confluence(lambda:None);self.assertTrue(p['ready']);self.assertEqual(datetime.fromisoformat(p['expires_utc']),datetime.fromisoformat(second['expires_utc']))

 def test_real_api_scoring_and_expiry_contract_without_score_mock(self):
  p=self.get('/api/confluence').get_json();self.assertTrue(p['ready']);self.assertEqual(p['buy']['score'],1);self.assertEqual(p['sell']['score'],0)
  self.assertEqual(p['expires_utc'],server.state['signals'][0]['expires_utc']);self.assertTrue(p['publication_gate']['ready'])
 def test_pure_confluence_survives_explicitly_missing_native_dependency(self):
  import subprocess,sys
  code="""import builtins,json
original=builtins.__import__
def isolated(name,*args,**kwargs):
 if name=='mt5_feed':raise ImportError('synthetic missing native MT5')
 return original(name,*args,**kwargs)
builtins.__import__=isolated
import backtest
from patterns import Direction,PatternType
from types import SimpleNamespace
p=SimpleNamespace(name='RSI TEST',direction=Direction.BULLISH,ptype=PatternType.CHART)
assert backtest.MT5_AVAILABLE is False
assert backtest.confluence_score([p],'BUY')['score']==1
assert backtest.confluence_score([p],'SELL')['score']==0
print('offline confluence supported')
"""
  result=subprocess.run([sys.executable,'-c',code],cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=20)
  self.assertEqual(result.returncode,0,result.stderr);self.assertIn('offline confluence supported',result.stdout)
