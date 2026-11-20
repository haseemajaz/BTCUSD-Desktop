"""Real legacy/HTTP report assembly with deterministic feed and trade doubles."""
import sys,json,io,copy,tempfile,contextlib
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,sys.argv[1]);sys.path.insert(0,str(Path(sys.argv[1])/'tests'))
with contextlib.redirect_stdout(io.StringIO()):
 import server,backtest
 from test_v3_9_16_legacy_export import frame,trade
saved=copy.deepcopy(server.bt_state);stop=server._server_stop.is_set();token=server.api_token
try:
 with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
  feed=NS(symbol='BTCUSDm',connect=Mock(return_value=True),disconnect=Mock(),get_ohlcv=Mock(side_effect=lambda tf,**kw:frame(freq={'M5':'5min','M15':'15min','H1':'1h'}[tf])),get_tick=Mock(return_value={'bid':100.,'ask':101.,'time':datetime.now(timezone.utc)}))
  with patch.object(backtest,'MT5_AVAILABLE',True),patch.object(backtest,'MT5Feed',return_value=feed,create=True),patch.object(backtest,'Backtester',return_value=NS(run=Mock(return_value=[trade()]))),patch.object(backtest,'RESULTS_FILE',Path(d)/'legacy.json'):
   legacy=backtest.run_backtest(timeframes=['H1'],bars=250)
  server._server_stop.clear();server.api_token='';server.bt_state.update(running=False,step='idle',error='',results=None)
  with patch.object(server,'MT5_AVAILABLE',True),patch.object(server,'MT5Feed',return_value=feed,create=True),patch.object(server,'_web_workers',NS(auxiliary_busy=False,start_auxiliary=lambda f:f())),patch.object(server,'RESULTS_FILE',Path(d)/'modern.json'),patch('event_backtester.EventBacktester',return_value=NS(run=Mock(return_value=[]),rejections={})),server.app.test_client() as c:
   started=c.post('/api/backtest/run');assert started.status_code==200,started.get_json()
   response=c.get('/api/backtest/results');assert response.status_code==200,response.get_json();modern=response.get_json()
   server.bt_state.update(results=legacy,step='done',error='',running=False);response=c.get('/api/backtest/results');assert response.status_code==200,response.get_json();legacy=response.get_json()
  assert modern['regime']['H1']['adx']>0
 wide=frame();wide.loc[wide.index[-20:],'High']=wide['Close'].iloc[-20:]+8;wide.loc[wide.index[-20:],'Low']=wide['Close'].iloc[-20:]-8
 volatile=backtest.detect_regime(wide);assert volatile['regime']=='VOLATILE'
 print(json.dumps({'modern':modern,'legacy':legacy,'volatile_observation':volatile}))
finally:
 server.bt_state.clear();server.bt_state.update(saved);server.api_token=token
 server._server_stop.set() if stop else server._server_stop.clear()
