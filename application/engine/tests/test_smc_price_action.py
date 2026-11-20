import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from smc_price_action import (
    _confirmed_swings, analyze_timeframe, build_smc_price_action,
    save_smc_price_action,
)


def structure_frame():
    count=220
    index=pd.date_range("2026-01-01",periods=count,freq="1h",tz="UTC")
    x=np.arange(count)
    close=90000+x*42+np.sin(x/5)*850
    open_=close-np.cos(x/4)*95
    high=np.maximum(open_,close)+210
    low=np.minimum(open_,close)-210
    return pd.DataFrame({
        "Open":open_,"High":high,"Low":low,"Close":close,
        "Volume":1200+(x%19)*55,
    },index=index)


class SMCPriceActionTests(unittest.TestCase):
    def test_flat_market_has_no_artificial_swings_or_bearish_structure(self):
        df=structure_frame()
        df[["Open","High","Low","Close"]]=100.0
        row=analyze_timeframe(df,"M15")
        self.assertEqual(row["confirmed_swings"],[])
        self.assertEqual(row["structure"]["trend"],"INSUFFICIENT")
        self.assertEqual(row["structure_events"],[])

    def test_packet_contains_confirmed_structure_and_price_action(self):
        row=analyze_timeframe(structure_frame(),"H1")
        self.assertTrue(row["confirmed_swings"])
        self.assertIn(row["structure"]["trend"],{
            "BULLISH","BEARISH","TRANSITION","INSUFFICIENT"
        })
        self.assertIn("regime",row["price_action"])
        self.assertIn("inducement_levels",row)
        self.assertIn("order_blocks",row)

    def test_swings_require_right_side_confirmation(self):
        df=structure_frame()
        swings=_confirmed_swings(df,order=3)
        last_positions=[row["position"] for row in swings]
        self.assertTrue(all(pos<len(df.tail(240))-3 for pos in last_positions))
        self.assertTrue(all(row["confirmed_time"] for row in swings))

    def test_multi_timeframe_summary_and_atomic_save(self):
        packet=build_smc_price_action({
            "M15":structure_frame(),"H1":structure_frame(),"D1":structure_frame()
        })
        self.assertEqual(packet.summary["timeframes_analyzed"],3)
        self.assertIn(packet.mtf_structure["bias"],{"BULLISH","BEARISH","MIXED"})
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"smc.json"
            save_smc_price_action(packet,path)
            self.assertIn('"mtf_structure"',path.read_text())

    def test_inside_bar_compression_is_explicit(self):
        df=structure_frame()
        previous=df.iloc[-2].copy()
        df.iloc[-1,df.columns.get_loc("Open")]=(previous["Open"]+previous["Close"])/2
        df.iloc[-1,df.columns.get_loc("Close")]=(previous["Open"]+previous["Close"])/2+10
        df.iloc[-1,df.columns.get_loc("High")]=previous["High"]-20
        df.iloc[-1,df.columns.get_loc("Low")]=previous["Low"]+20
        row=analyze_timeframe(df,"H1")
        self.assertTrue(row["price_action"]["inside_bar"])
        self.assertEqual(row["price_action"]["regime"],"COMPRESSION")


if __name__=="__main__":
    unittest.main()