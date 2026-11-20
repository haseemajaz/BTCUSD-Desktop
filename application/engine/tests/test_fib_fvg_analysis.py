import unittest
import numpy as np
import pandas as pd

from fib_fvg_analysis import (
    _balanced_price_ranges,_fvg_map,_liquidity_voids,_stacked_fvgs,
    analyze_timeframe,build_fib_fvg_analysis,
)


def frame():
    count=140
    index=pd.date_range("2026-01-01",periods=count,freq="1h",tz="UTC")
    close=90000+np.arange(count)*60.0
    high=close+120; low=close-120
    # Force a bullish fair-value gap in the recent sample.
    high[-5]=97000; low[-3]=97400
    return pd.DataFrame({
        "Open":close-20,"High":high,"Low":low,"Close":close,
        "Volume":np.linspace(1000,1800,count),
    },index=index)


class FibFVGAnalysisTests(unittest.TestCase):
    def test_flat_market_does_not_create_qualified_fib_or_liquidity_pools(self):
        count=260
        index=pd.date_range("2026-01-01",periods=count,freq="15min",tz="UTC")
        values=np.full(count,100.0)
        data=pd.DataFrame({
            "Open":values,"High":values,"Low":values,"Close":values,
            "Volume":np.full(count,1000.0),
        },index=index)
        row=analyze_timeframe(data,"M15")
        self.assertFalse(row["fibonacci"]["qualified_swing"])
        self.assertFalse(row["fibonacci"]["in_ote"])
        self.assertEqual(row["fibonacci_ensemble"]["clusters"],[])
        self.assertEqual(row["liquidity_pools"],[])
        self.assertEqual(row["confluence_zones"],[])

    def test_timeframe_contains_full_fib_and_level_maps(self):
        row=analyze_timeframe(frame(),"H1")
        self.assertIn("0.618",row["fibonacci"]["levels"])
        self.assertLess(row["fibonacci"]["ote_low"],row["fibonacci"]["ote_high"])
        self.assertIn("clustered",row["levels"])
        self.assertTrue(row["fair_value_gaps"])

    def test_packet_covers_multiple_timeframes(self):
        packet=build_fib_fvg_analysis({"H1":frame(),"D1":frame(),"W1":frame()})
        self.assertEqual(set(packet.timeframes),{"H1","D1","W1"})
        self.assertIn("fair_value_gaps",packet.timeframes["W1"])
        self.assertTrue(packet.mtf_confluence_zones)
        self.assertEqual(packet.summary["timeframes_analyzed"],3)

    def test_advanced_fib_and_fvg_quality_fields(self):
        row=analyze_timeframe(frame(),"H1")
        fib=row["fibonacci"]
        self.assertIn("1.618",fib["extensions"])
        self.assertIn(fib["price_location"],{"PREMIUM","DISCOUNT","EQUILIBRIUM"})
        gap=row["fair_value_gaps"][0]
        for key in ("age_bars","freshness","quality_score","size_atr",
                    "consequent_encroachment","inverted","touch_count",
                    "entry_models","formation_session_utc"):
            self.assertIn(key,gap)
        ensemble=row["fibonacci_ensemble"]
        self.assertEqual(len(ensemble["legs"]),3)
        self.assertIn("conditional_execution_plan",row)
        self.assertIn("fibonacci_time_windows",row)
        self.assertIn("liquidity_pools",row)
        self.assertIn("displacement_events",row)
        self.assertIn("delivery_chain",row)
        for key in ("revisit_state","remaining_imbalance_pct",
                    "proximity_atr","decay_score","zone_role"):
            self.assertIn(key,gap)

    def test_closed_through_gap_becomes_inverse_fvg(self):
        count=60
        index=pd.date_range("2026-01-01",periods=count,freq="1h",tz="UTC")
        data=pd.DataFrame({
            "Open":np.full(count,105.0),"High":np.full(count,108.0),
            "Low":np.full(count,102.0),"Close":np.full(count,105.0),
            "Volume":np.full(count,1000.0),
        },index=index)
        data.iloc[50]=[98,100,96,99,1200]
        data.iloc[52]=[112,115,110,113,1800]
        data.iloc[55]=[97,99,94,95,1600]
        rows=_fvg_map(data,95,5)
        target=next(row for row in rows if row["type"]=="BULLISH"
                    and row["formed_time"]==str(index[52]))
        self.assertTrue(target["inverted"])
        self.assertEqual(target["inversion_direction"],"BEARISH")

    def test_balanced_price_range_requires_opposing_open_gaps(self):
        gaps=[
            {"type":"BULLISH","status":"OPEN","low":100,"high":110,"quality_score":80},
            {"type":"BEARISH","status":"PARTIAL","low":105,"high":115,"quality_score":70},
        ]
        rows=_balanced_price_ranges(gaps,"H1")
        self.assertEqual(rows[0]["low"],105)
        self.assertEqual(rows[0]["high"],110)

    def test_stacked_fvg_and_liquidity_void_maps(self):
        gaps=[
            {"type":"BULLISH","status":"OPEN","inverted":False,"low":100,"high":112,
             "quality_score":80,"formed_time":"2026-01-01T00:00:00","age_bars":12},
            {"type":"BULLISH","status":"PARTIAL","inverted":False,"low":106,"high":116,
             "quality_score":76,"formed_time":"2026-01-01T02:00:00","age_bars":10},
        ]
        stacks=_stacked_fvgs(gaps,"H1")
        voids=_liquidity_voids(gaps,"H1")
        self.assertEqual(stacks[0]["low"],106)
        self.assertEqual(stacks[0]["high"],112)
        self.assertEqual(voids[0]["gap_count"],2)

    def test_v2_summary_includes_delivery_features(self):
        packet=build_fib_fvg_analysis({"H1":frame(),"D1":frame()})
        for key in ("nested_fvgs","resting_liquidity_pools",
                    "recent_displacements"):
            self.assertIn(key,packet.summary)
        windows=packet.timeframes["H1"]["fibonacci_time_windows"]
        self.assertEqual(len(windows["windows"]),4)


if __name__=="__main__":
    unittest.main()