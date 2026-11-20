"""Real producers on correctly spaced synthetic histories, no network or MT5."""
def fixtures():
 import numpy as np,pandas as pd
 from market_intelligence import build_intelligence
 from candle_matrix import build_candle_matrix
 from trade_radar import scan_trade_radar
 n=120;close=90000+np.arange(n)*60+np.sin(np.arange(n))*40
 frame=pd.DataFrame({'Open':close-10,'High':close+150,'Low':close-150,'Close':close,'Volume':np.linspace(1000,1800,n)},index=pd.date_range('2026-01-01',periods=n,freq='15min',tz='UTC'))
 hour=frame.copy();hour.index=pd.date_range('2026-01-01',periods=n,freq='1h',tz='UTC');frames={'M15':frame,'H1':hour};m=build_candle_matrix(frames,list(frames));i=build_intelligence(tick={},df_map=frames,filtered={},public_snapshot={'feeds':{}});r=scan_trade_radar(frames,m).to_dict()
 assert r['candidates'];r['candidates'][0]['setup']='REAL_SAVED_SETUP'
 return {'intelligence':i.to_dict(),'radar':r,'candle_matrix':m.to_dict()}
