"""Real HTTP report assembly; deterministic offline feed/trade boundaries."""
import sys,json,io,copy,tempfile,contextlib
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from dataclasses import replace
sys.path.insert(0,sys.argv[1]);sys.path.insert(0,str(Path(sys.argv[1])/'tests'))
with contextlib.redirect_stdout(io.StringIO()):
 import server
 from test_v3_9_16_legacy_export import frame
 from test_v3_9_27_calibration_research import trade
 from event_backtester import summarize
saved=copy.deepcopy(server.bt_state);stop=server._server_stop.is_set();token=server.api_token
try:
 results={}
 with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
  server._server_stop.clear();server.api_token=''
  for kind in ('complete','partial'):
   server.bt_state.update(running=False,step='idle',error='',results=None)
   feed=NS(symbol='BTCUSDm',connect=Mock(return_value=True),disconnect=Mock(),get_ohlcv=Mock(side_effect=lambda tf,**kw:None if kind=='partial' and tf=='H1' else frame(freq={'M5':'5min','M15':'15min','H1':'1h'}[tf])),get_tick=Mock(return_value={'bid':100.,'ask':101.,'time':datetime.now(timezone.utc)}))
   with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',return_value=feed,create=True),patch.object(server,'_web_workers',NS(auxiliary_busy=False,start_auxiliary=lambda f:f())),patch.object(server,'RESULTS_FILE',Path(d)/(kind+'.json')),patch('event_backtester.EventBacktester',return_value=NS(run=Mock(return_value=[]),rejections={})),server.app.test_client() as c:
    started=c.post('/api/backtest/run');assert started.status_code==200,started.get_json()
    response=c.get('/api/backtest/results');assert response.status_code==200,response.get_json();results[kind]=response.get_json()
  results['breakeven']=summarize([trade(2),replace(trade(-1),exit_price=99,exit_reason='STOP'),replace(trade(0),exit_price=100,exit_reason='TIME')]);results['breakeven']['ready']=True
  assert results['breakeven']['total_trades']==3 and results['breakeven']['breakeven']==1
 print(json.dumps(results,default=str))
finally:
 server.bt_state.clear();server.bt_state.update(saved);server.api_token=token
 server._server_stop.set() if stop else server._server_stop.clear()
