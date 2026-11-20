import unittest
import numpy as np
import pandas as pd

from candle_matrix import build_candle_matrix, candle_gate


def frame(direction=1):
    count=120
    index=pd.date_range("2026-10-01", periods=count, freq="15min", tz="UTC")
    close=100000+direction*np.arange(count)*80
    return pd.DataFrame({
        "Open": close-direction*20,
        "High": close+120,
        "Low": close-120,
        "Close": close,
        "Volume": np.linspace(1000, 1800, count),
    }, index=index)


class CandleMatrixTests(unittest.TestCase):
    def test_builds_complete_weighted_matrix(self):
        timeframes=["M1","M5","M15","M30","H1","H4","D1"]
        matrix=build_candle_matrix({tf:frame(1) for tf in timeframes},timeframes)
        self.assertEqual(matrix.coverage_pct,100)
        self.assertEqual(matrix.consensus_bias,"BULLISH")
        self.assertEqual(set(matrix.frames),set(timeframes))
        self.assertTrue(all("matched_patterns" in row for row in matrix.frames.values()))

    def test_incomplete_coverage_blocks_trade_alert(self):
        required=["M1","M5","M15","M30","H1","H4","D1"]
        matrix=build_candle_matrix({"M1":frame(1),"M5":frame(1)},required)
        allowed,reason=candle_gate(matrix,"BUY","M5")
        self.assertFalse(allowed)
        self.assertIn("coverage",reason)

    def test_strong_higher_timeframe_opposition_blocks(self):
        required=["M1","M5","M15","M30","H1","H4","D1"]
        frames={tf:frame(1) for tf in required}
        frames["H4"]=frame(-1); frames["D1"]=frame(-1)
        matrix=build_candle_matrix(frames,required)
        allowed,reason=candle_gate(matrix,"BUY","M15")
        self.assertFalse(allowed)
        self.assertTrue("H4" in reason or "D1" in reason)


if __name__=="__main__":
    unittest.main()