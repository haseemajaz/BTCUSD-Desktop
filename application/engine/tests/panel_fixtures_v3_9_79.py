import sys,json,contextlib,io
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,sys.argv[1]);sys.path.insert(0,str(Path(sys.argv[1])/'tests'))
with contextlib.redirect_stdout(io.StringIO()):
 from event_backtester import summarize,block_bootstrap_equity
 from backtest import monte_carlo
 from test_v3_9_27_calibration_research import trade
base=summarize([trade(2),trade(-1)]);base.update(ready=True,result_source='current_process')
print(json.dumps({'base':base,'bootstrap':block_bootstrap_equity([NS(pnl_r=2),NS(pnl_r=-1)],n_trades=4,n_simulations=5,seed=23),'legacy':monte_carlo(50,2,-1,n_trades=4,n_simulations=5)},default=str))
