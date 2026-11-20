"""Real temporary SQLite -> Flask DTO; no broker or user data."""
import sys,json,io,contextlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1]);sys.path.insert(0,str(Path(sys.argv[1])/'tests'))
with contextlib.redirect_stdout(io.StringIO()):
 import server
 from test_v3_9_39_legacy_analytics import LegacyAnalyticsTests
fixture=LegacyAnalyticsTests()
try:
 with contextlib.redirect_stdout(io.StringIO()):
  fixture.setUp()
  fixture.trade(timeframe='H4',grade='B',name='H4 <img src=x> example')
  fixture.trade('loss',-1,fire=2,close=3,timeframe='M30',grade='A',name='M30 stored loss')
  fixture.trade('expired',0,fire=4,close=5,timeframe='W1',grade='C',name='W1 expired')
  with patch.object(server,'api_token',''),server.app.test_client() as c:
   response=c.get('/api/db/backtest');assert response.status_code==200
   report=response.get_json();assert report['ready'] is True
 print(json.dumps({'status':response.status_code,'report':report}))
finally:fixture.doCleanups()
