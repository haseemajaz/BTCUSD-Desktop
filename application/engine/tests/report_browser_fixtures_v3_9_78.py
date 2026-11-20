"""Actual Flask fixture responses for synthetic presentation tests."""
import sys,io,json,contextlib,tempfile,copy
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
with contextlib.redirect_stdout(io.StringIO()):import server
from event_backtester import summarize
from backtest import analyze_results,BacktestTrade

def main():
    saved=copy.deepcopy(server.bt_state);token=server.api_token;server.api_token='';rows=[]
    base=summarize([])
    legacy=analyze_results([BacktestTrade(1,'probe','CHART','BUY','M5',100.,99.,102.,2.,80.,10,'2025-01-01T00:00:00+00:00',outcome='win',exit_price=102.,exit_bar=11,pnl_r=2.,bars_held=1)])
    fixtures=[('event zero summary',base,True,False),('legacy completed summary',legacy,True,False)]
    fixtures += [(name,{**base,field:value},False,False) for name,field,value in [('negative trade count','total_trades',-1),('null win rate','win_rate',None),('out of range win rate','win_rate',140),('string profit factor','profit_factor','2.5'),('null expectancy','expectancy',None),('invalid strategy rate','by_strategy',{'probe':{'win_rate':None}}),('invalid type rate','by_type',{'probe':{'win_rate':101}}),('invalid equity point','equity_curve',[{'cum_r':'2'}])]]
    fixtures += [('saved null win rate',{**base,'win_rate':None},False,True)]
    try:
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'RESULTS_FILE',Path(tmp)/'report.json'),server.app.test_client() as c:
            for name,value,visible,saved_report in fixtures:
                server.bt_state.update(running=False,step='done',error='',results=None if saved_report else value)
                if saved_report:server.RESULTS_FILE.write_text(json.dumps(value))
                r=c.get('/api/backtest/results');assert r.is_json
                rows.append({'name':name,'visible':visible,'status':r.status_code,'body':r.get_json()})
    finally:server.bt_state.clear();server.bt_state.update(saved);server.api_token=token
    print(json.dumps(rows))
if __name__=='__main__':main()
