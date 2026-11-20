import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from types import SimpleNamespace

from candle_matrix import build_candle_matrix
from fib_fvg_analysis import build_fib_fvg_analysis
from ma_rsi_analysis import build_ma_rsi_analysis
from smc_price_action import build_smc_price_action
from trade_radar import scan_trade_radar, save_radar


FREQUENCIES={
    "M1":"1min","M5":"5min","M15":"15min","M30":"30min",
    "H1":"1h","H4":"4h","D1":"1D","W1":"7D",
}


def trend_frame(timeframe="M15"):
    count=140
    index=pd.date_range(
        "2026-10-01", periods=count, freq=FREQUENCIES[timeframe], tz="UTC"
    )
    close=95000+np.arange(count)*45
    close[-1]=close[-2]-35
    return pd.DataFrame({
        "Open":close-12, "High":close+100, "Low":close-100,
        "Close":close, "Volume":np.linspace(1000,1400,count),
    },index=index)


class TradeRadarTests(unittest.TestCase):
    def test_flat_market_does_not_create_directional_radar_candidates(self):
        count=260
        frames={}
        for tf in ("M1","M5","M15","M30","H1","H4","D1","W1"):
            index=pd.date_range(
                "2026-10-01",periods=count,freq=FREQUENCIES[tf],tz="UTC"
            )
            values=np.full(count,100.0)
            frames[tf]=pd.DataFrame({
                "Open":values,"High":values,"Low":values,"Close":values,
                "Volume":np.full(count,1000.0),
            },index=index)
        matrix=build_candle_matrix(frames,list(frames))
        fib=build_fib_fvg_analysis(frames)
        smc=build_smc_price_action(frames)
        momentum=build_ma_rsi_analysis(frames)
        radar=scan_trade_radar(
            frames,matrix,fib_fvg=fib,smc_price_action=smc,ma_rsi=momentum
        )
        self.assertEqual(radar.candidates,[])

    def test_creates_ranked_watchlist_candidates(self):
        frames={tf:trend_frame(tf) for tf in ["M1","M5","M15","M30","H1","H4","D1"]}
        matrix=build_candle_matrix(frames,list(frames))
        radar=scan_trade_radar(frames,matrix)
        self.assertGreater(radar.total_candidates,0)
        first=radar.candidates[0]
        self.assertEqual(first["status"],"WATCHLIST_ONLY")
        self.assertIn(first["stage"],{"WATCH","FORMING","ARMED"})
        self.assertGreater(first["trigger"],first["invalidation"])
        self.assertTrue(first["estimated_window"])
        self.assertIn(first["grade"],{"A","B","C","D"})
        self.assertIn(first["workflow_stage"],{
            "BLOCKED","AWAITING_CLOSED_CANDLE","APPROACHING_TRIGGER","MONITORING"
        })
        self.assertIn("activation_checklist",first)
        self.assertIn("M1",radar.timeframe_heatmap)

    def test_atomic_radar_save(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        radar=scan_trade_radar(frames,matrix)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"radar.json"
            save_radar(radar,path)
            self.assertIn('"candidates"',path.read_text())

    def test_fibonacci_ote_is_added_to_upcoming_radar(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        fib=SimpleNamespace(to_dict=lambda:{
            "timeframes":{"H1":{
                "current_price":100000,"atr":500,
                "fibonacci":{
                    "impulse_direction":"UP","distance_to_ote":100,
                    "qualified_swing":True,
                    "ote_low":99500,"ote_high":100200,
                    "swing_high":104000,"swing_low":94000,
                },
                "confluence_zones":[],
            }}
        })
        radar=scan_trade_radar(frames,matrix,fib_fvg=fib)
        self.assertTrue(any(
            row["setup"]=="FIBONACCI OTE RETRACEMENT"
            for row in radar.candidates
        ))

    def test_fibonacci_cluster_is_added_to_radar(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        fib=SimpleNamespace(to_dict=lambda:{
            "timeframes":{"H1":{
                "current_price":float(frames["H1"]["Close"].iloc[-1]),"atr":500,
                "fibonacci":{
                    "impulse_direction":"UP","distance_to_ote":5000,
                    "ote_low":95000,"ote_high":96000,
                    "swing_high":104000,"swing_low":94000,
                },
                "confluence_zones":[],"nearest_actionable_fvg":None,
                "stacked_fvgs":[],
                "fibonacci_ensemble":{"clusters":[{
                    "price":float(frames["H1"]["Close"].iloc[-1])-100,
                    "strength":3,"sources":["ACTIVE_PIVOT","RANGE_50"],
                    "side":"SUPPORT","distance_from_price":100,
                }]},
            }},
            "mtf_confluence_zones":[],
        })
        radar=scan_trade_radar(frames,matrix,fib_fvg=fib)
        self.assertTrue(any(
            row["setup"]=="FIBONACCI LEVEL CLUSTER RETEST"
            for row in radar.candidates
        ))

    def test_smc_order_block_retest_is_added_to_radar(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        price=float(frames["H1"]["Close"].iloc[-1])
        smc=SimpleNamespace(to_dict=lambda:{
            "timeframes":{"H1":{
                "current_price":price,"atr":500,
                "structure":{
                    "trend":"BULLISH",
                    "last_swing_high":{"price":price+3000},
                    "last_swing_low":{"price":price-2500},
                },
                "latest_structure_event":{
                    "type":"BOS","direction":"BULLISH",
                    "broken_level":price-500,
                },
                "nearest_actionable_block":{
                    "type":"ORDER_BLOCK","direction":"BULLISH",
                    "body_low":price-250,"body_high":price+50,
                    "wick_low":price-450,"wick_high":price+100,
                    "distance_atr":0.1,"quality_score":88,
                },
                "price_action":{
                    "direction":"BULLISH","regime":"NORMAL",
                    "body_atr":0.4,"rejection":"NONE",
                    "inside_bar":False,"nr7":False,"inside_bar_run":0,
                    "trigger_high":price+100,"trigger_low":price-100,
                },
            }}
        })
        radar=scan_trade_radar(frames,matrix,smc_price_action=smc)
        self.assertTrue(any(
            row["setup"]=="BOS ORDER BLOCK RETEST"
            for row in radar.candidates
        ))

    def test_ma_ribbon_pullback_is_added_to_radar(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        price=float(frames["H1"]["Close"].iloc[-1])
        ma_rsi=SimpleNamespace(to_dict=lambda:{
            "timeframes":{"H1":{
                "current_price":price,"atr":500,"bias":"BULLISH",
                "confluence_score":88,"conflict":False,
                "moving_averages":{
                    "state":"BULLISH_STACK","ema_21_distance_atr":0.2,
                    "ema21_slope_atr_per_bar":0.08,
                    "ribbon_width_atr":0.5,"compression":False,
                    "values":{"ema_50":price-300},
                },
                "rsi":{
                    "rsi_14":58,"regime":"BULL_RANGE","alignment":"BULLISH",
                    "divergences":[],"centreline_event":None,
                },
            }}
        })
        radar=scan_trade_radar(frames,matrix,ma_rsi=ma_rsi)
        self.assertTrue(any(
            row["setup"]=="MA RIBBON PULLBACK"
            for row in radar.candidates
        ))

    def test_macd_adx_momentum_cross_is_added_to_radar(self):
        frames={"H1":trend_frame("H1")}
        matrix=build_candle_matrix(frames,["H1"])
        price=float(frames["H1"]["Close"].iloc[-1])
        packet=SimpleNamespace(to_dict=lambda:{
            "timeframes":{"H1":{
                "current_price":price,"atr":500,"bias":"BULLISH",
                "confluence_score":82,"conflict":False,
                "moving_averages":{
                    "state":"MIXED","ema_21_distance_atr":2,
                    "ema21_slope_atr_per_bar":0.05,
                    "ribbon_width_atr":0.8,"compression":False,
                    "values":{"ema_50":price-200},
                },
                "rsi":{
                    "rsi_14":58,"regime":"BULL_RANGE","alignment":"MIXED",
                    "divergences":[],"centreline_event":None,
                    "stochastic_rsi":{"k":55,"d":50,"zone":"MID",
                                      "cross_event":None},
                },
                "macd":{
                    "state":"BULLISH",
                    "latest_cross":{"direction":"BULLISH","age_bars":2},
                },
                "dmi_adx":{
                    "adx_14":31,"strength":"TRENDING","direction":"BULLISH",
                },
                "volatility_bands":{"squeeze_on":False,"squeeze_release":False},
                "volume_weighted_averages":{
                    "session_vwap_event":None,"hma_state":"BULLISH",
                },
            }}
        })
        radar=scan_trade_radar(frames,matrix,ma_rsi=packet)
        self.assertTrue(any(
            row["setup"]=="MACD + ADX MOMENTUM CROSS"
            for row in radar.candidates
        ))


if __name__=="__main__":
    unittest.main()