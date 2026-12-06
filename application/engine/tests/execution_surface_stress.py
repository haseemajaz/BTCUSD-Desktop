"""Synthetic execution parity, not a profitability test.

Run: python tests/execution_surface_stress.py
Equivalent mid and bid bars share the same absolute signal levels. A
constant-within-bar spread surface must give the same executable fills/R.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json
import math
import random
from types import SimpleNamespace
import pandas as pd
from event_backtester import BacktestConfig, EventBacktester


def run(seed=3919, histories=300):
    rng=random.Random(seed)
    pairs, compared=0, 0
    for _ in range(histories):
        rows=[]; previous=rng.uniform(1000,50000)
        for _i in range(8):
            opn=previous*(1+rng.uniform(-.015,.015))
            close=opn*(1+rng.uniform(-.01,.01))
            high=max(opn,close)*(1+rng.uniform(0,.01))
            low=min(opn,close)*(1-rng.uniform(0,.01))
            rows.append((opn,high,low,close)); previous=close
        mid=pd.DataFrame(rows,columns=['Open','High','Low','Close'],
            index=pd.date_range('2025-01-01',periods=8,freq='15min',tz='UTC'))
        spreads=[rng.uniform(0,float(row.Open)*.003) for row in mid.itertuples()]
        mid['SpreadPx']=spreads
        bid=mid.copy()
        for column in ['Open','High','Low','Close']:
            bid[column]=mid[column]-mid['SpreadPx']/2
        slippage=rng.uniform(0,.5)
        for side in ['BUY','SELL']:
            def signals(history):
                # Identical absolute levels; detector behavior is out of scope.
                entry=float(mid['Close'].iloc[len(history)-1]); risk=entry*.01
                return [SimpleNamespace(signal=side,confidence=85,name='surface-probe',entry=entry,
                    stop_loss=entry-risk if side=='BUY' else entry+risk,
                    take_profit=entry+2*risk if side=='BUY' else entry-2*risk)]
            settings=dict(warmup_bars=2,max_hold_bars=3,spread_column='SpreadPx',
                          slippage=slippage,commission_per_lot_per_side=2)
            a=EventBacktester(BacktestConfig(**settings,bar_price_basis='mid')).run(mid,signals)
            b=EventBacktester(BacktestConfig(**settings,bar_price_basis='bid')).run(bid,signals)
            assert len(a)==len(b), (side,len(a),len(b))
            pairs+=1
            for first,second in zip(a,b,strict=True):
                assert first.exit_reason==second.exit_reason
                assert first.exit_time==second.exit_time
                assert first.holding_bars==second.holding_bars
                for field in ['entry','stop_loss','take_profit','exit_price','pnl_cash','pnl_r']:
                    assert math.isclose(getattr(first,field),getattr(second,field),
                                        rel_tol=1e-10,abs_tol=2e-6), (field,first,second)
                compared+=1
    return {'seed':seed,'histories':histories,'paired_side_runs':pairs,
            'matched_trade_pairs':compared,'invariant_failures':0,
            'scope':'synthetic executable-surface parity, not detector parity or profitability'}


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
