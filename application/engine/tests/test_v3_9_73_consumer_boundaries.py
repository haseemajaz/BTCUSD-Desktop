"""Consumer/export/token regressions; maintained frontend fixtures are documented in the audit."""
import copy,json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
import server
from runtime_utils import valid_api_token
from analysis_export import render_text,export_latest_to_desktop

ROOT=Path(__file__).resolve().parents[1]
def row():
 return dict(time='2026-01-01T00:00:00+00:00',open=100,high=105,low=95,close=102,
             volume=10,direction='BULLISH',body_pct=20,upper_wick_pct=30,lower_wick_pct=50,shape='STANDARD_BODY')
def packet(**extra):return dict(generated_utc=datetime.now(timezone.utc).isoformat(),ready=True,**extra)

class NestedExportTests(unittest.TestCase):
 def test_valid_rows_still_render(self):
  text=render_text(packet(candles={'M1':[row()]},last_closed_daily_candle=row()))
  self.assertIn('M1 — 1 MOST RECENT CLOSED CANDLES',text);self.assertIn('100 | 105',text)
 def test_diagnostic_only_snapshot_still_renders(self):
  self.assertIn('PUBLICATION STATUS: UNAVAILABLE',render_text({'ready':False}))
 def test_bad_frame_containers_raise_valueerror(self):
  for candles in [[],['bad'],1,'text',True,{'M1':{}},{'M1':None},{'BAD':[]}]:
   with self.subTest(candles=candles),self.assertRaises(ValueError):render_text(packet(candles=candles))
 def test_bad_rows_raise_valueerror(self):
  for value in [None,[],{},'text',1]:
   with self.subTest(value=value),self.assertRaises(ValueError):render_text(packet(candles={'M1':[value]}))
 def test_missing_each_required_field_is_rejected(self):
  for key in row():
   r=row();del r[key]
   with self.subTest(key=key),self.assertRaises(ValueError):render_text(packet(candles={'H1':[r]}))
 def test_invalid_numeric_fields_are_rejected(self):
  for key in ['open','high','low','close','volume','body_pct','upper_wick_pct','lower_wick_pct']:
   for value in [True,'1',None,float('nan'),float('inf')]:
    r={**row(),key:value}
    with self.subTest(key=key,value=value),self.assertRaises(ValueError):render_text(packet(candles={'M1':[r]}))
 def test_invalid_geometry_is_rejected(self):
  with self.assertRaises(ValueError):render_text(packet(candles={'M1':[{**row(),'low':103}]}))
 def test_naive_or_malformed_candle_times_are_rejected(self):
  for value in ['2026-01-01',None,1,'invalid']:
   with self.subTest(value=value),self.assertRaises(ValueError):render_text(packet(candles={'M1':[{**row(),'time':value}]}))
 def test_daily_row_has_same_contract(self):
  with self.assertRaises(ValueError):render_text(packet(last_closed_daily_candle={}))
 def test_unknown_json_object_is_valueerror(self):
  with self.assertRaises(ValueError):render_text(packet(extra=object()))
 def test_nonjson_direct_export_is_valueerror_without_writing(self):
  with tempfile.TemporaryDirectory() as d:
   dest=Path(d)/'absent'
   with self.assertRaises(ValueError):export_latest_to_desktop(output_directory=dest,snapshot=packet(extra=object()))
   self.assertFalse(dest.exists())
 def test_validation_does_not_mutate_input(self):
  p=packet(candles={'H1':[row()]});before=copy.deepcopy(p);render_text(p);self.assertEqual(p,before)
 def test_invalid_export_creates_no_destination(self):
  with tempfile.TemporaryDirectory() as d:
   dest=Path(d)/'absent'
   with self.assertRaises(ValueError):export_latest_to_desktop(output_directory=dest,snapshot=packet(candles={'M1':[{}]}))
   self.assertFalse(dest.exists())

class ExportHttpTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  saved=copy.deepcopy(server.state);self.addCleanup(lambda:(server.state.clear(),server.state.update(saved)))
  server.state.update(history_quality={},timeframes_ready=8)
 def request(self,p):
  (self.root/'latest_ai_export_source.json').write_text(json.dumps(p))
  with patch.object(server,'DATA_DIR',self.root),patch.object(server,'_publication_gate',return_value={'ready':True}),server.app.test_client() as c:
   return c.post('/api/export-ai-analysis')
 def test_nested_array_is_structured_422_without_desktop_creation(self):
  with patch('analysis_export.desktop_directory') as dest:
   res=self.request(packet(candles=['bad']));self.assertEqual(res.status_code,422);self.assertFalse(res.get_json()['ok']);dest.assert_not_called()
 def test_missing_row_fields_are_structured_422(self):
  res=self.request(packet(candles={'M1':[{}]}));self.assertEqual(res.status_code,422);self.assertIn('error',res.get_json())
 def test_source_io_failure_is_structured_503(self):
  with patch.object(server,'DATA_DIR',self.root),patch.object(server,'_publication_gate',return_value={'ready':True}),server.app.test_client() as c:
   res=c.post('/api/export-ai-analysis')
  self.assertEqual(res.status_code,503);self.assertFalse(res.get_json()['ok'])
 def test_orphan_browser_sizing_hook_is_not_invoked(self):
  source=(ROOT/'dashboard.html').read_text()
  self.assertNotIn('setTimeout(calcPositionSize',source)
  self.assertNotIn('getElementById("ps-risk")',source)
  self.assertIn('@app.route("/api/position-size")',(ROOT/'server.py').read_text())
 def test_guard_resource_is_served_as_javascript(self):
  with server.app.test_client() as c:res=c.get('/publication-guard.js')
  self.assertEqual(res.status_code,200);self.assertEqual(res.mimetype,'application/javascript');self.assertIn(b'PublicationGuard',res.data)
 def test_guard_resource_does_not_cache_old_contract(self):
  with server.app.test_client() as c:res=c.get('/publication-guard.js')
  self.assertIn('no-store',res.headers['Cache-Control'])
 def test_history_only_block_has_actual_rejection_reason(self):
  path=self.root/'latest_radar.json';path.write_text(json.dumps(packet(candidates=[])))
  server.state.update(history_quality={'M1':{}},timeframes_ready=1)
  with patch.object(server,'_publication_gate',return_value={'ready':True,'reason':'healthy'}):p=server._history_annotated_packet(path)
  self.assertIs(p['ready'],False);self.assertIn('history is unavailable',p['message']);self.assertNotIn('Recent generated',p['message'])
 def test_guard_missing_resource_returns_503(self):
  with patch.object(server,'BASE_DIR',self.root),server.app.test_client() as c:res=c.get('/publication-guard.js')
  self.assertEqual(res.status_code,503)

class TokenTests(unittest.TestCase):
 def test_nonascii_supplied_rejected_without_exception(self):self.assertFalse(valid_api_token('a'*32,'é'))
 def test_nonascii_configuration_rejected(self):self.assertFalse(valid_api_token('é'*32,'é'*32))
 def test_nonstring_values_are_not_coerced_into_tokens(self):
  for token in [None,True,1,{},[],b'token']:
   with self.subTest(token=token):self.assertFalse(valid_api_token(token,token))
 def test_valid_ascii_token_preserves_matching(self):self.assertTrue(valid_api_token('a'*32,'a'*32))
 def test_wrong_ascii_is_rejected(self):self.assertFalse(valid_api_token('a'*32,'wrong'))
 def test_unicode_request_rejects_before_any_mutation(self):
  with patch.object(server,'api_token','a'*32),patch.object(server,'export_to_json') as writer,server.app.test_client() as c:
   res=c.post('/api/db/export',headers={'X-BTCUSD-API-Token':'é'})
  self.assertEqual(res.status_code,401);self.assertIn('error',res.get_json());writer.assert_not_called()
 def test_valid_token_still_reaches_endpoint(self):
  with patch.object(server,'api_token','a'*32),patch.object(server,'DB_AVAILABLE',True),patch.object(server,'export_to_json',return_value={'audit':'ok'}) as writer,server.app.test_client() as c:
   res=c.post('/api/db/export',headers={'X-BTCUSD-API-Token':'a'*32})
  self.assertEqual(res.status_code,200);writer.assert_called_once()
 def test_nonascii_config_rejected_before_server_or_workers(self):
  with patch.object(server,'api_token','é'*32),patch.object(server._web_workers,'start') as start,self.assertRaisesRegex(ValueError,'ASCII'):
   server.serve('127.0.0.1',5000,install_signals=False)
  start.assert_not_called()

@unittest.skipUnless(shutil.which('node'),'Node required for browser-contract unit tests')
class GuardContractTests(unittest.TestCase):
 def test_real_api_metadata_satisfies_shared_browser_guard(self):
  import time
  saved=copy.deepcopy(server.state);stopped=server._server_stop.is_set()
  try:
   server._server_stop.clear()
   server.state.update(connected=True,publication_state='READY',last_success_monotonic=time.monotonic(),quote_time_utc=datetime.now(timezone.utc).isoformat(),history_quality={},timeframes_ready=8)
   with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'latest_radar.json').write_text(json.dumps(packet(candidates=[])))
    with patch.object(server,'DATA_DIR',root),server.app.test_client() as c:
     payload={'state':c.get('/api/state').get_json(),'packet':c.get('/api/radar').get_json()}
    source=root/'payload.json';source.write_text(json.dumps(payload))
    code="const g=require(process.argv[1]),p=require(process.argv[2]);console.log(JSON.stringify({state:g.state(g.mark(p.state)),packet:g.packet(g.mark(p.packet))}));"
    result=subprocess.run(['node','-e',code,str(ROOT/'publication_guard.js'),str(source)],capture_output=True,text=True,timeout=10)
    self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout),{'state':True,'packet':True})
  finally:
   server.state.clear();server.state.update(saved)
   if stopped:server._server_stop.set()
   else:server._server_stop.clear()
 def test_executed_browser_guard_contract(self):
  r=subprocess.run(['node',str(ROOT/'tests'/'publication_guard_contract.cjs')],cwd=ROOT,capture_output=True,text=True,timeout=15)
  self.assertEqual(r.returncode,0,r.stderr);self.assertIn('contract assertions',r.stdout)
